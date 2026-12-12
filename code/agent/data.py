"""Evidence store: typed, as_of-aware access to every dataset file.

Nothing here knows about specific clients, cases or expected answers. It only
joins tables by their documented keys (case_id -> scope_id -> delivery_id ->
reports) and applies the reporting cutoff.
"""
from __future__ import annotations

import os
import sqlite3
from functools import lru_cache
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_dataset() -> Path:
    """DATASET_DIR env wins; else ./dataset next to code/; else the official
    starter clone kept beside code/ (hackerrank-orchestrate-december26/dataset)."""
    if os.environ.get("DATASET_DIR"):
        return Path(os.environ["DATASET_DIR"])
    for cand in [REPO_ROOT / "dataset", *sorted(REPO_ROOT.glob("hackerrank-orchestrate-*/dataset"))]:
        if (cand / "marketing_requests.csv").exists():
            return cand
    return REPO_ROOT / "dataset"


DATASET = _find_dataset()

TABLES = {
    "case_scopes": "case_scopes",
    "ad_limits": "ad_limits",
    "ads": "ads",
    "delivery_report": "delivery_report",
    "outcome_reports": "outcome_reports",
    "secondary_reports": "secondary_reports",
    "ab_tests": "ab_tests",
    "video_segment_metrics": "video_segment_metrics",
}


def _nan_to_none(v):
    if isinstance(v, float) and v != v:
        return None
    return v


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: _nan_to_none(v) for k, v in r.items()} for r in df.to_dict("records")]


class EvidenceStore:
    def __init__(self, dataset_dir: Path | str = DATASET):
        self.dir = Path(dataset_dir)
        self.t: dict[str, pd.DataFrame] = {}
        for name, table in TABLES.items():
            con = sqlite3.connect(self.dir / f"{name}.sqlite")
            self.t[name] = pd.read_sql(f'SELECT * FROM "{table}"', con)
            con.close()
        reqs = []
        for fn in ("marketing_requests.csv", "sample_marketing_requests.csv"):
            p = self.dir / fn
            if p.exists():
                df = pd.read_csv(p)
                df["_source_file"] = fn
                reqs.append(df)
        self.requests = pd.concat(reqs, ignore_index=True).drop_duplicates("case_id")
        self.briefs = {}
        bdir = self.dir / "campaign_briefs"
        for p in sorted(bdir.glob("*.md")):
            txt = p.read_text(encoding="utf-8")
            cid = None
            for line in txt.splitlines():
                if "Campaign ID" in line and "`" in line:
                    cid = line.split("`")[1]
                    break
            if cid:
                self.briefs[cid] = {"file": f"campaign_briefs/{p.name}", "text": txt}

    # ---------------- requests / briefs ----------------
    def request(self, case_id: str) -> dict:
        r = self.requests[self.requests.case_id == case_id]
        if r.empty:
            raise KeyError(case_id)
        return records(r)[0]

    def brief(self, campaign_id: str) -> dict | None:
        return self.briefs.get(campaign_id)

    # ---------------- scopes ----------------
    def scopes_for_case(self, case_id: str) -> list[dict]:
        sc = self.t["case_scopes"]
        return records(sc[sc.case_id == case_id])

    def scope(self, scope_id: str) -> dict | None:
        sc = self.t["case_scopes"]
        r = sc[sc.scope_id == scope_id]
        return records(r)[0] if len(r) else None

    # ---------------- ads ----------------
    def ad(self, ad_id: str) -> dict | None:
        a = self.t["ads"]
        r = a[a.ad_id == ad_id]
        return records(r)[0] if len(r) else None

    def ads_for_campaign(self, campaign_id: str, source: str | None = None) -> list[dict]:
        a = self.t["ads"]
        a = a[a.campaign_id == campaign_id]
        if source:
            a = a[a.ad_source == source]
        return records(a)

    def media_path(self, ad_id: str) -> Path | None:
        ad = self.ad(ad_id)
        if not ad or not ad.get("media_path"):
            return None
        p = self.dir / ad["media_path"]
        return p if p.exists() else None

    # ---------------- deliveries & reports ----------------
    def deliveries_for_scopes(self, scope_ids: list[str], as_of: str | None = None) -> list[dict]:
        d = self.t["delivery_report"]
        d = d[d.scope_id.isin(scope_ids)]
        if as_of:
            d = d[d.delivery_date <= as_of]
        return records(d.sort_values(["scope_id", "ad_id", "delivery_date"]))

    def delivery(self, delivery_id: str) -> dict | None:
        d = self.t["delivery_report"]
        r = d[d.delivery_id == delivery_id]
        return records(r)[0] if len(r) else None

    def outcome_reports(self, delivery_ids: list[str], as_of: str | None = None) -> list[dict]:
        o = self.t["outcome_reports"]
        o = o[o.delivery_id.isin(delivery_ids)]
        if as_of:
            o = o[o.reported_on <= as_of]
        return records(o.sort_values(["delivery_id", "event", "reported_on"]))

    def secondary_reports(self, delivery_ids: list[str], as_of: str | None = None) -> list[dict]:
        s = self.t["secondary_reports"]
        s = s[s.delivery_id.isin(delivery_ids)]
        if as_of:
            s = s[s.reported_on <= as_of]
        return records(s.sort_values(["delivery_id", "metric", "reported_on"]))

    def future_secondary_reports(self, delivery_ids: list[str], as_of: str) -> list[dict]:
        """Reports published after the cutoff. Used ONLY by the evaluator to
        check that the agent did not leak them; never shown to the agent."""
        s = self.t["secondary_reports"]
        s = s[s.delivery_id.isin(delivery_ids) & (s.reported_on > as_of)]
        return records(s)

    def ad_limits(self, scope_ids: list[str], as_of: str | None = None, include_future: bool = False) -> list[dict]:
        l = self.t["ad_limits"]
        l = l[l.scope_id.isin(scope_ids)]
        if as_of and not include_future:
            l = l[l.reported_on <= as_of]
        return records(l.sort_values(["scope_id", "ad_id", "reported_on", "effective_on"]))

    def ab_tests(self, delivery_ids: list[str], as_of: str | None = None) -> list[dict]:
        ab = self.t["ab_tests"]
        comps = ab[ab.delivery_id.isin(delivery_ids)].comparison_id.unique()
        ab = ab[ab.comparison_id.isin(comps)]
        if as_of:
            ab = ab[ab.reported_on <= as_of]
        return records(ab.sort_values(["comparison_id", "arm_id"]))

    def video_segments(self, delivery_ids: list[str], as_of: str | None = None) -> list[dict]:
        v = self.t["video_segment_metrics"]
        v = v[v.delivery_id.isin(delivery_ids)]
        if as_of:
            v = v[v.reported_on <= as_of]
        return records(v.sort_values(["delivery_id", "segment_start_ms"]))

    def peer_scopes(self) -> list[dict]:
        sc = self.t["case_scopes"]
        return records(sc[sc.case_id.isna()])


@lru_cache(maxsize=1)
def get_store() -> EvidenceStore:
    return EvidenceStore()
