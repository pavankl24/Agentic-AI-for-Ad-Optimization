"""Run the campaign agent over marketing requests and write output.csv.

Usage (from the repository root):
    python3 code/main.py                       # all 500 scored requests -> ./output.csv
    python3 code/main.py --split sample        # 37 sample requests -> code/traces/sample_output_pred.csv
    python3 code/main.py --cases case_36,case_54 --workers 1
    python3 code/main.py --offline             # no LLM: heuristic rule reading + templated narrative

LLM configuration comes from environment variables or code/.env (see code/.env.example).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from agent.data import REPO_ROOT, get_store  # noqa: E402
from agent.llm import load_dotenv  # noqa: E402
from agent.llm import LLMClient  # noqa: E402
from agent.runner import CaseAgent  # noqa: E402
from agent.llm import QuotaExhausted  # noqa: E402
from agent.triage import rank_cases  # noqa: E402

COLUMNS = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
           "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]


def to_csv_row(row: dict) -> dict:
    out = {}
    for k in COLUMNS:
        v = row[k]
        out[k] = json.dumps(v, ensure_ascii=False, separators=(",", ":")) if k.endswith("_json") else v
    return out


def check_llm() -> int:
    llm = LLMClient(usage_path=HERE / "traces" / "usage_check.jsonl")
    print(f"provider={llm.provider} model={llm.model} vision={'on' if llm.vision_enabled else 'off'}")
    if not llm.enabled:
        print("NOT CONFIGURED: put ANTHROPIC_API_KEY=... in code/.env (see code/.env.example).")
        return 1
    try:
        llm.use_cache = False
        msg = llm.chat([{"role": "user", "content": "Reply with the single word: ready"}], tag="check")
        print("API OK, model replied:", (msg.get("content") or "").strip()[:80])
        if llm.vision_enabled:
            from agent.media import contact_sheet  # noqa: F401  (import check only)
            from PIL import Image
            import io
            buf = io.BytesIO()
            Image.new("RGB", (64, 64), (200, 30, 30)).save(buf, format="JPEG")
            print("Vision OK:", llm.describe_images([buf.getvalue()], "What colour is this square? One word.")[:60])
        if llm.provider != "anthropic":
            _list_models(llm)
        return 0
    except Exception as e:
        print("API ERROR:", e.__class__.__name__, str(e)[:400])
        if llm.provider != "anthropic":
            _list_models(llm)
        return 2


def _list_models(llm):
    import requests
    try:
        r = requests.get(f"{llm.base_url}/models", headers={"Authorization": f"Bearer {llm.api_key}"}, timeout=30)
        names = [m.get("id", "") for m in r.json().get("data", [])]
        flash = [n for n in names if "flash" in n or "gemma" in n] or names
        print("Models your key can use (LLM_MODEL / LLM_FALLBACK_MODELS):", ", ".join(n.replace("models/", "") for n in flash[:25]))
    except Exception as e:
        print("Could not list models:", e)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["scored", "sample"], default="scored")
    ap.add_argument("--cases", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--resume", action="store_true", help="reuse traces already written for a case")
    ap.add_argument("--check", action="store_true", help="send one tiny request to confirm the API key and model work")
    ap.add_argument("--llm-budget", type=int, default=0,
                    help="send at most N not-yet-planned cases to the LLM, hardest first (free tiers); the rest use "
                         "pattern rules, and cases already planned by the LLM are reused")
    ap.add_argument("--rank", action="store_true", help="print the hardness ranking and exit")
    a = ap.parse_args(argv)
    if a.check:
        return check_llm()

    store = get_store()
    src = "marketing_requests.csv" if a.split == "scored" else "sample_marketing_requests.csv"
    ids = list(store.requests[store.requests._source_file == src].case_id)
    if a.cases:
        ids = [c.strip() for c in a.cases.split(",") if c.strip()]
    if a.limit:
        ids = ids[: a.limit]
    trace_dir = HERE / "traces" / a.split
    if a.rank:
        for cid, sc, why in rank_cases(store, ids):
            print(f"{cid}\t{sc}\t{'; '.join(why)}")
        return 0
    llm = None if a.offline else LLMClient(usage_path=HERE / "traces" / f"usage_{a.split}.jsonl")
    if llm is not None and not llm.enabled:
        print("LLM not configured (LLM_API_KEY/LLM_MODEL/LLM_BASE_URL); running offline mode.", file=sys.stderr)
        llm = None
    agent = CaseAgent(store, llm, trace_dir)
    out_path = Path(a.out) if a.out else (REPO_ROOT / "output.csv" if a.split == "scored" and not a.cases and not a.limit
                                          else HERE / "traces" / f"{a.split}_output_pred.csv")

    rows, errors, quota_cases = {}, [], []
    offline_agent = CaseAgent(store, None, trace_dir)

    def llm_done(cid):
        tp = trace_dir / f"{cid}.json"
        if not tp.exists():
            return False
        tr = json.loads(tp.read_text())
        return bool(tr.get("output")) and tr.get("rules_source") in ("llm", "heuristic_fallback")

    llm_set = None
    if llm is not None and a.llm_budget:
        a.resume = True
        todo = [r for r in rank_cases(store, ids) if not llm_done(r[0])]
        llm_set = {r[0] for r in todo[: a.llm_budget]}
        print(f"LLM budget: {len(llm_set)} hardest unplanned cases go to the LLM "
              f"({sum(llm_done(c) for c in ids)} already planned, {len(todo) - len(llm_set)} wait for a later run)",
              file=sys.stderr)

    def work(cid):
        tp = trace_dir / f"{cid}.json"
        if a.resume and tp.exists():
            tr = json.loads(tp.read_text())
            # with an LLM, only reuse cases the LLM actually planned (or that the verifier corrected)
            if tr.get("output") and (llm is None or tr.get("rules_source") in ("llm", "heuristic_fallback")):
                return cid, tr["output"]
        if llm_set is not None and cid not in llm_set:
            return cid, offline_agent.run(cid)[0]
        try:
            row, _ = agent.run(cid)
        except QuotaExhausted:
            # keep the CSV complete with the pattern-based plan (trace marked heuristic),
            # so `--resume` re-runs this case with the LLM once quota is back
            quota_cases.append(cid)
            row, _ = offline_agent.run(cid)
        return cid, row

    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        futs = {ex.submit(work, c): c for c in ids}
        for i, f in enumerate(as_completed(futs), 1):
            cid = futs[f]
            try:
                _, row = f.result()
                rows[cid] = row
            except Exception as e:  # keep going; record the failure
                errors.append((cid, repr(e)))
            if i % 25 == 0 or i == len(ids):
                print(f"[{i}/{len(ids)}] done, {len(errors)} errors", file=sys.stderr)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        for cid in ids:
            if cid in rows:
                w.writerow(to_csv_row(rows[cid]))
    print(f"wrote {len(rows)} rows to {out_path}")
    for cid, e in errors:
        print("ERROR", cid, e, file=sys.stderr)
    if quota_cases:
        print(f"\nDAILY QUOTA USED UP: {len(quota_cases)} cases got the offline plan for now. "
              f"When the quota resets, run the same command again with --resume to finish them with the LLM.",
              file=sys.stderr)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
