# Campaign optimization agent ("Are the Campaigns Working?")

An LLM agent that decides which ads to fund, where, and how much for each marketing request, recommends creative edits or A/B tests, leaves unsupported money unallocated, and explains the plan. A separate evaluator reviews every case from evidence to decision.

## Architecture

```
request ─► planned retrieval (tools) ─► LLM agent loop ─► deterministic planner ─► verifier ─► output row + trace
            brief, scopes,              reads request,      allocations, metrics,   hard checks;    evaluator
            performance table,          limit notes,        test pricing, A/B arm   fallback to     (independent
            limits, A/B tests,          creatives; sets     results                 pattern rules   recompute)
            video segments, peers       PlanRules + writes
                                        narrative
```

| Module | Role |
|---|---|
| `agent/data.py` | Evidence store over every sqlite/CSV/brief. Joins case_id → scope_id → delivery_id → reports and applies the `as_of` cutoff. |
| `agent/metrics.py` | Ad × scope candidate table: spend, latest qualifying outcomes, secondary rate with status (confirmed/pending/unavailable), limit check, caps, block reasons. |
| `agent/rules.py` | `PlanRules`: request-specific rules (min outcomes, closed markets, shared caps, signed blocks, unit contributions, incentives, reports to ignore, test pricing). The LLM fills it; a pattern reader is the offline fallback and an evaluator cross-check. |
| `agent/planner.py` | Deterministic allocator (greedy by objective with shared scope caps, ad limits, shared caps, single-block mode), A/B arm analysis, video segment engagement, test cost/timing feasibility. |
| `agent/media.py` | Creative inspection: Pillow/ffmpeg facts + vision-LLM descriptions of images and timestamped video frames (cached per file). |
| `agent/llm.py` | Provider-swappable OpenAI-compatible client with tool calling, retries, rate limit, response cache and a usage ledger. |
| `agent/runner.py` | The agent loop and tools (`inspect_creative`, `get_records`, `simulate_allocation`, `test_feasibility`, `submit_plan`) and output assembly. |
| `agent/verifier.py` | Hard constraints: eligible scope, caps, budget, confirmed secondary within limit, reconciliation. |
| `evaluation/main.py` | Evaluator → `evaluation/evaluation.md` (one verdict per case) and `evaluation/usage_report.md`. |

Why hybrid: the LLM does what needs judgment (reading free-text constraints, signed limit notes, creative/placement fit, comparison interpretation, writing the plan); arithmetic that must reconcile (budgets, caps, rates) is deterministic and verified, so the model cannot break the budget or fund an ad that misses the client's limit.

## Layout

```
OrchestrateHackathon/                 <- this project (run commands from here)
├── code/                             <- agent, evaluator, prompts (zipped for submission)
├── output.csv                        <- generated predictions
├── log.txt, HANDOFF.md
└── hackerrank-orchestrate-december26/  <- untouched official starter clone (dataset only)
```

The dataset is found automatically (`./dataset`, else `./hackerrank-orchestrate-*/dataset`); set `DATASET_DIR` to override.

## Setup and run (from the OrchestrateHackathon folder)

```bash
pip install -r code/requirements.txt
cp code/.env.example code/.env      # fill GEMINI_API_KEY (free tier) or switch to Anthropic
python3 code/main.py --check        # one tiny request: confirms key + model
python3 code/precache_media.py      # look at every ad image/video once (cached in code/cache/media)
python3 code/main.py --split sample # 37 samples -> code/traces/sample_output_pred.csv
python3 code/evaluation/main.py --split sample
python3 code/main.py                # 500 scored requests -> ./output.csv
python3 code/evaluation/main.py     # -> code/evaluation/evaluation.md, usage_report.md
```

`--offline` runs without an LLM (pattern rules + templated narrative). `--workers N` parallelises; `--resume` reuses finished traces. On the Gemini free tier keep `--workers 2`; if the daily quota runs out, unfinished cases get the offline plan in the CSV and the same command with `--resume` finishes them with the LLM later.

## Dashboard

```bash
python code/ui/app.py               # opens http://127.0.0.1:8600
```

A local page for browsing every request: the budget split, the options considered against the client's limit, creatives with suggested edits, A/B tests, evaluator checks, cited evidence and the agent trace. It needs no packages beyond `requirements.txt` and no build step. "Re-run with rules" and "Run with LLM" run the agent on one case as a preview: they write to `code/traces/ui/` and never change `output.csv` or the submission traces. "Run with LLM" uses the key in `code/.env` and counts against its quota. Use `--port` to change the port and `--no-browser` to skip opening a tab.

## How comparisons are used
Completed A/B tests whose deliveries ran in the case's scopes are analysed per arm (spend, qualifying outcomes, cost per outcome, secondary counts and limit check, pending status). The LLM states what was varied/held fixed and credits an element only when the test isolates it. Proposed tests state arms, varied, held fixed and a decision rule; when prices/dates are given the planner adds `estimated_cost_usd`, `available_for_test_usd` (budget left after the rollout), `fits_budget` and `fits_deadline`.

## Nondeterminism
LLM outputs can vary between runs; Gemini 3.x and Haiku 5.5 take no temperature setting, and identical requests are served from `code/cache/llm`. Allocations are computed deterministically from the LLM-chosen rules and verified, so variation mostly affects narrative fields. Each submit_plan is validated (hard constraints, rationale names every funded ad, well-formed tests) and the model gets one chance to fix problems before the verifier falls back to the pattern-based rules. Rules the model omits keep the pattern-based value.
