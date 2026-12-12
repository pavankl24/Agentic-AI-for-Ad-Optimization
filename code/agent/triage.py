"""Rank requests by how much judgement they need, so a small daily LLM budget
(e.g. a free API tier) goes to the cases the pattern-based rules handle worst.

Signals are generic wording/evidence features, never case ids or client names.
"""
from __future__ import annotations

import re

from .data import EvidenceStore

CREATIVE_NOTE = re.compile(r"must (show|feature|open|include|appear)|placement|visible|caption|forward[- ]facing|side[- ]on|"
                           r"aspect|vertical|first \d+ (seconds|frames)|on[- ]screen|logo|product shot|creative fit", re.I)
OPTIONS = re.compile(r"\b(standard|accelerated|option [ab12]|either|alternatively|two quotes?)\b", re.I)
TEST_Q = re.compile(r"\b(test|experiment|a/b|follow-up|testable|switching)\b", re.I)
CREATIVE_Q = re.compile(r"\b(creative|copy|headline|frame|video|image|hook|cta|thumbnail|edit|refresh)\b", re.I)
SOFT = re.compile(r"provisional|superseded|next cycle|not approved|dashboard|placeholder|replac|reconcil", re.I)


def hardness(store: EvidenceStore, req: dict) -> tuple[int, list[str]]:
    q = req.get("question") or ""
    sids = [s["scope_id"] for s in store.scopes_for_case(req["case_id"])]
    notes = " ".join(str(l.get("reason") or "") for l in store.ad_limits(sids, req["as_of"]))
    score, why = 0, []

    def add(pts, reason):
        nonlocal score
        score += pts
        why.append(reason)

    if CREATIVE_NOTE.search(notes) or CREATIVE_NOTE.search(q):
        add(4, "creative/placement requirement")
    if OPTIONS.search(notes) or OPTIONS.search(q):
        add(2, "several options to choose between")
    if TEST_Q.search(q):
        add(2, "test design or pricing")
    if re.search(r"delivery_\d+", q):
        add(2, "named reference delivery")
    if any(a["ad_source"] == "peer" for a in store.ads_for_campaign(req["campaign_id"])):
        add(1, "peer benchmark")
    if CREATIVE_Q.search(q):
        add(1, "creative question")
    if SOFT.search(notes):
        add(1, "notes that may change a limit")
    if re.search(r"new creative|creative brief|a brief for (?:one |a )?new|new (?:still[- ]image |video )?(?:ad|video|image|concept)\b", q, re.I) \
            and not re.search(r"without (?:commissioning|making|producing|creating) a new", q, re.I):
        add(3, "new creative brief requested")
    if re.search(r"\blanguage|translat|telugu|hindi|marathi|tamil|spanish|japanese", q, re.I):
        add(2, "language comparison")
    if len(q) > 600:
        add(1, "long request")
    return score, why


def rank_cases(store: EvidenceStore, ids: list[str]) -> list[tuple[str, int, list[str]]]:
    rows = [(cid, *hardness(store, store.request(cid))) for cid in ids]
    return sorted(rows, key=lambda r: (-r[1], r[0]))
