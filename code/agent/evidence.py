"""Compact, LLM-friendly evidence pack and the evidence_refs builder."""
from __future__ import annotations

from .data import EvidenceStore
from .metrics import Candidate
from .planner import analyze_ab_tests, fmt_date, money, video_segment_summary


def _trim(s, n=260):
    s = (s or "").replace("\n", " / ")
    return s if len(s) <= n else s[: n - 1] + "…"


def brief_summary(store: EvidenceStore, campaign_id: str, n: int = 1800) -> str:
    b = store.brief(campaign_id)
    return _trim(b["text"], n) if b else "(no brief found)"


def candidate_table(cands: list[Candidate]) -> str:
    hdr = ("ad|scope|eligible|scope_cap|ad_limit(id)|room|deliveries|spend|outcomes(status)|primary|"
           "secondary num/den=pct(status)|meets_limit|net_value|fundable_by_default|block_reasons")
    lines = [hdr]
    for c in cands:
        lines.append("|".join(str(x) for x in [
            c.ad_id, c.scope_id, int(c.eligible), c.scope_cap,
            f"{c.ad_limit_usd}({c.ad_limit_id})" if c.ad_limit_id else "-", c.room_usd,
            ",".join(c.delivery_ids) or "-", c.spend_usd,
            f"{c.outcomes}({c.outcome_status}{' settles ' + c.outcome_settles_on if c.outcome_settles_on else ''})",
            c.primary_value,
            f"{c.sec_num}/{c.sec_den}={c.sec_value_pct}({c.sec_status}{' settles ' + c.sec_settles_on if c.sec_settles_on else ''})",
            c.meets_limit, c.net_value_usd, c.fundable, ";".join(c.block_reasons) or "-"]))
    return "\n".join(lines)


def played_windows(pack: dict) -> dict:
    """ad_id -> merged [(start_ms, end_ms)] windows that actually played."""
    raw = {}
    for g in pack.get("video_segments") or []:
        raw.setdefault(g["ad_id"], []).append((int(g["start_ms"]), int(g["end_ms"])))
    out = {}
    for ad, ws in raw.items():
        ws = sorted(set(ws))
        merged = [list(ws[0])]
        for a, b in ws[1:]:
            if a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        out[ad] = [tuple(m) for m in merged]
    return out


def cached_creative_notes(store: EvidenceStore, pack: dict, max_chars: int = 1400) -> list[dict]:
    """Vision descriptions already cached by precache_media.py (no API call here)."""
    from .media import describe, window_times
    pw = played_windows(pack)
    notes = []
    for ad in pack["ads"]:
        a = store.ad(ad["ad_id"]) or {}
        w = pw.get(ad["ad_id"])
        times = window_times(w) if w else None
        for mp in [m.strip() for m in (a.get("media_path") or "").splitlines() if m.strip()]:
            p = store.dir / mp
            if not p.exists():
                continue
            info = describe(p, None, times)
            v = str(info.get("vision") or "")
            if not v or v.startswith("not available") or "failed" in v[:40]:
                continue
            notes.append({"ad_id": ad["ad_id"], "media": mp, "frames_s": info.get("frame_times_s"),
                          "seen": _trim(v, max_chars)})
    return notes


def evidence_pack(store: EvidenceStore, req: dict, cands: list[Candidate]) -> dict:
    scopes = store.scopes_for_case(req["case_id"])
    sids = [s["scope_id"] for s in scopes]
    limits = store.ad_limits(sids, req["as_of"])
    future_limits = [l for l in store.ad_limits(sids, None) if l["reported_on"] > req["as_of"]]
    ads_seen = sorted({c.ad_id for c in cands})
    ads = []
    for a in store.ads_for_campaign(req["campaign_id"]):
        if a["ad_source"] == "campaign" and a["ad_id"] not in ads_seen:
            continue
        ads.append({"ad_id": a["ad_id"], "source": a["ad_source"], "brand": a["brand"], "cta": a["cta"],
                    "media": (a["media_path"] or "").replace("\n", " + ") or "none (text only)",
                    "copy": _trim(a["ad_copy"], 300)})
    # peer deliveries (benchmarks) for peer ads of this campaign
    peer_ids = [a["ad_id"] for a in ads if a["source"] == "peer"]
    d = store.t["delivery_report"]
    peer_dels = d[d.ad_id.isin(peer_ids)]
    # deliveries named in the request text (e.g. "Use delivery_1977 as the reference extract")
    import re
    named = set(re.findall(r"delivery_\d+", req.get("question") or ""))
    extra = d[d.delivery_id.isin(named)]
    import pandas as pd
    peer = pd.concat([peer_dels, extra]).drop_duplicates("delivery_id")
    peer_rows = []
    for r in peer.to_dict("records"):
        if r["delivery_date"] > req["as_of"]:
            continue
        outs = store.outcome_reports([r["delivery_id"]], req["as_of"])
        sc = store.scope(r["scope_id"]) or {}
        peer_rows.append({"delivery_id": r["delivery_id"], "ad_id": r["ad_id"], "scope_id": r["scope_id"],
                          "where": f"{sc.get('region') or sc.get('country')} / {sc.get('audience')} / {sc.get('channel')}",
                          "date": r["delivery_date"], "spend": r["spend_usd"], "impr": r["impressions"], "clicks": r["clicks"],
                          "reports": [{"id": o["report_id"], "event": o["event"], "count": o["count"],
                                       "on": o["reported_on"], "def": _trim(o.get("measurement_definition"), 160)} for o in outs]})
    language_checks = [{"ad_id": c.ad_id, "scope_id": c.scope_id, "audience_language": c.audience_language,
                        "copy_script": c.copy_script, "note": c.language_note}
                       for c in cands if c.language_note and c.eligible]
    return {
        "language_checks": language_checks,
        "request": {k: req.get(k) for k in ("case_id", "campaign_id", "question", "as_of", "decision_deadline", "budget_usd",
                                             "objective", "success_event", "outcome_value_usd", "incentive_cost_usd",
                                             "secondary_metric", "secondary_operator", "secondary_limit_pct")},
        "brief": brief_summary(store, req["campaign_id"]),
        "scopes": [{k: s[k] for k in ("scope_id", "country", "region", "audience", "platform", "channel", "os",
                                       "language", "age_band", "eligible", "max_spend_usd")} for s in scopes],
        "candidate_table": candidate_table(cands),
        "ad_limits_visible_at_cutoff": [{k: l[k] for k in ("limit_id", "scope_id", "ad_id", "max_spend_usd", "remaining_capacity",
                                                          "effective_on", "reported_on")} | {"reason": _trim(l["reason"], 700)} for l in limits],
        "ad_limits_after_cutoff_do_not_use": [l["limit_id"] for l in future_limits],
        "ads": ads,
        "completed_ab_tests": analyze_ab_tests(store, req, cands),
        "video_segments": video_segment_summary(store, req),
        "peer_or_reference_deliveries": peer_rows,
    }


def build_evidence_refs(store: EvidenceStore, req: dict, cands: list[Candidate], allocs: list[dict],
                        ab: list[dict], segs_used: list[str], extra: list[dict] | None = None) -> list[dict]:
    refs, seen = [], set()

    def add(sid, detail):
        if sid and sid not in seen:
            seen.add(sid)
            refs.append({"source_id": sid, "detail": detail})

    obj_txt = {"cost_per_outcome": "Lower cost per", "max_confirmed_outcomes": "Maximize confirmed",
               "net_value": "Maximize net contribution from"}.get(req["objective"], req["objective"])
    add(req["case_id"], f"{obj_txt} {req['success_event'].replace('_', ' ')}. Budget {money(req['budget_usd'])}, "
                        f"{req['secondary_metric'].replace('_', ' ')} {req['secondary_operator']} {req['secondary_limit_pct']:g}%, "
                        f"evidence cutoff {fmt_date(req['as_of'])}.")
    b = store.brief(req["campaign_id"])
    if b:
        add(req["campaign_id"], f"Campaign brief ({b['file']}): goal, qualifying outcome and budget context.")
    funded = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in allocs}
    scopes = {s["scope_id"]: s for s in store.scopes_for_case(req["case_id"])}
    for sid, s in scopes.items():
        lab = s.get("region") or s.get("country")
        if s["eligible"]:
            add(sid, f"Eligible placement in {lab}. Spend cap {money(s['max_spend_usd'])}.")
        elif any(c.scope_id == sid and c.delivery_ids for c in cands):
            add(sid, f"{lab} audience '{s['audience']}' ({s.get('age_band')}, {s.get('os')}) is not eligible for booking.")
    for c in cands:
        if not c.delivery_ids or not c.eligible:
            continue
        lab = scopes[c.scope_id].get("region") or c.scope_id
        for rid in c.outcome_report_ids:
            add(rid, f"{lab} qualifying outcome report for {c.ad_id}: "
                     + (f"{c.outcomes} outcomes on {money(c.spend_usd)} spend." if c.outcome_status == "confirmed" else f"{c.outcome_status}."))
        mname = req["secondary_metric"].replace("_", " ").capitalize()
        for rid in c.sec_report_ids:
            if c.sec_status == "confirmed":
                add(rid, f"{mname} was {c.sec_num} of {c.sec_den} over {c.sec_window_days} days ({c.sec_value_pct}%).")
            elif c.sec_status == "pending":
                add(rid, f"{mname} is pending. Expected {fmt_date(c.sec_settles_on)}.")
            else:
                add(rid, f"{mname} unavailable at cutoff.")
        if c.ad_limit_id and ((c.ad_id, c.scope_id) in funded or (c.ad_limit_usd is not None and c.ad_limit_usd <= 0)):
            add(c.ad_limit_id, f"{c.ad_id} in {lab} limited to {money(c.ad_limit_usd)}: {_trim(c.ad_limit_reason, 140)}")
    for c in cands:
        if (c.ad_id, c.scope_id) in funded:
            for did in c.delivery_ids:
                dd = store.delivery(did)
                add(did, f"{c.ad_id} ran in {scopes[c.scope_id].get('region')} on {fmt_date(dd['delivery_date'])}. "
                         f"{money(dd['spend_usd'])} spent, {dd['impressions']:,} impressions, {dd['clicks']:,} clicks.")
    for comp in ab:
        add(comp["comparison_id"], f"Completed comparison reported {fmt_date(comp['reported_on'])} with arms "
                                   + ", ".join(a["arm_id"] for a in comp["arms"]) + ".")
    for sid in segs_used:
        add(sid, "Video segment engagement used for the creative recommendation.")
    for e in extra or []:
        if e.get("source_id"):
            add(e["source_id"], e.get("detail") or "")
    return refs
