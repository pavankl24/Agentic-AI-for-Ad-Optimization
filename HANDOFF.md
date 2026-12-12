# HANDOFF (context for the next AI tool / session)

_Last updated: 2026-12-12 ~16:20 UTC_

## Where things live
Project root = `C:\Users\pavan\OneDrive\Desktop\OrchestrateHackathon` (Pavan's own git repo; remote github.com/pavankl24/Agentic-AI-for-Ad-Optimization, branch main). Code in `code/`, outputs at root. The official starter clone `hackerrank-orchestrate-december26/` sits inside, untouched, and is used only for `dataset/` (auto-detected). It is git-ignored by the root repo.

## State
- Full pipeline works end to end. `python3 code/main.py --offline` writes a valid 500-row `output.csv` (header matches template) in ~50s.
- Deterministic engine reproduces **37/37** sample allocations and unallocated amounts.
- Evaluator runs: scored offline run PASS 372 / WARN 128 / FAIL 0; sample run PASS 26 / WARN 11 / FAIL 0. Warnings are mostly "creative not inspected" (needs the LLM/vision run).
- LLM provider (changed 14:10 UTC): **Google Gemini free tier, `gemini-3.8-flash`** via the OpenAI-compatible endpoint (GEMINI_API_KEY in code/.env; no temperature sent; thought signatures replayed via raw tool_calls; daily-quota 429 → QuotaExhausted → offline row + `--resume`). Tool schemas are a plain JSON-schema subset (no type unions/maps) for Gemini. Previously: Anthropic API, model `claude-haiku-5-5` (cheap, vision-capable). Native backend via the official `anthropic` SDK in llm.py (translates the OpenAI-style loop; replays thinking/tool_use blocks unchanged). Tested with a fake SDK client only; **not yet run against the real API** (key goes in code/.env as ANTHROPIC_API_KEY).
- Offline run now: scored PASS 429 / WARN 71 / FAIL 0; sample PASS 33 / WARN 4.
- Creative inspection samples frames from the video window that actually PLAYED (video_segment_metrics) as one labelled contact sheet per call. Verified by eye on JBL case_71: ad_200's played window (0.4-4.4s) is forward-facing outdoor running with the training caption, ad_201's (31.7-35.8s) is side-on with the blue clip; the signed note requires the former, so the LLM must exclude ad_201 (offline mode can't see this).
- Signed test quotes in limit notes are parsed (per arm, setup, required/available/per-day per arm, review days, start date) and the request deadline; feasibility adds result_date/fits_deadline.

## Phases
1. Repo setup (done; cloud push waits on the Claude GitHub App being installed on the repo)
2. Real-API readiness (done): submit_plan validated with one retry, LLM rules merged over pattern hints, judgement guidance in prompts/system.md, `main.py --check`
3. Creative pre-pass (code done): `code/precache_media.py` caches vision descriptions for 256 ad/window combos; runner adds them to the pack as `creative_notes_cached`. Needs the API key to actually run.
4. Sample run with Haiku + tuning (needs key) | 5. Full 500 run + evaluation.md/usage_report.md | 6. Handoff, log, submission packaging

## Free-tier strategy (Pavan's choice, 15:25 UTC)
Gemini free tier = 20 requests/day per model (gemini-3.8-flash). Plan: every case gets the pattern-rule plan; each day run
`python code/main.py --llm-budget N --workers 1` which sends the N hardest not-yet-LLM-planned cases (agent/triage.py
hardness score) to the LLM and reuses earlier LLM-planned traces. LLM_MAX_TURNS=2 (suggested-rules simulation is in the
pack, last turn offers only submit_plan). LLM_FALLBACK_MODELS rotates to other models when one model's daily quota is used
up. `--rank` prints the hardness ranking. Then `python code/evaluation/main.py`.

## Problem-statement audit (16:20 UTC)
Covered: tools for brief/performance/creative, as_of cutoff, A/B analysis per arm, proposed tests with cost vs post-rollout balance and timing, timestamp/copy/image citations, played-window bounds, peer ads never funded, copy-vs-audience language flag (agent/lang.py, `language_checks` in the pack, soft flag not a block), new-creative brief (scene/copy/CTA) fallback, evaluator with one verdict per case + new checks, usage_report with per-model table and output-composition note (merges usage_media.jsonl).
Still open: real LLM runs (free quota), precache vision on hard cases only, code.zip + chat_transcript.zip packaging, agent-trace.zip export.

## Dashboard (code/ui/)
`python code/ui/app.py` serves http://127.0.0.1:8600 (standard library server plus plain HTML/CSS/JS in `code/ui/static/`, no new packages). Palette from Pavan: #F5F5F7 background, #1D1D1F ink, #AAAAAA muted marks, #007AFF accent. It reads output.csv, traces and evaluation*.md live; the case page re-runs the evaluator checks, so it can differ from an older evaluation report. Runs from the page go to `code/traces/ui/` only (leave that folder out of code.zip). It imports agent/ and evaluation/main.py (`evaluate_case`, `load_rows`), so keep those names. "Run with LLM" was tested only with an invalid key (falls back to the rule plan), to save the free quota.

## Architecture (code/)
data.py (evidence store, as_of cutoff) → metrics.py (ad×scope candidate table) → rules.py (PlanRules: LLM-filled, pattern fallback) → planner.py (allocator, A/B analysis, test feasibility) → runner.py (LLM tool loop + output assembly) → verifier.py (hard checks, fallback). media.py = image/video inspection (vision cached). llm.py = OpenAI-compatible client + usage ledger. evaluation/main.py = evaluator + usage report. See code/README.md.

## Key data rules discovered
- Latest report per (delivery, event) visible at as_of wins; null count + settles_on = pending. "Operational dashboard export" never replaces a signed report.
- Secondary = numerator/denominator; fund only confirmed AND within limit (exact limit passes).
- Scope max_spend is shared across ads in the scope; ad limit = latest limit with reported_on and effective_on <= as_of.
- Greedy by objective: cost_per_outcome asc; max_confirmed_outcomes by outcomes/$; net_value by net per $ (outcomes×value − spend).
- Scored questions add rules in text: "at least N confirmed outcomes", single signed blocks (projected = floor(price/hist_spend×outcomes)), contribution terms per ad (in request or limit notes), shared caps with dated values, test pricing (per arm, setup fee, start date, per-day, review days, deadline).

## Next steps
1. Put GEMINI_API_KEY in code/.env (copy code/.env.example), `pip install -r code/requirements.txt`, `python code/main.py --check`, `python code/precache_media.py`, then run `python code/main.py --split sample --workers 4` then `python code/evaluation/main.py --split sample`; compare with offline (33/37 PASS) and tune prompts/system.md. ffmpeg on PATH enables video frames (Windows: `winget install ffmpeg`).
2. Full run `python3 code/main.py`, then `python3 code/evaluation/main.py` (writes evaluation.md + usage_report.md).
3. Spot-check scored templates: test-pricing cases (e.g. "media per arm"), placement-note/creative cases, reference-extract/peer cases.
4. Later: log.txt upkeep, code.zip, chat transcript, submission.

## Rules from Pavan
No AI co-author/contributor lines in commits/PRs/files. Leave this handoff updated at the end of work.
