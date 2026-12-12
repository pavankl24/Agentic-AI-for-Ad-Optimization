"""Request-specific decision rules.

The LLM agent reads the free-text request, brief, limit notes and creatives and
fills a `PlanRules` object. The deterministic planner then does the arithmetic.
`heuristic_rules` is an offline fallback (used when no LLM is configured or the
LLM output is invalid) and is also used by the evaluator as an independent
cross-check of the LLM's reading of the request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict


@dataclass
class PlanRules:
    min_outcomes: int | None = None                 # e.g. "Require at least 9 confirmed outcomes"
    exclude_scopes: list[dict] = field(default_factory=list)   # [{scope_id, reason}]
    exclude_ads: list[dict] = field(default_factory=list)      # [{ad_id, scope_id|None, reason}]
    limit_overrides: list[dict] = field(default_factory=list)  # [{ad_id, scope_id, max_spend_usd, source_id, reason}]
    shared_caps: list[dict] = field(default_factory=list)      # [{ad_ids, scope_ids|None, cap_usd, source}]
    exclude_report_ids: list[str] = field(default_factory=list)  # outcome/secondary reports that must not be used
    booking_mode: str = "fill"                      # fill | single_block
    unit_values: dict = field(default_factory=dict)  # {ad_id: contribution per qualifying outcome}
    incentive_per_outcome: float | None = None
    rank_by: str | None = None                      # cost_per_outcome | outcomes_per_dollar | net_value_per_dollar | projected_outcomes | projected_net_value
    require_positive_net: bool = False
    test: dict | None = None                        # proposed test pricing inputs (see planner.test_feasibility)
    notes: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> "PlanRules":
        d = dict(d or {})
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d and d[k] is not None}
        r = cls(**known)
        if r.min_outcomes is not None:
            try:
                r.min_outcomes = int(r.min_outcomes)
            except (TypeError, ValueError):
                r.min_outcomes = None
        if isinstance(r.unit_values, list):  # tool schema form: [{ad_id, value_usd}]
            r.unit_values = {x.get("ad_id"): float(x.get("value_usd")) for x in r.unit_values
                             if isinstance(x, dict) and x.get("ad_id") and x.get("value_usd") is not None}
        if isinstance(r.test, dict) and not any(v not in (None, "", 0) for v in r.test.values()):
            r.test = None
        if r.booking_mode not in ("fill", "single_block"):
            r.booking_mode = "fill"
        return r


_NUM = r"\$?(\d+(?:\.\d+)?)"


def heuristic_rules(req: dict, limits: list[dict]) -> PlanRules:
    """Lightweight reading of common request phrasings. Deliberately generic:
    it keys on wording patterns, never on client names or case ids."""
    q = req.get("question") or ""
    r = PlanRules()
    m = re.search(r"at least (\d+) confirmed outcomes", q, re.I)
    if m:
        r.min_outcomes = int(m.group(1))
    if re.search(r"at most one complete block|no partial blocks|full-budget alternatives|use at most one", q, re.I):
        r.booking_mode = "single_block"
    if re.search(r"projected count|project whole qualifying outcomes", q, re.I):
        r.rank_by = "projected_net_value" if req.get("objective") == "net_value" else "projected_outcomes"
    if re.search(r"leave the budget unallocated if neither offers positive net value", q, re.I):
        r.require_positive_net = True
    # contribution terms written in the request
    for m in re.finditer(r"\$(\d+(?:\.\d+)?) per qualifying unit for (ad_\d+)", q):
        r.unit_values[m.group(2)] = float(m.group(1))
    for m in re.finditer(r"and \$(\d+(?:\.\d+)?) for (ad_\d+)", q):
        r.unit_values[m.group(2)] = float(m.group(1))
    if r.unit_values and req.get("objective") == "net_value" and r.booking_mode == "fill":
        r.booking_mode = "single_block"
        r.rank_by = "projected_net_value"
    # contribution terms written in signed limit notes
    for l in limits:
        reason = l.get("reason") or ""
        if re.search(r"not approved|next-cycle|superseded|provisional", reason, re.I):
            continue
        m = re.search(r"[Cc]ontribution is \$(\d+(?:\.\d+)?)", reason)
        if m and l["ad_id"] not in r.unit_values:
            r.unit_values[l["ad_id"]] = float(m.group(1))
    if req.get("incentive_cost_usd") is not None:
        r.incentive_per_outcome = float(req["incentive_cost_usd"])
    # shared cap stated in the request: take the latest published value at the cutoff
    m = re.search(r"shared cap covers ((?:ad_\d+(?:,? and |, )?)+) together", q)
    if m:
        ads = re.findall(r"ad_\d+", m.group(1))
        best = None
        for mm in re.finditer(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", q):
            d, v = mm.group(1), float(mm.group(2))
            if d <= req["as_of"] and (best is None or d >= best[0]):
                best = (d, v)
        if best:
            r.shared_caps.append({"ad_ids": ads, "scope_ids": None, "cap_usd": best[1], "source": req["case_id"]})
    # experiment pricing in the request
    t = {}
    m = re.search(r"at least \$(\d+(?:\.\d+)?) of media per arm", q) or re.search(r"\$(\d+(?:\.\d+)?) of media for each arm", q) or re.search(r"\$(\d+(?:\.\d+)?)-per-arm", q)
    if m:
        t["per_arm_usd"] = float(m.group(1))
    m = re.search(r"one-time \$(\d+(?:\.\d+)?) setup fee", q)
    if m:
        t["setup_fee_usd"] = float(m.group(1))
    if t:
        t.setdefault("arms", 2)
        t.setdefault("setup_fee_usd", 0.0)
        r.test = t
    if r.test is None and re.search(r"\btest\b|experiment", q, re.I):
        r.test = test_inputs_from_notes(req, limits)
    elif r.test is not None:
        m = re.search(r"(?:review|report|settle|result)[^.]*?by ((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2})", q)
        if m:
            r.test["result_deadline"] = _date_from_text(m.group(1), req["as_of"][:4])
    # stated market closures, e.g. "Boston is closed for this buy" (scope matching done in planner)
    for m in re.finditer(r"([A-Z][\w .–-]+?) is closed for this buy", q):
        r.notes.append(f"closed_region:{m.group(1).strip()}")
    return r


_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                            "september", "october", "november", "december"])}


def _to_num(tok: str):
    tok = tok.lower()
    return float(_WORDNUM[tok]) if tok in _WORDNUM else float(tok)


def _date_from_text(txt: str, year: str) -> str | None:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", txt)
    if m:
        return m.group(1)
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2})\b", txt, re.I)
    if m:
        return f"{year}-{_MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    return None


def test_inputs_from_notes(req: dict, limits: list[dict]) -> dict | None:
    """Pattern reading of a signed test quote in limit notes (fallback for the
    LLM). Uses only notes visible at the cutoff that are not provisional."""
    year = req["as_of"][:4]
    best = None
    for l in sorted(limits, key=lambda x: x["reported_on"]):
        txt = l.get("reason") or ""
        if l["reported_on"] > req["as_of"] or re.search(r"provisional|superseded|too late|not approved", txt, re.I):
            continue
        if not re.search(r"per arm|each arm", txt, re.I):
            continue
        t = {"arms": 2, "source_id": l["limit_id"]}
        m = re.search(r"\$(\d+(?:\.\d+)?) (?:for each arm|per arm)", txt)
        if m:
            t["per_arm_usd"] = float(m.group(1))
        m = re.search(r"setup is \$(\d+(?:\.\d+)?)", txt) or re.search(r"\$(\d+(?:\.\d+)?) (?:one-time )?setup", txt)
        t["setup_fee_usd"] = float(m.group(1)) if m else 0.0
        m = re.search(r"(\d+) (?:distinct|unique) eligible \w+ per arm|must book (\d+) distinct", txt)
        if m:
            t["required_per_arm"] = float(m.group(1) or m.group(2))
        m = re.search(r"(\d+) available per arm", txt)
        if m:
            t["available_per_arm"] = float(m.group(1))
        m = re.search(r"(\d+) (?:assigned )?per arm per day|assign (\d+) per arm each day|(\d+) per arm each day", txt)
        if m:
            t["per_day_per_arm"] = float(next(g for g in m.groups() if g))
        m = re.search(r"[Aa]llow (\w+) (?:more )?days? after delivery", txt)
        if m:
            t["review_days"] = int(_to_num(m.group(1)))
        m = re.search(r"test slot is ([A-Z][a-z]+ \d{1,2})|clearance for the new \w+ begins (\d{4}-\d{2}-\d{2})|[Ss]tart ([A-Z][a-z]+ \d{1,2})", txt)
        if m:
            t["start_date"] = _date_from_text(next(g for g in m.groups() if g), year)
        if "per_arm_usd" in t:
            best = t
    if best is None:
        return None
    q = req.get("question") or ""
    m = re.search(r"(?:report|settle|result)[^.]*?by ((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2})", q) \
        or re.search(r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}) result deadline", q)
    if m:
        best["result_deadline"] = _date_from_text(m.group(1), year)
    return best
