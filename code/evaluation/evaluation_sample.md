# Evaluation report (sample run)

Output: `sample_output_pred.csv` with 37 rows for 37 requests. Header matches template: **True**.

## How the evaluator works

Each case is reviewed from evidence to decision using the agent trace, the output row and an independent recomputation from the raw sqlite tables (not the agent's metric code):

- **Evidence**: request and brief retrieved; every cited id exists; nothing reported after `as_of` is cited; funded scopes are cited; only this case's scopes are used.
- **Reasoning**: every primary/secondary metric is recomputed from deliveries + latest visible reports; `meets_limit` is re-derived; analyzed comparisons use real comparison ids; proposed tests state arms, varied, held-fixed and a decision rule; priced tests reconcile cost with the post-rollout balance; creative recommendations cite real ads/segments and creatives were inspected when the request depends on them; requested citations (timestamp, image detail, copy line), video window bounds, new-creative briefs (scene, copy, CTA), test timing and null values for pending metrics are present.
- **Decision**: hard constraints (eligible scopes, scope caps shared across ads, ad limits, budget, secondary limit, unallocated reconciliation); independent secondary check on funded rows; no supported placement left idle while budget remains; funded ad is the best eligible option in its scope; only the client's own campaign ads are funded (never peer ads); copy-vs-audience language addressed for funded rows; rationale consistent with the plan; LLM rule reading cross-checked against the pattern reader.
- **Sample** (sample split only): allocations, unallocated budget, evidence recall and comparison types vs `sample_output.csv`.

Verdicts: PASS = all checks pass; WARN = soft check needs review; FAIL = a hard check failed.

## Summary

- Verdicts: PASS 33, WARN 4, FAIL 0
- Rule source per case: {'heuristic': 37}
- evidence: 244 checks passed, 0 warnings, 0 failed
- reasoning: 156 checks passed, 3 warnings, 0 failed
- decision: 211 checks passed, 0 warnings, 0 failed
- sample: 146 checks passed, 2 warnings, 0 failed

## Verdict per case

| case_id | verdict | notes |
|---|---|---|
| case_01 | WARN | 24/25 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_02 | PASS | 20/20 checks passed |
| case_03 | PASS | 21/21 checks passed |
| case_04 | PASS | 19/19 checks passed |
| case_05 | PASS | 20/20 checks passed |
| case_06 | PASS | 20/20 checks passed |
| case_07 | PASS | 21/21 checks passed |
| case_08 | PASS | 21/21 checks passed |
| case_09 | PASS | 22/22 checks passed |
| case_10 | PASS | 21/21 checks passed |
| case_11 | PASS | 21/21 checks passed |
| case_12 | PASS | 19/19 checks passed |
| case_13 | PASS | 18/18 checks passed |
| case_14 | PASS | 20/20 checks passed |
| case_15 | PASS | 19/19 checks passed |
| case_16 | PASS | 21/21 checks passed |
| case_17 | PASS | 21/21 checks passed |
| case_18 | PASS | 21/21 checks passed |
| case_19 | PASS | 19/19 checks passed |
| case_20 | PASS | 22/22 checks passed |
| case_21 | PASS | 19/19 checks passed |
| case_22 | PASS | 20/20 checks passed |
| case_23 | PASS | 19/19 checks passed |
| case_24 | PASS | 20/20 checks passed |
| case_25 | PASS | 19/19 checks passed |
| case_26 | WARN | 20/21 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_27 | PASS | 21/21 checks passed |
| case_28 | PASS | 21/21 checks passed |
| case_29 | PASS | 19/19 checks passed |
| case_30 | PASS | 23/23 checks passed |
| case_31 | PASS | 19/19 checks passed |
| case_32 | PASS | 21/21 checks passed |
| case_33 | WARN | 20/21 checks passed. WARN evidence recall vs worked plan 62% |
| case_34 | WARN | 19/21 checks passed. WARN creative inspected when the request depends on it: 0 inspections; WARN evidence recall vs worked plan 62% |
| case_35 | PASS | 19/19 checks passed |
| case_636 | PASS | 23/23 checks passed |
| case_637 | PASS | 25/25 checks passed |
