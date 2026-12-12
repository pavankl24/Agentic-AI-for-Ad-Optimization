"""Deterministic metric computation.

Builds the ad x scope "candidate table" for a request from the evidence store,
using only reports visible by `as_of`. The LLM agent receives this table (and
can query the raw records behind it through tools); the verifier uses the same
functions so that the agent's claims can be checked independently.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field, asdict

from .data import EvidenceStore
from .lang import language_match


def r2(x):
    return None if x is None else round(float(x) + 1e-12, 2)


def latest(reports: list[dict], key: str = "reported_on") -> dict | None:
    return max(reports, key=lambda r: (r[key], r.get("report_id", ""))) if reports else None


def secondary_check(value_pct, operator: str, limit: float):
    if value_pct is None:
        return None
    v = round(value_pct, 6)
    if operator == "<=":
        return v <= limit + 1e-9
    if operator == ">=":
        return v >= limit - 1e-9
    if operator == "<":
        return v < limit
    if operator == ">":
        return v > limit
    return None


@dataclass
class Candidate:
    ad_id: str
    scope_id: str
    eligible: bool
    scope_cap: float | None
    delivery_ids: list[str] = field(default_factory=list)
    spend_usd: float = 0.0
    impressions: int = 0
    clicks: int = 0
    outcomes: int | None = None
    outcome_status: str = "unavailable"   # confirmed | pending | unavailable
    outcome_report_ids: list[str] = field(default_factory=list)
    outcome_settles_on: str | None = None
    funnel: dict = field(default_factory=dict)
    sec_num: int | None = None
    sec_den: int | None = None
    sec_value_pct: float | None = None
    sec_status: str = "unavailable"
    sec_report_ids: list[str] = field(default_factory=list)
    sec_settles_on: str | None = None
    copy_script: str | None = None
    audience_language: str | None = None
    language_match: bool | None = None
    language_note: str | None = None
    sec_window_days: int | None = None
    meets_limit: bool | None = None
    primary_name: str = ""
    primary_value: float | None = None
    primary_unit: str = ""
    net_value_usd: float | None = None
    net_value_per_dollar: float | None = None
    ad_limit_usd: float | None = None
    ad_limit_capacity: int | None = None
    ad_limit_id: str | None = None
    ad_limit_reason: str | None = None
    all_limit_ids: list[str] = field(default_factory=list)
    room_usd: float | None = None
    fundable: bool = False
    block_reasons: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _primary(req: dict, c: Candidate):
    obj = req["objective"]
    val = req.get("outcome_value_usd")
    inc = req.get("incentive_cost_usd") or 0.0
    if c.outcomes is not None and c.outcome_status == "confirmed":
        if val is not None:
            c.net_value_usd = r2(c.outcomes * (val - inc) - c.spend_usd)
            c.net_value_per_dollar = r2(c.net_value_usd / c.spend_usd) if c.spend_usd else None
    if obj == "cost_per_outcome":
        c.primary_name, c.primary_unit = "cost_per_outcome", "USD"
        if c.outcome_status == "confirmed" and c.outcomes:
            c.primary_value = r2(c.spend_usd / c.outcomes)
        elif c.outcome_status == "confirmed" and c.outcomes == 0:
            c.primary_value = None  # undefined: zero denominator
    elif obj == "max_confirmed_outcomes":
        c.primary_name, c.primary_unit = "max_confirmed_outcomes", "count"
        if c.outcome_status == "confirmed":
            c.primary_value = c.outcomes
    elif obj == "net_value":
        c.primary_name, c.primary_unit = "net_value", "USD"
        c.primary_value = c.net_value_usd
    else:
        c.primary_name, c.primary_unit = obj, ""
        c.primary_value = c.outcomes


def pick_ad_limit(limits: list[dict], as_of: str) -> dict | None:
    """Default rule: the most recently reported limit that is already effective
    at the cutoff. The agent sees every limit (with its reason text) and may
    argue for a different one; the verifier then checks the cited limit."""
    vis = [l for l in limits if l["reported_on"] <= as_of and l["effective_on"] <= as_of]
    return latest(sorted(vis, key=lambda l: (l["reported_on"], l["effective_on"])), "reported_on") if vis else None


NON_AUTHORITATIVE = re.compile(r"operational dashboard export|dashboard placeholder", re.I)


def build_candidates(store: EvidenceStore, req: dict, exclude_report_ids: list[str] | None = None) -> list[Candidate]:
    """exclude_report_ids: reports the agent judged unusable (e.g. superseded
    or out-of-definition). Operational dashboard exports never replace a signed
    report by default."""
    as_of = req["as_of"]
    excl = set(exclude_report_ids or [])
    scopes = {s["scope_id"]: s for s in store.scopes_for_case(req["case_id"])}
    dels = store.deliveries_for_scopes(list(scopes), as_of)
    dids = [d["delivery_id"] for d in dels]
    outs = [o for o in store.outcome_reports(dids, as_of)
            if o["report_id"] not in excl and not NON_AUTHORITATIVE.search(o.get("measurement_definition") or "")]
    secs = [x for x in store.secondary_reports(dids, as_of) if x["report_id"] not in excl]
    limits = store.ad_limits(list(scopes), as_of)

    by_key: dict[tuple, list[dict]] = defaultdict(list)
    for d in dels:
        by_key[(d["ad_id"], d["scope_id"])].append(d)
    out_by_del = defaultdict(list)
    for o in outs:
        out_by_del[o["delivery_id"]].append(o)
    sec_by_del = defaultdict(list)
    for s in secs:
        if s["metric"] == req["secondary_metric"]:
            sec_by_del[s["delivery_id"]].append(s)
    lim_by_key = defaultdict(list)
    for l in limits:
        lim_by_key[(l["ad_id"], l["scope_id"])].append(l)

    # include ads that only have a limit row (no delivery) so caps are visible
    keys = set(by_key) | set(lim_by_key)
    cands = []
    for (ad_id, scope_id) in sorted(keys):
        sc = scopes.get(scope_id)
        if sc is None:
            continue
        c = Candidate(ad_id=ad_id, scope_id=scope_id, eligible=bool(sc["eligible"]),
                      scope_cap=sc["max_spend_usd"])
        ds = by_key.get((ad_id, scope_id), [])
        c.delivery_ids = [d["delivery_id"] for d in ds]
        c.spend_usd = r2(sum(d["spend_usd"] for d in ds)) if ds else 0.0
        c.impressions = sum(d["impressions"] for d in ds)
        c.clicks = sum(d["clicks"] for d in ds)
        # primary outcome
        statuses, total = [], 0
        for d in ds:
            evs = [o for o in out_by_del[d["delivery_id"]] if o["event"] == req["success_event"]]
            lo = latest(evs)
            if lo is None:
                statuses.append("unavailable")
                continue
            c.outcome_report_ids.append(lo["report_id"])
            if lo["count"] is None:
                statuses.append("pending")
                c.outcome_settles_on = lo.get("settles_on")
            else:
                statuses.append("confirmed")
                total += int(lo["count"])
            fev = {o["event"] for o in out_by_del[d["delivery_id"]] if o["stage"] == "funnel"}
            for ev in fev:
                lf = latest([x for x in out_by_del[d["delivery_id"]] if x["event"] == ev])
                if lf and lf["count"] is not None:
                    c.funnel[ev] = c.funnel.get(ev, 0) + int(lf["count"])
        if statuses and all(s == "confirmed" for s in statuses):
            c.outcome_status, c.outcomes = "confirmed", total
        elif "pending" in statuses:
            c.outcome_status = "pending"
        # secondary
        sstat, num, den = [], 0, 0
        for d in ds:
            ls = latest(sec_by_del[d["delivery_id"]])
            if ls is None:
                sstat.append("unavailable")
                continue
            c.sec_report_ids.append(ls["report_id"])
            c.sec_window_days = ls["window_days"]
            if ls["numerator"] is None:
                sstat.append("pending")
                c.sec_settles_on = ls.get("settles_on")
                if ls["denominator"] is not None:
                    den += int(ls["denominator"])
            elif not ls["denominator"]:
                sstat.append("unavailable")
            else:
                sstat.append("confirmed")
                num += int(ls["numerator"])
                den += int(ls["denominator"])
        if sstat and all(s == "confirmed" for s in sstat):
            c.sec_status, c.sec_num, c.sec_den = "confirmed", num, den
            c.sec_value_pct = r2(100.0 * num / den)
            c.meets_limit = secondary_check(100.0 * num / den, req["secondary_operator"], req["secondary_limit_pct"])
        elif "pending" in sstat:
            c.sec_status = "pending"
            c.sec_den = den or None
        _primary(req, c)
        # limits
        ls = lim_by_key.get((ad_id, scope_id), [])
        c.all_limit_ids = [l["limit_id"] for l in ls]
        lim = pick_ad_limit(ls, as_of)
        if lim:
            c.ad_limit_id = lim["limit_id"]
            c.ad_limit_usd = lim["max_spend_usd"]
            c.ad_limit_capacity = lim["remaining_capacity"]
            c.ad_limit_reason = lim["reason"]
        caps = [x for x in (c.scope_cap, c.ad_limit_usd) if x is not None]
        if c.ad_limit_usd is None and c.ad_limit_capacity is not None and c.primary_name == "cost_per_outcome" and c.primary_value:
            caps.append(round(c.ad_limit_capacity * c.primary_value, 2))
        c.room_usd = min(caps) if caps else None
        # fundability (default policy; agent may tighten it)
        if not c.eligible:
            c.block_reasons.append("scope not eligible")
        if c.room_usd is not None and c.room_usd <= 0:
            c.block_reasons.append("zero spend room")
        if not ds:
            c.block_reasons.append("no delivery evidence by cutoff")
        if c.outcome_status != "confirmed":
            c.block_reasons.append(f"primary outcome {c.outcome_status}")
        elif c.primary_value is None:
            c.block_reasons.append("primary metric undefined")
        if c.meets_limit is not True:
            c.block_reasons.append("secondary " + ("fails limit" if c.meets_limit is False else c.sec_status))
        ok, cs, exp = language_match((store.ad(ad_id) or {}).get("ad_copy"), sc.get("language"))
        c.copy_script, c.audience_language, c.language_match = cs, sc.get("language"), ok
        # flagged, not blocked: some requests approve a cross-language asset; the agent decides
        c.language_note = (f"copy is in {cs} script but the audience language is {sc.get('language')} ({exp} script)"
                           if ok is False else None)
        c.fundable = not c.block_reasons
        cands.append(c)
    return cands


def rank_key(req: dict, c: Candidate):
    obj = req["objective"]
    if obj == "cost_per_outcome":
        return (c.primary_value if c.primary_value is not None else 1e9, -(c.outcomes or 0))
    if obj == "max_confirmed_outcomes":
        # volume objective: outcomes per dollar so that budget buys the most
        opd = (c.outcomes or 0) / c.spend_usd if c.spend_usd else 0
        return (-opd, -(c.outcomes or 0))
    if obj == "net_value":
        return (-(c.net_value_per_dollar if c.net_value_per_dollar is not None else -1e9),)
    return (0,)


def baseline_allocation(req: dict, cands: list[Candidate], min_outcomes: int | None = None):
    """Greedy reference allocator: fund the best fundable ad x scope first,
    respecting ad caps, shared scope caps and the request budget."""
    budget = float(req["budget_usd"] or 0)
    pool = [c for c in cands if c.fundable and (min_outcomes is None or (c.outcomes or 0) >= min_outcomes)]
    pool.sort(key=lambda c: rank_key(req, c))
    scope_used = defaultdict(float)
    allocs = []
    remaining = budget
    for c in pool:
        if remaining <= 0:
            break
        caps = [remaining]
        if c.scope_cap is not None:
            caps.append(c.scope_cap - scope_used[c.scope_id])
        if c.room_usd is not None:
            caps.append(c.room_usd)
        amt = int(min(caps) + 1e-9)  # whole dollars
        if amt <= 0:
            continue
        allocs.append({"ad_variant_id": c.ad_id, "scope": {"scope_id": c.scope_id}, "allocation_usd": amt})
        scope_used[c.scope_id] += amt
        remaining -= amt
    return allocs, round(budget - sum(a["allocation_usd"] for a in allocs), 2)
