"""Local dashboard for the campaign agent.

    python code/ui/app.py                 # http://127.0.0.1:8600
    python code/ui/app.py --port 9000 --no-browser

Uses only the standard library plus what the agent already needs. It reads
output.csv, the traces and the dataset. Re-running a case from the page writes
to code/traces/ui only, so output.csv and the submission traces never change.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path.insert(0, str(CODE))

from agent.data import REPO_ROOT, get_store  # noqa: E402
from agent.llm import LLMClient, QuotaExhausted  # noqa: E402
from agent.planner import apply_rules  # noqa: E402
from agent.rules import PlanRules  # noqa: E402
from agent.runner import CaseAgent  # noqa: E402

_spec = importlib.util.spec_from_file_location("campaign_evaluator", CODE / "evaluation" / "main.py")
evaluator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evaluator)

STATIC = HERE / "static"
UI_TRACES = CODE / "traces" / "ui"
SPLITS = {
    "scored": {"source": "marketing_requests.csv", "csv": REPO_ROOT / "output.csv", "report": "evaluation.md"},
    "sample": {"source": "sample_marketing_requests.csv", "csv": CODE / "traces" / "sample_output_pred.csv",
               "report": "evaluation_sample.md"},
}
VERDICT_ROW = re.compile(r"^\| (case_\w+) \| (PASS|WARN|FAIL) \|", re.M)


class FileCache:
    """Parse a file once and again only when it changes on disk."""

    def __init__(self):
        self.lock = threading.Lock()
        self.items: dict = {}

    def get(self, path: Path, parse, default):
        if not path.exists():
            return default
        stamp = path.stat().st_mtime_ns
        with self.lock:
            hit = self.items.get(path)
            if hit and hit[0] == stamp:
                return hit[1]
            value = parse(path)
            self.items[path] = (stamp, value)
            return value


class Dashboard:
    def __init__(self):
        self.store = get_store()
        self.files = FileCache()
        self.run_lock = threading.Lock()
        self.split_of = {}
        for split, cfg in SPLITS.items():
            for cid in self.store.requests[self.store.requests._source_file == cfg["source"]].case_id:
                self.split_of[cid] = split

    # ---------------- saved results ----------------
    def rows(self, split: str) -> dict:
        return self.files.get(SPLITS[split]["csv"], evaluator.load_rows, {})

    def verdicts(self, split: str) -> dict:
        path = CODE / "evaluation" / SPLITS[split]["report"]
        return self.files.get(path, lambda p: dict(VERDICT_ROW.findall(p.read_text(encoding="utf-8"))), {})

    def trace(self, case_id: str) -> dict | None:
        path = CODE / "traces" / self.split_of[case_id] / f"{case_id}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def expected(self, case_id: str) -> dict | None:
        if self.split_of[case_id] != "sample":
            return None
        r = self.files.get(self.store.dir / "sample_output.csv", evaluator.load_rows, {}).get(case_id)
        return r and {"allocations": r["allocations_json"], "unallocated": r["unallocated_budget_usd"],
                      "refs": r["evidence_refs_json"], "comparisons": r["comparisons_json"]}

    def brand(self, campaign_id: str) -> str:
        text = (self.store.brief(campaign_id) or {}).get("text", "")
        title = text.splitlines()[0].lstrip("# ").strip() if text else campaign_id
        return title.split(" · ")[0]

    # ---------------- API payloads ----------------
    def summary(self) -> dict:
        cases = []
        for req in self.store.requests.to_dict("records"):
            split = self.split_of[req["case_id"]]
            row = self.rows(split).get(req["case_id"])
            spent = sum(a["allocation_usd"] for a in row["allocations_json"]) if row else None
            cases.append({"case_id": req["case_id"], "split": split, "brand": self.brand(req["campaign_id"]),
                          "question": req["question"], "objective": req["objective"], "budget": req["budget_usd"],
                          "allocated": spent, "verdict": self.verdicts(split).get(req["case_id"])})
        llm = LLMClient(usage_path=UI_TRACES / "usage_ui.jsonl")
        return {"cases": cases, "llm": {"enabled": bool(llm.enabled), "model": llm.model}}

    def case(self, case_id: str) -> dict:
        return self.payload(case_id, self.rows(self.split_of[case_id]).get(case_id), self.trace(case_id))

    def payload(self, case_id: str, row: dict | None, trace: dict | None) -> dict:
        req = self.store.request(case_id)
        rules = PlanRules.from_dict((trace or {}).get("final_rules"))
        cands = [c.to_dict() for c in apply_rules(self.store, req, rules) if c.delivery_ids]
        checks, verdict = [], None
        if row:
            verdict, raw = evaluator.evaluate_case(self.store, req, row, trace, self.expected(case_id))
            checks = [{"area": a, "name": n, "ok": ok, "detail": str(d or "")} for a, n, ok, d in raw]
        ads = {}
        for ad_id in {c["ad_id"] for c in cands}:
            ad = self.store.ad(ad_id) or {}
            path = self.store.media_path(ad_id)
            kind = (mimetypes.guess_type(path.name)[0] or "").split("/")[0] if path else None
            ads[ad_id] = {"copy": ad.get("ad_copy"), "cta": ad.get("cta"), "media": kind}
        brief = self.store.brief(req["campaign_id"]) or {}
        keep = ("mode", "rules_source", "final_rules", "steps", "verifier_problems", "elapsed_s")
        return {"case_id": case_id, "split": self.split_of[case_id], "brand": self.brand(req["campaign_id"]),
                "request": {k: v for k, v in req.items() if not k.startswith("_")}, "brief": brief.get("text"),
                "scopes": {s["scope_id"]: s for s in self.store.scopes_for_case(case_id)},
                "candidates": cands, "ads": ads, "row": row, "verdict": verdict, "checks": checks,
                "trace": {k: trace.get(k) for k in keep} if trace else None}

    def run_case(self, case_id: str, use_llm: bool) -> dict:
        llm = None
        if use_llm:
            llm = LLMClient(usage_path=UI_TRACES / "usage_ui.jsonl")
            if not llm.enabled:
                raise ValueError("No LLM key is configured. Add one to code/.env first.")
        with self.run_lock:
            row, trace = CaseAgent(self.store, llm, UI_TRACES).run(case_id)
        row, trace = json.loads(json.dumps([row, trace], default=str))
        row["unallocated_budget_usd"] = float(row["unallocated_budget_usd"])
        return self.payload(case_id, row, trace)


class Handler(BaseHTTPRequestHandler):
    dash: Dashboard
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, status: int = 200):
        body = json.dumps(data, default=str, ensure_ascii=False).encode("utf-8")
        self.send(status, body, "application/json; charset=utf-8")

    def send_file(self, path: Path):
        """Serve a file with byte ranges, which browsers need to seek in a video."""
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not m or int(m[1]) >= len(data):
            return self.send(200, data, ctype, {"Accept-Ranges": "bytes"})
        start, end = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
        self.send(206, data[start:end + 1], ctype,
                  {"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{len(data)}"})

    def handle_route(self, route):
        # only answer to a localhost name, so another site cannot reach this server by pointing its domain here
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            self.close_connection = True
            return self.send_json({"error": "Open this page on localhost."}, 403)
        try:
            route()
        except ConnectionError:
            pass
        except QuotaExhausted:
            self.send_json({"error": "The LLM's daily free quota is used up. Try again after it resets."}, 429)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except Exception as e:
            print(f"{self.path}: {e!r}", file=sys.stderr)
            self.send_json({"error": f"Something failed ({e.__class__.__name__}). See the terminal for details."}, 500)

    def do_GET(self):
        self.handle_route(self.route_get)

    def do_POST(self):
        self.handle_route(self.route_post)

    def route_get(self):
        parts = [unquote(p) for p in urlsplit(self.path).path.split("/") if p]
        if not parts:
            return self.send_file(STATIC / "index.html")
        if parts == ["api", "summary"]:
            return self.send_json(self.dash.summary())
        if parts[:2] == ["api", "case"] and len(parts) == 3 and parts[2] in self.dash.split_of:
            return self.send_json(self.dash.case(parts[2]))
        if parts[0] == "media" and len(parts) == 2:
            path = self.dash.store.media_path(parts[1])
            if path:
                return self.send_file(path)
        if parts[0] == "static" and len(parts) == 2 and parts[1] in {p.name for p in STATIC.iterdir()}:
            return self.send_file(STATIC / parts[1])
        self.send_json({"error": "Not found"}, 404)

    def route_post(self):
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000))
        # another site cannot send a JSON content type without a preflight, which this server never grants
        if (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
            return self.send_json({"error": "Expected JSON"}, 415)
        data = json.loads(body or b"{}")
        if urlsplit(self.path).path != "/api/run" or data.get("case_id") not in self.dash.split_of:
            return self.send_json({"error": "Not found"}, 404)
        self.send_json(self.dash.run_case(data["case_id"], data.get("mode") == "llm"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Local dashboard for the campaign agent")
    ap.add_argument("--port", type=int, default=8600)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    mimetypes.add_type("text/javascript", ".js")  # Windows registries often map .js to text/plain
    mimetypes.add_type("text/css", ".css")
    print("Loading the dataset...", flush=True)
    Handler.dash = Dashboard()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}"
    print(f"Dashboard ready at {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
