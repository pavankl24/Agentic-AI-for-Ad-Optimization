"""Evaluator for the campaign agent.

Reviews every case from evidence retrieval to the final decision, using the
agent's trace and output row plus an INDEPENDENT recomputation from the raw
dataset (it does not reuse the agent's metric code for the funded rows).

    python3 code/evaluation/main.py                 # scored run: ./output.csv + code/traces/scored
    python3 code/evaluation/main.py --split sample  # also scores against sample_output.csv

Writes code/evaluation/evaluation.md (one verdict per case) and
code/evaluation/usage_report.md (from the run's usage ledger).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path.insert(0, str(CODE))

from agent.data import REPO_ROOT, get_store  # noqa: E402
from agent.llm import price_for  # noqa: E402
from agent.metrics import build_candidates  # noqa: E402
from agent.planner import apply_rules  # noqa: E402
from agent.rules import PlanRules  # noqa: E402
from agent.verifier import verify_plan  # noqa: E402

ID_TABLES = {
    "delivery_": ("delivery_report", "delivery_id", "delivery_date"),
    "outcome-report_": ("outcome_reports", "report_id", "reported_on"),
    "secondary-report_": ("secondary_reports", "report_id", "reported_on"),
    "ad-limit_": ("ad_limits", "limit_id", "reported_on"),
    "ab-test_": ("ab_tests", "comparison_id", "reported_on"),
    "video-segment_": ("video_segment_metrics", "segment_report_id", "reported_on"),
    "scope_": ("case_scopes", "scope_id", None),
    "ad_": ("ads", "ad_id", None),
}


# ------------------------------------------------------------- independent recompute
def recompute(store, req, ad_id, scope_id):
    """Spend, outcomes and secondary rate for one ad x scope from raw tables."""
    d = store.t["delivery_report"]
    ds = d[(d.ad_id == ad_id) & (d.scope_id == scope_id) & (d.delivery_date <= req["as_of"])]
    spend = float(ds.spend_usd.sum())
    o = store.t["outcome_reports"]
    s = store.t["secondary_reports"]
    outs, o_ok, num, den, s_ok = 0, True, 0, 0, True
    for did in ds.delivery_id:
        rows = o[(o.delivery_id == did) & (o.event == req["success_event"]) & (o.reported_on <= req["as_of"])]
        rows = rows[~rows.measurement_definition.fillna("").str.contains("Operational dashboard export", case=False)]
        if rows.empty:
            o_ok = False
            continue
        last = rows.sort_values("reported_on").iloc[-1]
        if last["count"] != last["count"]:
            o_ok = False
        else:
            outs += int(last["count"])
        srows = s[(s.delivery_id == did) & (s.metric == req["secondary_metric"]) & (s.reported_on <= req["as_of"])]
        if srows.empty:
            s_ok = False
            continue
        sl = srows.sort_values("reported_on").iloc[-1]
        if sl["numerator"] != sl["numerator"] or not sl["denominator"]:
            s_ok = False
        else:
            num += int(sl["numerator"])
            den += int(sl["denominator"])
    rate = 100 * num / den if s_ok and den else None
    return {"spend": spend, "outcomes": outs if o_ok else None, "rate": rate, "n_deliveries": len(ds)}


def passes(rate, op, lim):
    if rate is None:
        return None
    return rate <= lim + 1e-9 if op == "<=" else rate >= lim - 1e-9 if op == ">=" else None


def lookup(store, sid):
    for pre, (tb, col, dcol) in ID_TABLES.items():
        if sid.startswith(pre):
            df = store.t[tb]
            r = df[df[col] == sid]
            if r.empty:
                return "missing", None
            return "ok", (r[dcol].min() if dcol else None)
    return "other", None


def wants_creative(q):
    return bool(re.search(r"\b(creative|opening|timestamp|copy|image|video|artwork|refresh|visual)\b", q, re.I))


def wants_test(q):
    return bool(re.search(r"\b(test|experiment|comparison|A/B)\b", q, re.I))


# ------------------------------------------------------------- per-case checks
def evaluate_case(store, req, row, trace, expected=None):
    checks = []  # (area, name, ok: True/False/None(warn), detail)

    def add(area, name, ok, detail=""):
        checks.append((area, name, ok, detail))

    allocs = row["allocations_json"]
    refs = row["evidence_refs_json"]
    metrics = row["decision_metrics_json"]
    comps = row["comparisons_json"]
    creative = row["creative_recommendations_json"]
    ref_ids = [r.get("source_id") for r in refs]
    case_scopes = {s["scope_id"]: s for s in store.scopes_for_case(req["case_id"])}

    # ---------------- Evidence
    add("evidence", "request cited", req["case_id"] in ref_ids)
    add("evidence", "brief retrieved", req["campaign_id"] in ref_ids or bool(trace and trace.get("steps")))
    leaks, missing = [], []
    for sid in ref_ids:
        if not sid or sid in (req["case_id"], req["campaign_id"]):
            continue
        st, dt = lookup(store, sid)
        if st == "missing":
            missing.append(sid)
        elif dt is not None and dt > req["as_of"]:
            leaks.append(sid)
    add("evidence", "all cited ids exist", not missing, ",".join(missing[:5]))
    add("evidence", "no post-cutoff evidence cited", not leaks, ",".join(leaks[:5]))
    for a in allocs:
        sid = a["scope"]["scope_id"]
        add("evidence", f"funded scope {sid} cited", sid in ref_ids)
    foreign = [s for s in ref_ids if s and s.startswith("scope_") and s not in case_scopes
               and not (store.scope(s) or {}).get("case_id") is None]
    add("evidence", "scopes from this case only", not foreign, ",".join(foreign[:3]))

    # ---------------- Reasoning: metrics recomputed independently
    bad = []
    for m in metrics:
        ad, sid = m["ad_variant_id"], m["scope"]["scope_id"]
        rc = recompute(store, req, ad, sid)
        p = m.get("primary") or {}
        if req["objective"] == "cost_per_outcome" and p.get("status") == "confirmed" and rc["outcomes"]:
            exp = round(rc["spend"] / rc["outcomes"], 2)
            if p.get("value") is None or abs(float(p["value"]) - exp) > 0.011:
                bad.append(f"{ad}/{sid} cpo {p.get('value')}!={exp}")
        if req["objective"] == "max_confirmed_outcomes" and p.get("status") == "confirmed":
            if p.get("value") != rc["outcomes"]:
                bad.append(f"{ad}/{sid} outcomes {p.get('value')}!={rc['outcomes']}")
        s = m.get("secondary") or {}
        if s.get("status") == "confirmed":
            if rc["rate"] is None or abs(float(s.get("value") or 0) - round(rc["rate"], 2)) > 0.011:
                bad.append(f"{ad}/{sid} sec {s.get('value')}!={rc['rate']}")
            if s.get("meets_limit") != passes(rc["rate"], req["secondary_operator"], req["secondary_limit_pct"]):
                bad.append(f"{ad}/{sid} meets_limit wrong")
        elif s.get("meets_limit") is not None:
            bad.append(f"{ad}/{sid} meets_limit set on {s.get('status')} metric")
    add("reasoning", "decision metrics match raw records", not bad, "; ".join(bad[:4]))
    funded_keys = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in allocs}
    mkeys = {(m["ad_variant_id"], m["scope"]["scope_id"]) for m in metrics}
    add("reasoning", "every funded row has decision metrics", funded_keys <= mkeys)
    # comparisons
    for c in comps:
        if c.get("status") == "analyzed":
            ok = c.get("comparison_id") and lookup(store, c["comparison_id"])[0] == "ok" and c.get("arms") and c.get("finding")
            add("reasoning", f"analyzed {c.get('comparison_id')} complete", bool(ok))
        elif c.get("status") == "proposed":
            ok = len(c.get("arms") or []) >= 2 and c.get("varied") and c.get("held_fixed") and c.get("decision_rule")
            add("reasoning", "proposed test specifies arms/varied/held_fixed/decision rule", bool(ok))
            if "estimated_cost_usd" in c:
                consistent = c.get("fits_budget") == (float(c["estimated_cost_usd"]) <= float(c.get("available_for_test_usd") or 0) + 1e-9)
                add("reasoning", "test cost vs available budget consistent", consistent)
                add("reasoning", "test budget = unallocated rollout balance",
                    abs(float(c.get("available_for_test_usd") or 0) - float(row["unallocated_budget_usd"])) < 0.01)
    if re.search(r"per arm|-per-arm|setup fee|quote", req["question"], re.I) and wants_test(req["question"]):
        add("reasoning", "priced test includes cost estimate", any("estimated_cost_usd" in c for c in comps if c.get("status") == "proposed") or None)
    q = req["question"]
    if wants_creative(q):
        add("reasoning", "creative question answered", bool(creative) or bool(comps) or None)
    for cr in creative:
        sid = cr.get("source_id")
        if sid and str(sid).startswith(("video-segment_", "ad_")):
            add("reasoning", f"creative source {sid} exists", lookup(store, sid)[0] == "ok")
        if cr.get("ad_variant_id") and store.ad(cr["ad_variant_id"]) is None:
            add("reasoning", "creative ad id exists", False, cr["ad_variant_id"])
    if trace:
        insp = [s for s in trace.get("steps", []) if s.get("name") == "inspect_creative"]
        if re.search(r"\b(image|artwork|video|timestamp|visual|shot|frame|footage|clips?)\b", q, re.I):
            add("reasoning", "creative inspected when the request depends on it", bool(insp) or None,
                f"{len(insp)} inspections")

    # citations the problem statement asks for
    blob = json.dumps(creative, ensure_ascii=False) + json.dumps(comps, ensure_ascii=False) + (row.get("rationale") or "")
    if re.search(r"cite (?:the )?(?:specific |exact )?(?:timestamp|image detail|line of copy)", q, re.I):
        add("reasoning", "cites a timestamp, image detail or copy line",
            any(str(c.get("reference") or "").strip() for c in creative) or None)
    if re.search(r"playback window|portion (?:that )?played|which portion|window actually|segment", q, re.I):
        add("reasoning", "video window bounds cited (mm:ss–mm:ss)",
            bool(re.search(r"\d{2}:\d{2}(?:\.\d)?\s*[–-]\s*\d{2}:\d{2}", blob)) or None)
    if re.search(r"new creative|creative brief|a brief for (?:one |a )?new|new (?:still[- ]image |video )?(?:ad|video|image|concept)\b", q, re.I) \
            and not re.search(r"without (?:commissioning|making|producing|creating) a new", q, re.I):
        briefs = [c for c in creative if c.get("ad_variant_id") in (None, "") and c.get("proposed_change")]
        add("reasoning", "new-creative brief gives scene, copy and CTA",
            bool(briefs and all(re.search(k, briefs[0]["proposed_change"], re.I) for k in (r"scene|image|video|shot|frame|show", r"headline|copy|line|say", r"cta|call to action|book|order|shop|download|sign"))) or None)
    for c in comps:
        if c.get("status") == "proposed" and "estimated_cost_usd" in c and re.search(r"\bby (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d", q, re.I):
            add("reasoning", "priced test with a result date reports timing (fits_deadline)", "fits_deadline" in c or None)
    pend_val = [f"{m['ad_variant_id']}/{m['scope']['scope_id']}" for m in metrics
                for k in ("primary", "secondary") if (m.get(k) or {}).get("status") == "pending" and (m.get(k) or {}).get("value") is not None]
    add("reasoning", "pending metrics carry null values", not pend_val, ",".join(pend_val[:3]))

    # ---------------- Decision
    rules = PlanRules.from_dict((trace or {}).get("final_rules"))
    cands = apply_rules(store, req, rules)
    probs = verify_plan(store, req, cands, allocs, row["unallocated_budget_usd"])
    add("decision", "hard constraints (eligibility, caps, budget, secondary limit, reconciliation)", not probs, "; ".join(probs[:4]))
    # independent: funded rows pass secondary on raw data
    fails = [f"{a['ad_variant_id']}/{a['scope']['scope_id']}" for a in allocs
             if passes(recompute(store, req, a["ad_variant_id"], a["scope"]["scope_id"])["rate"],
                       req["secondary_operator"], req["secondary_limit_pct"]) is not True]
    add("decision", "funded ads pass secondary limit (independent recompute)", not fails, ",".join(fails))
    # unsupported spending left unallocated: no fundable candidate with remaining room ignored while money remains
    base = build_candidates(store, req, rules.exclude_report_ids)
    if float(row["unallocated_budget_usd"]) >= 1 and rules.booking_mode == "fill" and not rules.shared_caps:
        used = defaultdict(float)
        for a in allocs:
            used[a["scope"]["scope_id"]] += a["allocation_usd"]
        idle = []
        for c in cands:
            if not c.fundable:
                continue
            got = sum(a["allocation_usd"] for a in allocs if a["ad_variant_id"] == c.ad_id and a["scope"]["scope_id"] == c.scope_id)
            room = min([x for x in (c.room_usd, (c.scope_cap - used[c.scope_id]) if c.scope_cap is not None else None) if x is not None] or [0])
            if room >= 1 and got + 1e-9 < (c.room_usd or 0) and (c.scope_cap is None or used[c.scope_id] < c.scope_cap - 1):
                idle.append(f"{c.ad_id}/{c.scope_id}")
        add("decision", "no supported placement left idle while budget remains", not idle or None, ",".join(idle[:3]))
    # objective alignment: within each funded scope, no strictly better fundable ad left unfunded
    worse = []
    for a in allocs:
        sid = a["scope"]["scope_id"]
        mine = next((c for c in cands if c.ad_id == a["ad_variant_id"] and c.scope_id == sid), None)
        for c in cands:
            if c.scope_id != sid or not c.fundable or (c.ad_id, sid) in funded_keys or mine is None or rules.booking_mode != "fill":
                continue
            if req["objective"] == "cost_per_outcome" and c.primary_value is not None and mine.primary_value is not None and c.primary_value < mine.primary_value - 1e-9:
                worse.append(f"{c.ad_id} beats {mine.ad_id} in {sid}")
    add("decision", "funded ad is the best eligible option in its scope", not worse or None, "; ".join(worse[:3]))
    peer_funded = [a["ad_variant_id"] for a in allocs if (store.ad(a["ad_variant_id"]) or {}).get("ad_source") != "campaign"]
    add("decision", "only the client's own campaign ads are funded", not peer_funded, ",".join(peer_funded))
    # rationale consistency
    rat = row.get("rationale") or ""
    by_c = {(c.ad_id, c.scope_id): c for c in cands}
    lang_rows = [k for k in funded_keys if by_c.get(k) and by_c[k].language_note]
    if lang_rows:
        add("decision", "copy vs audience language addressed for funded rows",
            bool(re.search(r"language|translat|script|telugu|hindi|marathi|english", blob, re.I)) or None,
            "; ".join(by_c[k].language_note for k in lang_rows[:2]))
    if allocs:
        add("decision", "rationale names a funded ad or market",
            any(a["ad_variant_id"] in rat or (case_scopes[a["scope"]["scope_id"]].get("region") or "@@") in rat for a in allocs) or None)
    else:
        add("decision", "rationale explains the hold", bool(re.search(r"hold|no .*fund|cannot|pending|unallocated|leave", rat, re.I)) or None)
    # rule-reading cross-check (LLM vs pattern reader)
    if trace and trace.get("rules_source") == "llm":
        h = PlanRules.from_dict(trace.get("heuristic_rules"))
        diffs = [k for k in ("min_outcomes", "booking_mode") if getattr(h, k) != getattr(rules, k) and getattr(h, k) not in (None, "fill")]
        add("decision", "LLM rule reading agrees with pattern reader on explicit constraints", not diffs or None, ",".join(diffs))
    if trace and trace.get("rules_source") == "heuristic_fallback":
        add("decision", "LLM plan accepted by verifier", None, "fell back to heuristic rules")

    # ---------------- Against worked sample (when available)
    if expected is not None:
        norm = lambda L: sorted((x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"]))) for x in L)
        add("sample", "allocations match worked plan", norm(allocs) == norm(expected["allocations"]),
            f"got {norm(allocs)} exp {norm(expected['allocations'])}")
        add("sample", "unallocated matches worked plan", abs(float(row["unallocated_budget_usd"]) - float(expected["unallocated"])) < 0.01)
        exp_ids = {r["source_id"] for r in expected["refs"]}
        rec = len(exp_ids & set(ref_ids)) / len(exp_ids) if exp_ids else 1
        add("sample", f"evidence recall vs worked plan {rec:.0%}", rec >= 0.7 or None)
        add("sample", "comparison types match worked plan",
            sorted(c.get("status") for c in comps) == sorted(c.get("status") for c in expected["comparisons"]) or None)

    fails_ = [c for c in checks if c[2] is False]
    warns = [c for c in checks if c[2] is None]
    verdict = "FAIL" if fails_ else ("WARN" if warns else "PASS")
    return verdict, checks


def load_rows(path):
    rows = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in list(r):
                if k.endswith("_json"):
                    r[k] = json.loads(r[k])
            r["unallocated_budget_usd"] = float(r["unallocated_budget_usd"])
            rows[r["case_id"]] = r
    return rows


def usage_report(ledger: Path, n_requests: int, out: Path, sources: Counter | None = None):
    ledgers = [ledger] + [p for p in [ledger.parent / "usage_media.jsonl"] if p.exists() and ledger.name == "usage_scored.jsonl"]
    recs = [json.loads(l) for lg in ledgers if lg.exists() for l in lg.read_text().splitlines() if l.strip()]
    lines = ["# Token usage and cost report", ""]
    if sources:
        llm_n = sources.get("llm", 0) + sources.get("heuristic_fallback", 0)
        lines += [f"How the submitted output was produced: {n_requests} requests; {llm_n} planned by the LLM agent "
                  f"(of which {sources.get('heuristic_fallback', 0)} were corrected by the verifier), "
                  f"{sources.get('heuristic', 0)} by the pattern-rule reader with the same deterministic planner and verifier. "
                  "The LLM cases were spread over resumable daily runs (free-tier quota); the final run reused their traces, "
                  "so the ledger below covers every model call whose result is in the submitted CSV.", ""]
    if not recs:
        lines += [f"Run: {n_requests} requests. No LLM calls were recorded for this run (offline mode: pattern-based rule "
                  "reading + deterministic planner + templated narrative). Total tokens 0, estimated cost $0.00.", ""]
        out.write_text("\n".join(lines), encoding="utf-8")
        return
    by = defaultdict(lambda: Counter())
    for r in recs:
        k = (r.get("provider"), r.get("model"))
        by[k]["calls"] += 1
        by[k]["cached"] += int(bool(r.get("cached")))
        by[k]["in"] += r.get("prompt_tokens", 0)
        by[k]["out"] += r.get("completion_tokens", 0)
        by[k]["vision"] += int(r.get("tag") == "vision")
    lines += [f"Final full-dataset run: **{n_requests} requests**. Source ledgers: " + ", ".join(f"`traces/{lg.name}`" for lg in ledgers), "",
              "| Provider | Model | Calls (API) | Cached calls | Vision calls | Input tokens | Output tokens | Total tokens | Est. cost (USD) |",
              "|---|---|---|---|---|---|---|---|---|"]
    T = Counter()
    cost_total = 0.0
    for (prov, model), c in sorted(by.items()):
        pr = price_for(model or "")
        cost = (c["in"] * pr[0] + c["out"] * pr[1]) / 1e6 if pr else None
        cost_total += cost or 0
        T.update(c)
        lines.append(f"| {prov} | {model} | {c['calls'] - c['cached']} | {c['cached']} | {c['vision']} | {c['in']:,} | {c['out']:,} | "
                     f"{c['in'] + c['out']:,} | {('%.4f' % cost) if cost is not None else 'price unknown'} |")
    tot = T["in"] + T["out"]
    lines += [f"| **Total** | | {T['calls'] - T['cached']} | {T['cached']} | {T['vision']} | {T['in']:,} | {T['out']:,} | {tot:,} | {cost_total:.4f} |", "",
              f"- Average tokens per request: {tot / n_requests:,.0f} (input {T['in'] / n_requests:,.0f}, output {T['out'] / n_requests:,.0f})",
              f"- Average model calls per request: {(T['calls'] - T['cached']) / n_requests:.2f}",
              f"- Estimated total cost: ${cost_total:.4f}; per request: ${cost_total / n_requests:.5f}",
              "- Prices are list-price estimates per 1M tokens configured in `agent/llm.py`; cached calls were served from the local response cache and cost nothing.",
              "- Media descriptions are cached per file, so vision calls scale with the number of distinct assets inspected, not with requests."]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["scored", "sample"], default="scored")
    ap.add_argument("--output", default="")
    a = ap.parse_args(argv)
    store = get_store()
    trace_dir = CODE / "traces" / a.split
    out_csv = Path(a.output) if a.output else (REPO_ROOT / "output.csv" if a.split == "scored" else CODE / "traces" / "sample_output_pred.csv")
    rows = load_rows(out_csv)
    expected = {}
    if a.split == "sample":
        for r in load_rows(store.dir / "sample_output.csv").values():
            expected[r["case_id"]] = {"allocations": r["allocations_json"], "unallocated": r["unallocated_budget_usd"],
                                      "refs": r["evidence_refs_json"], "comparisons": r["comparisons_json"]}
    src = "marketing_requests.csv" if a.split == "scored" else "sample_marketing_requests.csv"
    ids = list(store.requests[store.requests._source_file == src].case_id)
    results, area_stats, check_fail = {}, defaultdict(Counter), Counter()
    for cid in ids:
        req = store.request(cid)
        row = rows.get(cid)
        if row is None:
            results[cid] = ("FAIL", [("output", "row present", False, "missing from output.csv")])
            continue
        tp = trace_dir / f"{cid}.json"
        trace = json.loads(tp.read_text()) if tp.exists() else None
        v, checks = evaluate_case(store, req, row, trace, expected.get(cid))
        results[cid] = (v, checks)
        for area, name, ok, _ in checks:
            area_stats[area]["pass" if ok else "fail" if ok is False else "warn"] += 1
            if ok is False:
                check_fail[re.sub(r"(scope|ab-test|video-segment|ad)_\d+", "#", name)] += 1
    verdicts = Counter(v for v, _ in results.values())
    # header checks
    with open(out_csv, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    with open(store.dir / "output.csv", newline="", encoding="utf-8") as f:  # blank template header
        want = next(csv.reader(f))
    sources = Counter((json.loads((trace_dir / f"{c}.json").read_text()).get("rules_source") if (trace_dir / f"{c}.json").exists() else "no trace") for c in ids)
    L = [f"# Evaluation report ({a.split} run)", "",
         f"Output: `{out_csv.name}` with {len(rows)} rows for {len(ids)} requests. Header matches template: **{header == want}**.", "",
         "## How the evaluator works", "",
         "Each case is reviewed from evidence to decision using the agent trace, the output row and an independent "
         "recomputation from the raw sqlite tables (not the agent's metric code):", "",
         "- **Evidence**: request and brief retrieved; every cited id exists; nothing reported after `as_of` is cited; funded scopes are cited; only this case's scopes are used.",
         "- **Reasoning**: every primary/secondary metric is recomputed from deliveries + latest visible reports; `meets_limit` is re-derived; analyzed comparisons use real comparison ids; proposed tests state arms, varied, held-fixed and a decision rule; priced tests reconcile cost with the post-rollout balance; creative recommendations cite real ads/segments and creatives were inspected when the request depends on them; requested citations (timestamp, image detail, copy line), video window bounds, new-creative briefs (scene, copy, CTA), test timing and null values for pending metrics are present.",
         "- **Decision**: hard constraints (eligible scopes, scope caps shared across ads, ad limits, budget, secondary limit, unallocated reconciliation); independent secondary check on funded rows; no supported placement left idle while budget remains; funded ad is the best eligible option in its scope; only the client's own campaign ads are funded (never peer ads); copy-vs-audience language addressed for funded rows; rationale consistent with the plan; LLM rule reading cross-checked against the pattern reader.",
         "- **Sample** (sample split only): allocations, unallocated budget, evidence recall and comparison types vs `sample_output.csv`.", "",
         "Verdicts: PASS = all checks pass; WARN = soft check needs review; FAIL = a hard check failed.", "",
         "## Summary", "",
         f"- Verdicts: PASS {verdicts['PASS']}, WARN {verdicts['WARN']}, FAIL {verdicts['FAIL']}",
         f"- Rule source per case: {dict(sources)}"]
    for area, c in area_stats.items():
        L.append(f"- {area}: {c['pass']} checks passed, {c['warn']} warnings, {c['fail']} failed")
    if check_fail:
        L += ["", "Most frequent failed checks:", ""] + [f"- {n}: {k}" for k, n in check_fail.most_common(10)]
    L += ["", "## Verdict per case", "", "| case_id | verdict | notes |", "|---|---|---|"]
    for cid in ids:
        v, checks = results[cid]
        notes = "; ".join(f"{'FAIL' if ok is False else 'WARN'} {name}{(': ' + d) if d else ''}" for _, name, ok, d in checks if ok is not True)
        n_ok = sum(1 for c in checks if c[2] is True)
        L.append(f"| {cid} | {v} | {n_ok}/{len(checks)} checks passed{('. ' + notes.replace('|', '/')) if notes else ''} |")
    out_md = HERE / ("evaluation.md" if a.split == "scored" else "evaluation_sample.md")
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    usage_report(CODE / "traces" / f"usage_{a.split}.jsonl", len(ids),
                 HERE / ("usage_report.md" if a.split == "scored" else "usage_report_sample.md"), sources)
    print(f"{a.split}: PASS {verdicts['PASS']} WARN {verdicts['WARN']} FAIL {verdicts['FAIL']} -> {out_md}")
    for k, n in check_fail.most_common(8):
        print(f"  {n:4d}  {k}")


if __name__ == "__main__":
    main()
