"""Agent loop for one marketing request.

Flow per case:
  1. Planned retrieval (logged as tool calls): request + brief, scopes, performance
     candidate table, limits, comparisons, video segments, creatives, peers.
  2. LLM agent turn(s) with tools (inspect_creative, get_records, simulate_allocation,
     test_feasibility, submit_plan). The LLM supplies request-specific rules and
     the narrative; arithmetic is delegated to the deterministic planner.
  3. Verifier: hard checks on the final plan; on failure fall back to the
     heuristic rules (and record why).
  4. Assemble the output row and write a full JSON trace.
"""
from __future__ import annotations

import json
import os
import re
import time
import traceback
from pathlib import Path

from .data import EvidenceStore
from .evidence import build_evidence_refs, cached_creative_notes, evidence_pack, played_windows
from .llm import QuotaExhausted
from .media import inspect_ad
from .planner import (allocate, analyze_ab_tests, apply_rules, decision_metrics, fmt_date, money,
                      test_feasibility, video_segment_summary)
from .rules import PlanRules, heuristic_rules
from .verifier import verify_plan

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"
MAX_TURNS_DEFAULT = 6
MAX_RESUBMITS = 1

TEST_INPUTS_SCHEMA = {
    "type": "object",
    "description": "Test prices/dates exactly as stated in the request or a signed note.",
    "properties": {
        "per_arm_usd": {"type": "number"}, "arms": {"type": "integer"}, "setup_fee_usd": {"type": "number"},
        "total_cost_usd": {"type": "number"}, "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "required_per_arm": {"type": "number"}, "per_day_per_arm": {"type": "number"},
        "available_per_arm": {"type": "number"}, "review_days": {"type": "integer"},
        "result_deadline": {"type": "string", "description": "YYYY-MM-DD"}, "source_id": {"type": "string"},
    },
}

# Plain JSON-schema subset (no type unions, no free-form maps, every object has
# properties) so the same tool definitions work on Anthropic, OpenAI and Gemini.
RULES_SCHEMA = {
    "type": "object",
    "properties": {
        "min_outcomes": {"type": "integer", "description": "minimum confirmed qualifying outcomes an ad needs"},
        "exclude_scopes": {"type": "array", "items": {"type": "object", "properties": {"scope_id": {"type": "string"}, "reason": {"type": "string"}}}},
        "exclude_ads": {"type": "array", "items": {"type": "object", "properties": {"ad_id": {"type": "string"}, "scope_id": {"type": "string", "description": "omit to exclude in every scope"}, "reason": {"type": "string"}}}},
        "limit_overrides": {"type": "array", "items": {"type": "object", "properties": {"ad_id": {"type": "string"}, "scope_id": {"type": "string"}, "max_spend_usd": {"type": "number"}, "source_id": {"type": "string"}, "reason": {"type": "string"}}}},
        "shared_caps": {"type": "array", "items": {"type": "object", "properties": {"ad_ids": {"type": "array", "items": {"type": "string"}}, "scope_ids": {"type": "array", "items": {"type": "string"}}, "cap_usd": {"type": "number"}, "source": {"type": "string"}}}},
        "exclude_report_ids": {"type": "array", "items": {"type": "string"}},
        "booking_mode": {"type": "string", "enum": ["fill", "single_block"]},
        "unit_values": {"type": "array", "description": "contribution per qualifying outcome, per ad",
                        "items": {"type": "object", "properties": {"ad_id": {"type": "string"}, "value_usd": {"type": "number"}}}},
        "incentive_per_outcome": {"type": "number"},
        "rank_by": {"type": "string", "enum": ["cost_per_outcome", "outcomes_per_dollar", "net_value_per_dollar", "projected_outcomes", "projected_net_value"]},
        "require_positive_net": {"type": "boolean"},
        "test": TEST_INPUTS_SCHEMA,
    },
}

_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}
CREATIVE_SCHEMA = {"type": "object", "properties": {
    "ad_variant_id": _STR, "element": _STR, "proposed_change": _STR,
    "reference": {"type": "string", "description": "timestamp, copy line or image detail"}, "reason": _STR, "source_id": _STR}}
FINDING_SCHEMA = {"type": "object", "properties": {"comparison_id": _STR, "varied": _STRS, "held_fixed": _STRS, "finding": _STR}}
PROPOSED_TEST_SCHEMA = {"type": "object", "properties": {
    "arms": _STRS, "varied": _STRS, "held_fixed": _STRS, "decision_rule": _STR, "test_inputs": TEST_INPUTS_SCHEMA}}
EXTRA_EVIDENCE_SCHEMA = {"type": "object", "properties": {"source_id": _STR, "detail": _STR}}

TOOLS = [
    {"type": "function", "function": {
        "name": "inspect_creative",
        "description": "Inspect an ad's copy, CTA and local media (image details, video frames with timestamps). Optionally request specific video timestamps in seconds.",
        "parameters": {"type": "object", "properties": {"ad_id": {"type": "string"}, "timestamps_s": {"type": "array", "items": {"type": "number"}}}, "required": ["ad_id"]}}},
    {"type": "function", "function": {
        "name": "get_records",
        "description": "Fetch raw records by id (delivery_, outcome-report_, secondary-report_, ad-limit_, ab-test_, video-segment_, scope_). Only records visible at the cutoff are returned.",
        "parameters": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"}}}, "required": ["ids"]}}},
    {"type": "function", "function": {
        "name": "simulate_allocation",
        "description": "Run the deterministic allocator with your rules. Returns allocations, unallocated budget, ranking and candidate block reasons.",
        "parameters": {"type": "object", "properties": {"rules": RULES_SCHEMA}, "required": ["rules"]}}},
    {"type": "function", "function": {
        "name": "test_feasibility",
        "description": "Price a proposed A/B test and check timing. available_usd defaults to budget left after the simulated rollout.",
        "parameters": {"type": "object", "properties": {
            "per_arm_usd": {"type": "number"}, "arms": {"type": "integer"}, "setup_fee_usd": {"type": "number"},
            "total_cost_usd": {"type": "number"}, "available_usd": {"type": "number"}, "start_date": {"type": "string"},
            "required_per_arm": {"type": "number"}, "per_day_per_arm": {"type": "number"}, "available_per_arm": {"type": "number"},
            "review_days": {"type": "integer"}, "result_deadline": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "submit_plan",
        "description": "Submit the final plan (call once).",
        "parameters": {"type": "object", "properties": {
            "rules": RULES_SCHEMA,
            "creative_recommendations": {"type": "array", "items": CREATIVE_SCHEMA},
            "analyzed_findings": {"type": "array", "items": FINDING_SCHEMA},
            "proposed_tests": {"type": "array", "items": PROPOSED_TEST_SCHEMA},
            "rationale": {"type": "string"},
            "extra_evidence": {"type": "array", "items": EXTRA_EVIDENCE_SCHEMA}},
            "required": ["rules", "rationale"]}}},
]

NEW_CREATIVE = re.compile(r"new creative|creative brief|a brief for (?:one |a )?new|new (?:still[- ]image |video )?(?:ad|video|image|cut|asset|concept)\b|make a new", re.I)
SUBMIT_ONLY = [t for t in TOOLS if t["function"]["name"] == "submit_plan"]


class CaseAgent:
    def __init__(self, store: EvidenceStore, llm=None, trace_dir: Path | None = None):
        self.store = store
        self.llm = llm if (llm is not None and llm.enabled) else None
        self.trace_dir = trace_dir
        self.system_prompt = (PROMPT_DIR / "system.md").read_text(encoding="utf-8")

    # ------------------------------------------------------------ tools
    def _visible(self, req, rec_date):
        return rec_date is None or rec_date <= req["as_of"]

    def tool_get_records(self, req, ids):
        st, out = self.store, {}
        tables = {"delivery_": ("delivery_report", "delivery_id", "delivery_date"),
                  "outcome-report_": ("outcome_reports", "report_id", "reported_on"),
                  "secondary-report_": ("secondary_reports", "report_id", "reported_on"),
                  "ad-limit_": ("ad_limits", "limit_id", "reported_on"),
                  "ab-test_": ("ab_tests", "comparison_id", "reported_on"),
                  "video-segment_": ("video_segment_metrics", "segment_report_id", "reported_on"),
                  "scope_": ("case_scopes", "scope_id", None)}
        for i in ids[:30]:
            for pre, (tb, col, dcol) in tables.items():
                if i.startswith(pre):
                    df = st.t[tb]
                    rows = df[df[col] == i]
                    if dcol:
                        rows = rows[rows[dcol] <= req["as_of"]]
                    out[i] = json.loads(rows.to_json(orient="records")) or "not visible at cutoff or unknown"
                    break
            else:
                if i.startswith("ad_"):
                    out[i] = st.ad(i)
                else:
                    out[i] = "unknown id"
        return out

    def run_tool(self, ctx, name, args):
        req = ctx["req"]
        if name == "inspect_creative":
            ad_id = args.get("ad_id", "")
            wins = ctx.get("played", {}).get(ad_id)
            res = inspect_ad(self.store, ad_id, self.llm, args.get("timestamps_s"), wins)
            ctx["inspected"].append(args.get("ad_id"))
            return res
        if name == "get_records":
            return self.tool_get_records(req, args.get("ids") or [])
        if name == "simulate_allocation":
            rules = _merge_rules(ctx["h_rules"], args.get("rules"))
            cands = apply_rules(self.store, req, rules)
            allocs, un, info = allocate(req, rules, cands)
            ctx["last_sim"] = (rules, allocs, un)
            return {"allocations": allocs, "unallocated_budget_usd": un, "ranking": info["ranked"][:8],
                    "blocked": [{"ad": c.ad_id, "scope": c.scope_id, "why": c.block_reasons} for c in cands if not c.fundable][:20]}
        if name == "test_feasibility":
            avail = args.pop("available_usd", None)
            if avail is None:
                avail = ctx["last_sim"][2] if ctx.get("last_sim") else req["budget_usd"]
            return test_feasibility(args, float(avail))
        return {"error": f"unknown tool {name}"}

    # ------------------------------------------------------------ main
    def run(self, case_id: str) -> tuple[dict, dict]:
        t0 = time.time()
        req = self.store.request(case_id)
        sids = [s["scope_id"] for s in self.store.scopes_for_case(case_id)]
        limits = self.store.ad_limits(sids, req["as_of"])
        trace = {"case_id": case_id, "mode": "llm" if self.llm else "offline", "steps": []}
        # 1. planned retrieval
        h_rules = heuristic_rules(req, limits)
        base_cands = apply_rules(self.store, req, PlanRules())
        pack = evidence_pack(self.store, req, base_cands)
        trace["steps"].append({"type": "retrieval", "tools": ["get_request", "get_brief", "list_scopes", "query_performance",
                                                              "get_ad_limits", "get_ab_tests", "get_video_segments", "get_creatives", "get_peer_benchmarks"],
                               "summary": {"scopes": len(pack["scopes"]), "candidates": len(base_cands),
                                           "limits": len(pack["ad_limits_visible_at_cutoff"]), "ab_tests": len(pack["completed_ab_tests"]),
                                           "video_segments": len(pack["video_segments"]), "peer_deliveries": len(pack["peer_or_reference_deliveries"])}})
        trace["heuristic_rules"] = h_rules.to_dict()
        played = played_windows(pack)
        pack["creative_notes_cached"] = cached_creative_notes(self.store, pack)
        h_allocs, h_un, h_info = allocate(req, h_rules, apply_rules(self.store, req, h_rules))
        pack["suggested_rules_simulation"] = {"allocations": h_allocs, "unallocated_budget_usd": h_un,
                                              "ranking": h_info["ranked"][:6]}
        submitted, ctx = None, {"req": req, "inspected": [], "last_sim": None, "played": played, "h_rules": h_rules}
        if self.llm:
            try:
                submitted = self._llm_loop(req, pack, h_rules, ctx, trace)
            except QuotaExhausted:
                raise  # main.py records the case as unfinished so --resume redoes it later
            except Exception as e:
                trace["steps"].append({"type": "llm_error", "error": f"{e.__class__.__name__}: {e}", "tb": traceback.format_exc()[-1500:]})
        rules = _merge_rules(h_rules, submitted.get("rules")) if submitted else h_rules
        source = "llm" if submitted else "heuristic"
        # 3. plan + verify (fallback to heuristic rules if the LLM plan breaks a hard constraint)
        cands = apply_rules(self.store, req, rules)
        allocs, unalloc, info = allocate(req, rules, cands)
        problems = verify_plan(self.store, req, cands, allocs, unalloc)
        if problems and source == "llm":
            trace["steps"].append({"type": "verifier_reject", "problems": problems, "rules": rules.to_dict()})
            rules, source = h_rules, "heuristic_fallback"
            cands = apply_rules(self.store, req, rules)
            allocs, unalloc, info = allocate(req, rules, cands)
            problems = verify_plan(self.store, req, cands, allocs, unalloc)
        trace["final_rules"] = rules.to_dict()
        trace["rules_source"] = source
        trace["verifier_problems"] = problems
        trace["diverges_from_heuristic"] = rules.to_dict() != h_rules.to_dict()
        if submitted and source != "llm":
            # the LLM narrative described a plan we did not keep
            submitted = {k: v for k, v in submitted.items() if k != "rationale"}
        row = self.assemble(req, rules, cands, allocs, unalloc, info, submitted, ctx)
        trace["output"] = row
        trace["elapsed_s"] = round(time.time() - t0, 2)
        if self.trace_dir:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
            (self.trace_dir / f"{case_id}.json").write_text(json.dumps(trace, indent=1, default=str))
        return row, trace

    def _llm_loop(self, req, pack, h_rules, ctx, trace):
        user = ("Evidence pack for this request (JSON). The candidate_table rows are ad x scope aggregates computed from "
                "the raw records visible at the cutoff.\n\n" + json.dumps(pack, default=str, ensure_ascii=False)
                + "\n\nA simple pattern-based reading of the request suggested these rules (verify, correct or extend them): "
                + json.dumps({k: v for k, v in h_rules.to_dict().items() if v}, default=str))
        messages = [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": user}]
        max_turns = max(1, int(os.environ.get("LLM_MAX_TURNS") or MAX_TURNS_DEFAULT))  # .env is loaded by LLMClient
        n_forced = 2 if max_turns > 3 else 1
        for turn in range(max_turns):
            force = turn >= max_turns - n_forced
            if force and turn > 0:
                messages.append({"role": "user", "content": "Call submit_plan now with your final plan."})
            # on forced turns only submit_plan is offered, so the model cannot keep exploring
            msg = self.llm.chat(messages, tools=SUBMIT_ONLY if force else TOOLS, tag=f"agent:{req['case_id']}",
                                require_tool=force)
            calls = msg.get("tool_calls") or []
            am = {"role": "assistant", "content": msg.get("content") or ""}
            if calls:
                am["tool_calls"] = calls
            if msg.get("_anthropic_content") is not None:
                am["_anthropic_content"] = msg["_anthropic_content"]
            messages.append(am)
            if not calls:
                parsed = _extract_json(msg.get("content") or "")
                if parsed and "rules" in parsed:
                    trace["steps"].append({"type": "submit_plan(text)", "args": parsed})
                    return parsed
                messages.append({"role": "user", "content": "Respond only with tool calls. Finish with submit_plan."})
                continue
            final = None
            for call in calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                if name == "submit_plan":
                    issues = self._check_submission(req, args, ctx)
                    trace["steps"].append({"type": "tool", "name": name, "args": args, "issues": issues})
                    if not issues or ctx.get("resubmits", 0) >= MAX_RESUBMITS or force:
                        final = args
                        res = {"accepted": True}
                    else:
                        ctx["resubmits"] = ctx.get("resubmits", 0) + 1
                        res = {"accepted": False, "problems": issues,
                               "instruction": "Fix these problems (adjust rules or narrative) and call submit_plan again."}
                else:
                    res = self.run_tool(ctx, name, dict(args))
                    trace["steps"].append({"type": "tool", "name": name, "args": args, "result": res})
                # every tool_use needs a matching tool_result before the next turn
                messages.append({"role": "tool", "tool_call_id": call.get("id", name), "name": name,
                                 "content": json.dumps(res, default=str)[:12000]})
            if final is not None:
                return final
        return None

    def _check_submission(self, req, sub, ctx) -> list[str]:
        """Cheap validation of a submit_plan call so the model can fix it once
        before the verifier falls back to heuristic rules."""
        issues = []
        try:
            rules = _merge_rules(ctx["h_rules"], sub.get("rules"))
        except Exception as e:  # malformed rules object
            return [f"rules could not be parsed: {e}"]
        cands = apply_rules(self.store, req, rules)
        allocs, un, _ = allocate(req, rules, cands)
        issues += verify_plan(self.store, req, cands, allocs, un)
        scope_ids = {s["scope_id"] for s in self.store.scopes_for_case(req["case_id"])}
        for x in rules.exclude_scopes or []:
            sid = x.get("scope_id") if isinstance(x, dict) else x
            if sid not in scope_ids:
                issues.append(f"exclude_scopes names {sid}, which is not a scope of this case")
        rat = str(sub.get("rationale") or "")
        if len(rat) < 40:
            issues.append("rationale is missing or too short")
        for a in allocs:
            if a["ad_variant_id"] not in rat:
                issues.append(f"rationale does not mention funded ad {a['ad_variant_id']} "
                              f"({money(a['allocation_usd'])} in {a['scope']['scope_id']})")
        for c in sub.get("creative_recommendations") or []:
            if not isinstance(c, dict) or not c.get("proposed_change") or not c.get("element"):
                issues.append("each creative recommendation needs element and proposed_change")
                break
        for t in sub.get("proposed_tests") or []:
            if not isinstance(t, dict) or len(t.get("arms") or []) < 2 or not t.get("varied"):
                issues.append("each proposed test needs at least 2 arms and a varied list")
                break
        return issues

    # ------------------------------------------------------------ output
    def assemble(self, req, rules, cands, allocs, unalloc, info, sub, ctx) -> dict:
        sub = sub or {}
        ab = analyze_ab_tests(self.store, req, cands)
        segs = video_segment_summary(self.store, req)
        metrics = decision_metrics(req, cands, allocs)
        comparisons = self._comparisons(req, rules, ab, sub, unalloc, allocs, segs)
        creative = sub.get("creative_recommendations")
        if creative is None:
            creative = self._fallback_creative(req, allocs, segs, cands)
        creative = [c for c in creative if isinstance(c, dict)]
        seg_ids = [c.get("source_id") for c in creative if str(c.get("source_id", "")).startswith("video-segment_")]
        extra = list(sub.get("extra_evidence") or [])
        if rules.test and rules.test.get("source_id"):
            t = rules.test
            extra.append({"source_id": t["source_id"], "detail": "Signed test quote: "
                          + ", ".join(f"{k}={v}" for k, v in t.items() if k not in ("source_id", "arms"))})
        refs = build_evidence_refs(self.store, req, cands, allocs, ab, seg_ids, extra)
        rationale = sub.get("rationale") or self._fallback_rationale(req, rules, cands, allocs, unalloc, info)
        missing = [a for a in allocs if a["ad_variant_id"] not in rationale]
        if missing:
            rationale += " Final allocation: " + "; ".join(
                f"{a['ad_variant_id']} {money(a['allocation_usd'])} in {a['scope']['scope_id']}" for a in allocs) \
                + f"; {money(unalloc)} unallocated."
        return {
            "case_id": req["case_id"],
            "allocations_json": allocs,
            "unallocated_budget_usd": unalloc,
            "decision_metrics_json": metrics,
            "creative_recommendations_json": creative,
            "comparisons_json": comparisons,
            "evidence_refs_json": refs,
            "rationale": rationale,
        }

    def _comparisons(self, req, rules, ab, sub, unalloc, allocs, segs):
        out = []
        found = {f.get("comparison_id"): f for f in (sub.get("analyzed_findings") or []) if isinstance(f, dict)}
        for comp in ab:
            f = found.get(comp["comparison_id"], {})
            arms = comp["arms"]
            out.append({
                "status": "analyzed", "comparison_id": comp["comparison_id"],
                "arms": [a["arm_id"] for a in arms],
                "varied": f.get("varied") or _varied_from_text(arms),
                "held_fixed": f.get("held_fixed") or _held_from_text(arms),
                "finding": f.get("finding") or _finding_text(req, arms),
                "arm_results": [{k: a[k] for k in ("arm_id", "ad_ids", "delivery_ids", "spend_usd", "qualifying_outcomes",
                                                    "cost_per_outcome", "secondary_value_pct", "secondary_counts", "meets_limit",
                                                    "outcome_status", "secondary_status")} for a in arms],
            })
        tests = sub.get("proposed_tests")
        if tests is None:
            tests = self._fallback_tests(req, allocs, segs, rules)
        avail = float(unalloc)
        for t in tests or []:
            if not isinstance(t, dict):
                continue
            row = {"status": "proposed", "comparison_id": None,
                   "arms": [str(a) for a in (t.get("arms") or ["current", "edit"])][:4],
                   "varied": [str(v) for v in (t.get("varied") or [])],
                   "held_fixed": [str(v) for v in (t.get("held_fixed") or [])],
                   "decision_rule": t.get("decision_rule") or _decision_rule(req)}
            ti = t.get("test_inputs") or rules.test
            if ti:
                row.update(test_feasibility(dict(ti), avail))
            out.append(row)
        return out

    # ------------------------------------------------------------ offline fallbacks
    def _fallback_creative(self, req, allocs, segs, cands):
        q = (req.get("question") or "").lower()
        if NEW_CREATIVE.search(q) and not re.search(r"without (?:commissioning|making|producing|creating) a new", q):
            return self._fallback_brief(req, allocs, segs, cands)
        wants = any(k in q for k in ("opening", "timestamp", "creative", "test", "copy", "image", "video", "refresh", "edit"))
        if not wants:
            return []
        if segs:
            best = max(segs, key=lambda s: (s["cta_per_100_playbacks"] or 0))
            first = min(segs, key=lambda s: s["start_ms"])
            if best["start_ms"] > 0:
                return [{"ad_variant_id": best["ad_id"], "element": "video opening", "reference": best["window"],
                         "proposed_change": f"Test a cut that opens with the {best['window']} segment.",
                         "reason": f"That segment drew {best['cta_clicks']} CTA clicks from {best['playbacks_at_start']} playbacks "
                                   f"({best['cta_per_100_playbacks']} per 100) versus {first['cta_per_100_playbacks']} in the opening.",
                         "source_id": best["segment_report_id"]}]
        if allocs:
            ad = self.store.ad(allocs[0]["ad_variant_id"]) or {}
            line = (ad.get("ad_copy") or "").split("\n")[0][:120]
            return [{"ad_variant_id": ad.get("ad_id"), "element": "primary copy", "reference": line,
                     "proposed_change": "Test one copy edit that states the qualifying action more explicitly, keeping media and CTA fixed.",
                     "reason": "Keeps the funded creative while isolating a single change.", "source_id": ad.get("ad_id")}]
        return []

    def _fallback_brief(self, req, allocs, segs, cands):
        """New-creative brief (scene, headline/copy, CTA) built from the best evidence."""
        base_id = allocs[0]["ad_variant_id"] if allocs else next(
            (c.ad_id for c in sorted(cands, key=lambda c: (not c.fundable, -(c.outcomes or 0))) if c.delivery_ids), None)
        ad = self.store.ad(base_id) or {} if base_id else {}
        line = (ad.get("ad_copy") or "").split("\n")[0][:140]
        best = max(segs, key=lambda s: (s["cta_per_100_playbacks"] or 0)) if segs else None
        scene = (f"Open on the moment from {best['ad_id']} at {best['window']} (its strongest CTA segment) within the first 2 seconds"
                 if best else f"Show the product in use in the opening frame, matching {base_id}'s funded placement")
        brief = (f"Scene: {scene}. Headline/copy: keep the proven line \"{line}\" and state the qualifying action "
                 f"({req.get('success_event', '').replace('_', ' ')}). CTA: \"{ad.get('cta') or 'Learn more'}\".")
        return [{"ad_variant_id": None, "element": "new creative brief", "proposed_change": brief,
                 "reference": (best["window"] if best else line), "reason":
                 f"Built from {base_id}'s copy and CTA" + (f" and the {best['window']} segment's CTA rate" if best else "")
                 + "; fund it only after a test shows better qualifying outcomes within the secondary limit.",
                 "source_id": (best["segment_report_id"] if best else base_id)}]

    def _fallback_tests(self, req, allocs, segs, rules=None):
        q = (req.get("question") or "").lower()
        if not (rules and rules.test) and not re.search(r"\b(propose|design|recommend|suggest|draft|sketch|specify)\b[^.]*\b(test|comparison|experiment)\b|follow-up|what to test next|test (?:a|one|the)|buy the [^.]*test\b(?!-)|justify switching", q):
            return []
        base = allocs[0]["ad_variant_id"] if allocs else None
        qq = req.get("question") or ""
        m = (re.search(r"creative question is ['‘\"](.+?)['’\"]", qq) or re.search(r"tests? whether (.+?)[.?]", qq)
             or re.search(r"test that (.+?)[.?]", qq) or re.search(r"try (an? .+?)[.?]", qq)
             or re.search(r"whether (an? .+?) helps", qq) or re.search(r"buy the ([^.]+?) test\b(?!-)", qq) or re.search(r"(?:write|draft) (?:a|one) (testable [^.]+?)[.?]", qq))
        varied = [m.group(1).strip()] if m else (["opening scene"] if segs else ["single creative element"])
        return [{"arms": [f"current {base or 'creative'}", f"{base or 'creative'} with the edit"], "varied": varied,
                 "held_fixed": ["audience", "placement", "offer", "CTA", "spend per arm"], "decision_rule": _decision_rule(req)}]

    def _fallback_rationale(self, req, rules, cands, allocs, unalloc, info):
        by = {(c.ad_id, c.scope_id): c for c in cands}
        parts = []
        for a in allocs:
            c = by[(a["ad_variant_id"], a["scope"]["scope_id"])]
            lab = (self.store.scope(c.scope_id) or {}).get("region") or c.scope_id
            pv = (f"{money(c.primary_value)} per qualifying outcome" if req["objective"] == "cost_per_outcome"
                  else f"{c.outcomes} confirmed outcomes" if req["objective"] == "max_confirmed_outcomes"
                  else f"{money(c.net_value_usd)} observed net contribution")
            parts.append(f"Fund {c.ad_id} in {lab} with {money(a['allocation_usd'])}: {pv} and "
                         f"{req['secondary_metric'].replace('_', ' ')} {c.sec_value_pct}% vs the {req['secondary_operator']} {req['secondary_limit_pct']:g}% limit.")
        if not allocs:
            parts.append("Hold the budget: no eligible ad has a settled primary result that also passes the secondary limit at the cutoff.")
        pend = [c for c in cands if c.eligible and c.sec_status == "pending"]
        if pend:
            c = pend[0]
            parts.append(f"{c.ad_id}'s {req['secondary_metric'].replace('_', ' ')} is pending until {fmt_date(c.sec_settles_on)}, so it cannot be funded today.")
        if unalloc:
            parts.append(f"Leave {money(unalloc)} unallocated because caps or evidence do not support more spend.")
        return " ".join(parts)


# ---------------------------------------------------------------- text helpers
def _merge_rules(base: PlanRules, given) -> PlanRules:
    """LLM rules override the pattern-based ones field by field; a field the
    model leaves out keeps the pattern-based value. To clear a field the model
    sends an explicit empty value (null, [] or {})."""
    d = base.to_dict()
    if isinstance(given, dict):
        d.update(given)
    return PlanRules.from_dict(d)


def _merge_windows(ws):
    ws = sorted(ws)
    out = [list(ws[0])]
    for a, b in ws[1:]:
        if a <= out[-1][1] + 50:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(w) for w in out]


def _extract_json(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def _decision_rule(req):
    obj = {"cost_per_outcome": "lowers cost per qualifying outcome", "max_confirmed_outcomes": "produces more confirmed qualifying outcomes",
           "net_value": "raises net contribution per dollar"}.get(req["objective"], "improves the primary metric")
    op = "at or below" if req["secondary_operator"] in ("<=", "<") else "at or above"
    return (f"Switch if the edit {obj} ({req['success_event'].replace('_', ' ')}) and "
            f"{req['secondary_metric'].replace('_', ' ')} stays {op} {req['secondary_limit_pct']:g}% after both arms settle.")


def _varied_from_text(arms):
    txt = " ".join(a.get("changed_element") or "" for a in arms)
    m = re.search(r"The ([^.]*?) changed from ([^.]+)\.", txt)
    if m:
        return [f"{m.group(1)}: {m.group(2)}"]
    m = re.search(r"([^.]*chang[^.]*)\.", txt)
    return [m.group(1).strip()] if m else ["creative variant"]


def _held_from_text(arms):
    txt = arms[0].get("held_fixed_text") or ""
    m = re.search(r"shared ([^.]+)\.", txt)
    if not m:
        return []
    parts = re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(1))
    return [p.strip() for p in parts if p.strip()]


def _finding_text(req, arms):
    bits = []
    for a in arms:
        ads = "/".join(a["ad_ids"])
        if a["outcome_status"] == "confirmed":
            p = (f"{a['qualifying_outcomes']} qualifying outcomes on {money(a['spend_usd'])}"
                 + (f" ({money(a['cost_per_outcome'])} each)" if a["cost_per_outcome"] else ""))
        else:
            p = f"primary result {a['outcome_status']}"
        if a["secondary_status"] == "confirmed":
            s = f"{req['secondary_metric'].replace('_', ' ')} {a['secondary_counts']} = {a['secondary_value_pct']}% ({'meets' if a['meets_limit'] else 'misses'} the limit)"
        else:
            s = f"{req['secondary_metric'].replace('_', ' ')} {a['secondary_status']}"
        bits.append(f"{a['arm_id']} ({ads}): {p}; {s}.")
    return " ".join(bits)
