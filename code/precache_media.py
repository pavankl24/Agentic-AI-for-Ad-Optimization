"""Phase 3: look at every ad image/video once and cache what the vision model sees.

Run this on the machine that can reach the LLM API, before the main run:
    python code/precache_media.py --split all --workers 4

For videos, frames come from the windows that actually played (video_segment_metrics),
so the description matches the version of the ad that ran. Results go to
code/cache/media/ and are reused by inspect_creative and by the evidence pack, so
the agent sees creative facts even when it does not call inspect_creative itself.
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from agent.data import get_store  # noqa: E402
from agent.evidence import evidence_pack, played_windows  # noqa: E402
from agent.llm import LLMClient  # noqa: E402
from agent.media import inspect_ad  # noqa: E402
from agent.planner import apply_rules  # noqa: E402
from agent.rules import PlanRules  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["scored", "sample", "all"], default="all")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true", help="only count what would be inspected")
    a = ap.parse_args(argv)
    st = get_store()
    files = {"scored": ["marketing_requests.csv"], "sample": ["sample_marketing_requests.csv"],
             "all": ["marketing_requests.csv", "sample_marketing_requests.csv"]}[a.split]
    ids = list(st.requests[st.requests._source_file.isin(files)].case_id)
    jobs = {}
    for cid in ids:
        req = st.request(cid)
        pack = evidence_pack(st, req, apply_rules(st, req, PlanRules()))
        pw = played_windows(pack)
        for ad in pack["ads"]:
            if (st.ad(ad["ad_id"]) or {}).get("media_path"):
                w = pw.get(ad["ad_id"])
                jobs[(ad["ad_id"], tuple(w) if w else None)] = w
    print(f"{len(jobs)} ad/window combinations across {len(ids)} cases")
    if a.dry_run:
        return 0
    llm = LLMClient(usage_path=HERE / "traces" / "usage_media.jsonl")
    if not llm.enabled or not llm.vision_enabled:
        print("Vision is not configured. Set ANTHROPIC_API_KEY and LLM_VISION=1 in code/.env.")
        return 1
    done = failed = 0

    def work(k):
        res = inspect_ad(st, k[0], llm, None, jobs[k])
        return any("failed" in str(m.get("vision", "")) for m in res.get("media", []))

    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        for f in as_completed([ex.submit(work, k) for k in jobs]):
            done += 1
            failed += bool(f.result())
            if done % 25 == 0 or done == len(jobs):
                print(f"[{done}/{len(jobs)}] {failed} failed")
    print("Cached in code/cache/media/. Usage:", llm.usage.summary() if hasattr(llm.usage, "summary") else "see traces/usage_media.jsonl")
    return 0 if not failed else 3


if __name__ == "__main__":
    sys.exit(main())
