"""Hard-constraint verifier, shared by the agent (to reject bad plans) and by
the evaluator (to score them)."""
from __future__ import annotations

from collections import defaultdict

from .data import EvidenceStore
from .metrics import Candidate


def verify_plan(store: EvidenceStore, req: dict, cands: list[Candidate], allocs: list[dict], unalloc) -> list[str]:
    probs = []
    budget = float(req.get("budget_usd") or 0)
    scopes = {s["scope_id"]: s for s in store.scopes_for_case(req["case_id"])}
    by = {(c.ad_id, c.scope_id): c for c in cands}
    total = 0.0
    per_scope = defaultdict(float)
    for a in allocs:
        ad, sid, amt = a.get("ad_variant_id"), (a.get("scope") or {}).get("scope_id"), float(a.get("allocation_usd") or 0)
        total += amt
        per_scope[sid] += amt
        if amt <= 0:
            probs.append(f"non-positive allocation for {ad}/{sid}")
        s = scopes.get(sid)
        if s is None:
            probs.append(f"{sid} is not a scope of {req['case_id']}")
            continue
        if not s["eligible"]:
            probs.append(f"{sid} is not eligible")
        c = by.get((ad, sid))
        if c is None or not c.delivery_ids:
            probs.append(f"{ad} has no delivery evidence in {sid}")
            continue
        if c.meets_limit is not True:
            probs.append(f"{ad}/{sid} secondary metric not confirmed within limit ({c.sec_status}, meets={c.meets_limit})")
        if c.outcome_status != "confirmed":
            probs.append(f"{ad}/{sid} primary outcome not confirmed")
        if c.room_usd is not None and amt > c.room_usd + 1e-6:
            probs.append(f"{ad}/{sid} allocation {amt} exceeds room {c.room_usd}")
    for sid, amt in per_scope.items():
        cap = (scopes.get(sid) or {}).get("max_spend_usd")
        if cap is not None and amt > cap + 1e-6:
            probs.append(f"{sid} total {amt} exceeds scope cap {cap}")
    if total > budget + 1e-6:
        probs.append(f"allocations {total} exceed budget {budget}")
    if abs((budget - total) - float(unalloc)) > 0.01:
        probs.append(f"unallocated {unalloc} != budget - allocations ({budget - total})")
    return probs
