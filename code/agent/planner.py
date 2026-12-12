"""Deterministic planner: turns evidence + PlanRules into allocations and the
structured output fields. The LLM decides *what rules apply*; this module does
the arithmetic so that budgets, caps and limits always reconcile."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from .data import EvidenceStore
from .metrics import Candidate, build_candidates, r2, rank_key, secondary_check
from .rules import PlanRules


# ---------------------------------------------------------------- helpers
def fmt_date(d: str | None) -> str:
    if not d:
        return "unknown date"
    y, m, dd = d.split("-")
    return f"{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][int(m)-1]} {int(dd)}"


def money(x) -> str:
    if x is None:
        return "n/a"
    x = float(x)
    return f"${x:,.0f}" if abs(x - round(x)) < 1e-9 else f"${x:,.2f}"


def _scope_label(store: EvidenceStore, scope_id: str) -> str:
    s = store.scope(scope_id) or {}
    return s.get("region") or s.get("country") or scope_id


# ---------------------------------------------------------------- rules application
def apply_rules(store: EvidenceStore, req: dict, rules: PlanRules) -> list[Candidate]:
    cands = build_candidates(store, req, rules.exclude_report_ids)
    scopes = {s["scope_id"]: s for s in store.scopes_for_case(req["case_id"])}
    ex_scopes = {e.get("scope_id"): e.get("reason", "excluded by request") for e in rules.exclude_scopes if e.get("scope_id")}
    for note in rules.notes:
        if note.startswith("closed_region:"):
            reg = note.split(":", 1)[1].lower()
            for sid, s in scopes.items():
                if (s.get("region") or "").lower() == reg:
                    ex_scopes.setdefault(sid, f"{s.get('region')} is closed for this buy")
    overrides = {(o.get("ad_id"), o.get("scope_id")): o for o in rules.limit_overrides}
    for c in cands:
        o = overrides.get((c.ad_id, c.scope_id))
        if o and o.get("max_spend_usd") is not None:
            c.ad_limit_usd = float(o["max_spend_usd"])
            c.ad_limit_id = o.get("source_id") or c.ad_limit_id
            c.ad_limit_reason = o.get("reason") or c.ad_limit_reason
            caps = [x for x in (c.scope_cap, c.ad_limit_usd) if x is not None]
            c.room_usd = min(caps) if caps else None
            c.block_reasons = [b for b in c.block_reasons if b != "zero spend room"]
            if c.room_usd is not None and c.room_usd <= 0:
                c.block_reasons.append("zero spend room")
        if c.scope_id in ex_scopes:
            c.block_reasons.append(ex_scopes[c.scope_id])
        for e in rules.exclude_ads:
            if e.get("ad_id") == c.ad_id and (not e.get("scope_id") or e.get("scope_id") == c.scope_id):
                c.block_reasons.append(e.get("reason") or "excluded by request")
        if rules.min_outcomes is not None and c.outcome_status == "confirmed" and (c.outcomes or 0) < rules.min_outcomes:
            c.block_reasons.append(f"only {c.outcomes} confirmed outcomes; request requires at least {rules.min_outcomes}")
        # value per outcome stated per ad (net-value requests)
        val = rules.unit_values.get(c.ad_id)
        if val is None and req.get("outcome_value_usd") is not None:
            val = req["outcome_value_usd"]
        if val is not None and c.outcome_status == "confirmed" and c.outcomes is not None:
            inc = rules.incentive_per_outcome if rules.incentive_per_outcome is not None else (req.get("incentive_cost_usd") or 0)
            c.net_value_usd = r2(c.outcomes * (float(val) - float(inc)) - c.spend_usd)
            c.net_value_per_dollar = r2(c.net_value_usd / c.spend_usd) if c.spend_usd else None
            if req["objective"] == "net_value":
                c.primary_value = c.net_value_usd
                c.block_reasons = [b for b in c.block_reasons if b != "primary metric undefined"]
        c.fundable = not c.block_reasons
    return cands


def _projection(req, rules, c: Candidate, price: float):
    if not c.spend_usd or c.outcomes is None:
        return None, None
    proj = math.floor(price / c.spend_usd * c.outcomes + 1e-9)
    val = rules.unit_values.get(c.ad_id, req.get("outcome_value_usd"))
    net = None
    if val is not None:
        inc = rules.incentive_per_outcome if rules.incentive_per_outcome is not None else (req.get("incentive_cost_usd") or 0)
        net = r2(proj * (float(val) - float(inc)) - price)
    return proj, net


def allocate(req: dict, rules: PlanRules, cands: list[Candidate]):
    budget = float(req.get("budget_usd") or 0)
    pool = [c for c in cands if c.fundable]
    info: dict = {"mode": rules.booking_mode, "ranked": []}
    if rules.booking_mode == "single_block":
        options = []
        for c in pool:
            price = c.ad_limit_usd if c.ad_limit_usd is not None else c.room_usd
            if price is None or price <= 0 or price > budget + 1e-9:
                continue
            if c.scope_cap is not None and price > c.scope_cap + 1e-9:
                continue
            proj, net = _projection(req, rules, c, price)
            options.append((c, price, proj, net))
        by = rules.rank_by or ("projected_net_value" if req["objective"] == "net_value" else "projected_outcomes")
        if by == "projected_net_value":
            options.sort(key=lambda o: -(o[3] if o[3] is not None else -1e9))
        elif by == "cost_per_outcome":
            options.sort(key=lambda o: (o[1] / o[2]) if o[2] else 1e9)
        else:
            options.sort(key=lambda o: (-(o[2] or 0), o[1]))
        info["ranked"] = [{"ad_id": o[0].ad_id, "scope_id": o[0].scope_id, "block_price_usd": o[1],
                           "projected_outcomes": o[2], "projected_net_value_usd": o[3]} for o in options]
        allocs = []
        if options:
            c, price, proj, net = options[0]
            if not (rules.require_positive_net and (net is None or net <= 0)):
                allocs.append({"ad_variant_id": c.ad_id, "scope": {"scope_id": c.scope_id}, "allocation_usd": _num(price)})
        return allocs, _num(budget - sum(a["allocation_usd"] for a in allocs)), info

    # fill mode
    by = rules.rank_by
    def key(c):
        if by == "net_value_per_dollar" or (by is None and req["objective"] == "net_value"):
            return (-(c.net_value_per_dollar if c.net_value_per_dollar is not None else -1e9),)
        if by == "outcomes_per_dollar":
            return (-((c.outcomes or 0) / c.spend_usd if c.spend_usd else 0),)
        if by == "cost_per_outcome":
            return (c.spend_usd / c.outcomes if c.outcomes else 1e9,)
        return rank_key(req, c)
    pool.sort(key=key)
    scope_used = defaultdict(float)
    shared_used = defaultdict(float)
    allocs, remaining = [], budget
    for c in pool:
        if remaining <= 1e-9:
            break
        caps = [remaining]
        if c.scope_cap is not None:
            caps.append(c.scope_cap - scope_used[c.scope_id])
        if c.room_usd is not None:
            caps.append(c.room_usd)
        for i, sc in enumerate(rules.shared_caps):
            if c.ad_id in (sc.get("ad_ids") or []) and (not sc.get("scope_ids") or c.scope_id in sc["scope_ids"]):
                caps.append(float(sc["cap_usd"]) - shared_used[i])
        amt = math.floor(min(caps) + 1e-9)
        if amt <= 0:
            continue
        allocs.append({"ad_variant_id": c.ad_id, "scope": {"scope_id": c.scope_id}, "allocation_usd": amt})
        scope_used[c.scope_id] += amt
        for i, sc in enumerate(rules.shared_caps):
            if c.ad_id in (sc.get("ad_ids") or []) and (not sc.get("scope_ids") or c.scope_id in sc["scope_ids"]):
                shared_used[i] += amt
        remaining -= amt
    info["ranked"] = [{"ad_id": c.ad_id, "scope_id": c.scope_id, "primary": c.primary_value} for c in pool]
    return allocs, _num(budget - sum(a["allocation_usd"] for a in allocs)), info


def _num(x):
    x = round(float(x), 2)
    return int(x) if abs(x - round(x)) < 1e-9 else x


# ---------------------------------------------------------------- decision metrics
def decision_metrics(req: dict, cands: list[Candidate], allocs: list[dict]) -> list[dict]:
    funded = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in allocs}
    rows = []
    for c in cands:
        if not c.delivery_ids:
            continue
        if not c.eligible and (c.ad_id, c.scope_id) not in funded:
            continue
        p_status = c.outcome_status
        if p_status == "confirmed" and c.primary_value is None and req["objective"] != "max_confirmed_outcomes":
            p_status = "unavailable"
        row = {
            "ad_variant_id": c.ad_id,
            "scope": {"scope_id": c.scope_id},
            "spend_usd": c.spend_usd,
            "qualifying_outcomes": c.outcomes,
            "primary": {"name": c.primary_name, "unit": c.primary_unit,
                        "value": c.primary_value if p_status == "confirmed" else None, "status": p_status},
            "secondary": {"name": req["secondary_metric"], "unit": "percent",
                          "value": c.sec_value_pct if c.sec_status == "confirmed" else None,
                          "status": c.sec_status, "limit": req["secondary_limit_pct"],
                          "operator": req["secondary_operator"], "meets_limit": c.meets_limit},
        }
        if c.sec_status == "confirmed":
            row["secondary"]["numerator"] = c.sec_num
            row["secondary"]["denominator"] = c.sec_den
        if c.sec_status == "pending" and c.sec_settles_on:
            row["secondary"]["expected_on"] = c.sec_settles_on
        if c.net_value_usd is not None and req["objective"] == "net_value":
            row["net_value_per_dollar"] = c.net_value_per_dollar
        rows.append(row)
    # funded first, then by primary quality
    rows.sort(key=lambda r: ((r["ad_variant_id"], r["scope"]["scope_id"]) not in funded,))
    return rows


# ---------------------------------------------------------------- comparisons
def analyze_ab_tests(store: EvidenceStore, req: dict, cands: list[Candidate]) -> list[dict]:
    """Completed comparisons whose deliveries ran in this case's scopes."""
    scope_ids = [s["scope_id"] for s in store.scopes_for_case(req["case_id"])]
    dels = store.deliveries_for_scopes(scope_ids, req["as_of"])
    dids = [d["delivery_id"] for d in dels]
    rows = store.ab_tests(dids, req["as_of"])
    by_comp = defaultdict(list)
    for r in rows:
        by_comp[r["comparison_id"]].append(r)
    out = []
    for comp, arms in by_comp.items():
        arm_rows = defaultdict(list)
        for a in arms:
            arm_rows[a["arm_id"]].append(a)
        arm_stats = []
        for arm_id, recs in sorted(arm_rows.items()):
            adids = [x["delivery_id"] for x in recs]
            ds = [store.delivery(x) for x in adids]
            ds = [d for d in ds if d]
            spend = sum(d["spend_usd"] for d in ds)
            outs = store.outcome_reports(adids, req["as_of"])
            secs = store.secondary_reports(adids, req["as_of"])
            n_out, o_status, o_ids = 0, "confirmed", []
            for did in adids:
                ev = [o for o in outs if o["delivery_id"] == did and o["event"] == req["success_event"]]
                if not ev:
                    o_status = "unavailable"
                    continue
                lo = max(ev, key=lambda o: o["reported_on"])
                o_ids.append(lo["report_id"])
                if lo["count"] is None:
                    o_status = "pending"
                else:
                    n_out += int(lo["count"])
            num = den = 0
            s_status, s_ids = "confirmed", []
            for did in adids:
                sv = [s for s in secs if s["delivery_id"] == did and s["metric"] == req["secondary_metric"]]
                if not sv:
                    s_status = "unavailable"
                    continue
                ls = max(sv, key=lambda s: s["reported_on"])
                s_ids.append(ls["report_id"])
                if ls["numerator"] is None:
                    s_status = "pending"
                else:
                    num += int(ls["numerator"])
                    den += int(ls["denominator"] or 0)
            rate = r2(100 * num / den) if s_status == "confirmed" and den else None
            arm_stats.append({
                "arm_id": arm_id, "delivery_ids": adids,
                "ad_ids": sorted({d["ad_id"] for d in ds}), "scope_ids": sorted({d["scope_id"] for d in ds}),
                "spend_usd": r2(spend), "qualifying_outcomes": n_out if o_status == "confirmed" else None,
                "outcome_status": o_status,
                "cost_per_outcome": r2(spend / n_out) if o_status == "confirmed" and n_out else None,
                "secondary_value_pct": rate, "secondary_status": s_status,
                "secondary_counts": f"{num} of {den}" if s_status == "confirmed" else None,
                "meets_limit": secondary_check(rate, req["secondary_operator"], req["secondary_limit_pct"]) if rate is not None else None,
                "outcome_report_ids": o_ids, "secondary_report_ids": s_ids,
                "assignment_method": recs[0]["assignment_method"], "changed_element": recs[0]["changed_element"],
                "held_fixed_text": recs[0]["held_fixed"],
            })
        out.append({"comparison_id": comp, "reported_on": arms[0]["reported_on"], "arms": arm_stats})
    return out


def video_segment_summary(store: EvidenceStore, req: dict) -> list[dict]:
    scope_ids = [s["scope_id"] for s in store.scopes_for_case(req["case_id"])]
    dels = store.deliveries_for_scopes(scope_ids, req["as_of"])
    segs = store.video_segments([d["delivery_id"] for d in dels], req["as_of"])
    ad_of = {d["delivery_id"]: d["ad_id"] for d in dels}
    out = []
    for s in segs:
        start = s["playbacks_at_start"]
        out.append({
            "segment_report_id": s["segment_report_id"], "delivery_id": s["delivery_id"],
            "ad_id": ad_of.get(s["delivery_id"]),
            "window": f"{ms_to_ts(s['segment_start_ms'])}–{ms_to_ts(s['segment_end_ms'])}",
            "start_ms": s["segment_start_ms"], "end_ms": s["segment_end_ms"],
            "playbacks_at_start": start, "playbacks_at_end": s["playbacks_at_end"],
            "retention_pct": r2(100 * s["playbacks_at_end"] / start) if start else None,
            "cta_clicks": s["cta_clicks"],
            "cta_per_100_playbacks": r2(100 * s["cta_clicks"] / start) if start and s["cta_clicks"] is not None else None,
        })
    return out


def ms_to_ts(ms: int) -> str:
    sec = ms / 1000
    m = int(sec // 60)
    s = sec - 60 * m
    if abs(s - round(s)) < 1e-9:
        return f"{m:02d}:{int(round(s)):02d}"
    return f"{m:02d}:{s:04.1f}"


# ---------------------------------------------------------------- test feasibility
def test_feasibility(t: dict, available_usd: float) -> dict:
    """t keys (all optional except per_arm_usd/total_cost_usd):
    per_arm_usd, arms, setup_fee_usd, total_cost_usd, start_date, required_per_arm,
    per_day_per_arm, available_per_arm, review_days, result_deadline."""
    arms = int(t.get("arms") or 2)
    if t.get("total_cost_usd") is not None:
        cost = float(t["total_cost_usd"])
    else:
        cost = float(t.get("per_arm_usd") or 0) * arms + float(t.get("setup_fee_usd") or 0)
    res = {"estimated_cost_usd": _num(cost), "available_for_test_usd": _num(available_usd),
           "fits_budget": cost <= available_usd + 1e-9}
    if t.get("per_arm_usd") is not None:
        res["per_arm_usd"] = _num(t["per_arm_usd"])
        res["affordable_per_arm_usd"] = _num(max(0.0, (available_usd - float(t.get("setup_fee_usd") or 0)) / arms))
        if not res["fits_budget"]:
            res["shortfall_usd"] = _num(cost - available_usd)
    req_n, per_day = t.get("required_per_arm"), t.get("per_day_per_arm")
    if req_n and per_day:
        days = math.ceil(float(req_n) / float(per_day))
        res["delivery_days"] = days
        if t.get("available_per_arm") is not None:
            res["sample_feasible"] = float(t["available_per_arm"]) >= float(req_n)
        if t.get("start_date"):
            rd = date.fromisoformat(t["start_date"]) + timedelta(days=days + int(t.get("review_days") or 0))
            res["result_date"] = rd.isoformat()
            if t.get("result_deadline"):
                res["fits_deadline"] = rd.isoformat() <= t["result_deadline"] and res.get("sample_feasible", True)
    return res
