# Evaluation report (scored run)

Output: `output.csv` with 500 rows for 500 requests. Header matches template: **True**.

## How the evaluator works

Each case is reviewed from evidence to decision using the agent trace, the output row and an independent recomputation from the raw sqlite tables (not the agent's metric code):

- **Evidence**: request and brief retrieved; every cited id exists; nothing reported after `as_of` is cited; funded scopes are cited; only this case's scopes are used.
- **Reasoning**: every primary/secondary metric is recomputed from deliveries + latest visible reports; `meets_limit` is re-derived; analyzed comparisons use real comparison ids; proposed tests state arms, varied, held-fixed and a decision rule; priced tests reconcile cost with the post-rollout balance; creative recommendations cite real ads/segments and creatives were inspected when the request depends on them.
- **Decision**: hard constraints (eligible scopes, scope caps shared across ads, ad limits, budget, secondary limit, unallocated reconciliation); independent secondary check on funded rows; no supported placement left idle while budget remains; funded ad is the best eligible option in its scope; rationale consistent with the plan; LLM rule reading cross-checked against the pattern reader.
- **Sample** (sample split only): allocations, unallocated budget, evidence recall and comparison types vs `sample_output.csv`.

Verdicts: PASS = all checks pass; WARN = soft check needs review; FAIL = a hard check failed.

## Summary

- Verdicts: PASS 429, WARN 71, FAIL 0
- Rule source per case: {'heuristic': 500}
- evidence: 3087 checks passed, 0 warnings, 0 failed
- reasoning: 1855 checks passed, 71 warnings, 0 failed
- decision: 2121 checks passed, 0 warnings, 0 failed

## Verdict per case

| case_id | verdict | notes |
|---|---|---|
| case_36 | PASS | 13/13 checks passed |
| case_37 | PASS | 16/16 checks passed |
| case_38 | PASS | 14/14 checks passed |
| case_41 | PASS | 15/15 checks passed |
| case_43 | PASS | 12/12 checks passed |
| case_44 | PASS | 13/13 checks passed |
| case_46 | PASS | 12/12 checks passed |
| case_47 | PASS | 15/15 checks passed |
| case_48 | PASS | 15/15 checks passed |
| case_49 | PASS | 12/12 checks passed |
| case_50 | PASS | 19/19 checks passed |
| case_52 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_54 | PASS | 12/12 checks passed |
| case_55 | PASS | 16/16 checks passed |
| case_57 | PASS | 13/13 checks passed |
| case_58 | PASS | 14/14 checks passed |
| case_59 | PASS | 12/12 checks passed |
| case_60 | PASS | 14/14 checks passed |
| case_61 | PASS | 14/14 checks passed |
| case_62 | PASS | 14/14 checks passed |
| case_63 | PASS | 13/13 checks passed |
| case_64 | PASS | 14/14 checks passed |
| case_65 | PASS | 12/12 checks passed |
| case_67 | PASS | 12/12 checks passed |
| case_68 | PASS | 14/14 checks passed |
| case_70 | PASS | 12/12 checks passed |
| case_71 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_72 | PASS | 14/14 checks passed |
| case_73 | PASS | 13/13 checks passed |
| case_74 | PASS | 12/12 checks passed |
| case_75 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_76 | PASS | 12/12 checks passed |
| case_77 | PASS | 15/15 checks passed |
| case_78 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_80 | PASS | 15/15 checks passed |
| case_81 | PASS | 12/12 checks passed |
| case_82 | PASS | 16/16 checks passed |
| case_83 | PASS | 16/16 checks passed |
| case_85 | PASS | 15/15 checks passed |
| case_86 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_87 | PASS | 13/13 checks passed |
| case_88 | PASS | 20/20 checks passed |
| case_89 | PASS | 15/15 checks passed |
| case_90 | PASS | 12/12 checks passed |
| case_91 | PASS | 19/19 checks passed |
| case_93 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_94 | PASS | 12/12 checks passed |
| case_99 | PASS | 12/12 checks passed |
| case_100 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_101 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_102 | PASS | 12/12 checks passed |
| case_103 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_106 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_107 | PASS | 13/13 checks passed |
| case_109 | PASS | 16/16 checks passed |
| case_111 | PASS | 14/14 checks passed |
| case_112 | PASS | 15/15 checks passed |
| case_113 | PASS | 19/19 checks passed |
| case_114 | PASS | 12/12 checks passed |
| case_115 | PASS | 12/12 checks passed |
| case_116 | PASS | 14/14 checks passed |
| case_117 | PASS | 12/12 checks passed |
| case_118 | PASS | 13/13 checks passed |
| case_119 | PASS | 16/16 checks passed |
| case_121 | PASS | 19/19 checks passed |
| case_122 | PASS | 19/19 checks passed |
| case_123 | PASS | 15/15 checks passed |
| case_124 | PASS | 16/16 checks passed |
| case_126 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_127 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_128 | PASS | 15/15 checks passed |
| case_129 | PASS | 14/14 checks passed |
| case_131 | PASS | 14/14 checks passed |
| case_132 | PASS | 14/14 checks passed |
| case_133 | PASS | 12/12 checks passed |
| case_134 | PASS | 15/15 checks passed |
| case_135 | PASS | 12/12 checks passed |
| case_138 | WARN | 19/20 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_139 | PASS | 13/13 checks passed |
| case_140 | PASS | 12/12 checks passed |
| case_141 | PASS | 14/14 checks passed |
| case_142 | PASS | 12/12 checks passed |
| case_143 | PASS | 16/16 checks passed |
| case_145 | PASS | 12/12 checks passed |
| case_147 | PASS | 14/14 checks passed |
| case_148 | PASS | 14/14 checks passed |
| case_149 | PASS | 12/12 checks passed |
| case_150 | PASS | 16/16 checks passed |
| case_151 | PASS | 14/14 checks passed |
| case_152 | PASS | 12/12 checks passed |
| case_153 | PASS | 19/19 checks passed |
| case_155 | PASS | 12/12 checks passed |
| case_156 | PASS | 16/16 checks passed |
| case_157 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_158 | PASS | 13/13 checks passed |
| case_160 | PASS | 14/14 checks passed |
| case_161 | PASS | 15/15 checks passed |
| case_162 | PASS | 14/14 checks passed |
| case_164 | PASS | 14/14 checks passed |
| case_165 | PASS | 16/16 checks passed |
| case_166 | PASS | 15/15 checks passed |
| case_168 | PASS | 16/16 checks passed |
| case_169 | PASS | 13/13 checks passed |
| case_170 | PASS | 14/14 checks passed |
| case_171 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_172 | PASS | 16/16 checks passed |
| case_173 | PASS | 12/12 checks passed |
| case_175 | PASS | 12/12 checks passed |
| case_176 | PASS | 14/14 checks passed |
| case_177 | PASS | 12/12 checks passed |
| case_178 | PASS | 13/13 checks passed |
| case_179 | PASS | 14/14 checks passed |
| case_180 | PASS | 14/14 checks passed |
| case_182 | PASS | 19/19 checks passed |
| case_183 | PASS | 12/12 checks passed |
| case_184 | PASS | 15/15 checks passed |
| case_188 | PASS | 12/12 checks passed |
| case_189 | PASS | 14/14 checks passed |
| case_190 | PASS | 14/14 checks passed |
| case_191 | WARN | 13/14 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_192 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_193 | PASS | 14/14 checks passed |
| case_195 | WARN | 17/18 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_196 | PASS | 15/15 checks passed |
| case_197 | PASS | 12/12 checks passed |
| case_198 | PASS | 12/12 checks passed |
| case_199 | PASS | 12/12 checks passed |
| case_200 | PASS | 15/15 checks passed |
| case_201 | PASS | 16/16 checks passed |
| case_202 | PASS | 12/12 checks passed |
| case_205 | PASS | 16/16 checks passed |
| case_207 | PASS | 16/16 checks passed |
| case_208 | PASS | 13/13 checks passed |
| case_209 | PASS | 12/12 checks passed |
| case_210 | PASS | 16/16 checks passed |
| case_211 | PASS | 12/12 checks passed |
| case_212 | PASS | 16/16 checks passed |
| case_213 | PASS | 12/12 checks passed |
| case_214 | PASS | 12/12 checks passed |
| case_215 | PASS | 12/12 checks passed |
| case_216 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_217 | PASS | 12/12 checks passed |
| case_218 | PASS | 14/14 checks passed |
| case_219 | PASS | 15/15 checks passed |
| case_221 | PASS | 16/16 checks passed |
| case_222 | PASS | 15/15 checks passed |
| case_224 | PASS | 17/17 checks passed |
| case_225 | PASS | 13/13 checks passed |
| case_226 | PASS | 14/14 checks passed |
| case_227 | PASS | 13/13 checks passed |
| case_228 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_229 | PASS | 14/14 checks passed |
| case_231 | PASS | 14/14 checks passed |
| case_232 | PASS | 16/16 checks passed |
| case_233 | PASS | 19/19 checks passed |
| case_234 | PASS | 12/12 checks passed |
| case_235 | PASS | 16/16 checks passed |
| case_236 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_237 | PASS | 12/12 checks passed |
| case_238 | PASS | 12/12 checks passed |
| case_240 | PASS | 13/13 checks passed |
| case_241 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_242 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_243 | PASS | 14/14 checks passed |
| case_244 | PASS | 15/15 checks passed |
| case_245 | PASS | 13/13 checks passed |
| case_246 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_247 | PASS | 12/12 checks passed |
| case_249 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_250 | PASS | 15/15 checks passed |
| case_251 | PASS | 15/15 checks passed |
| case_253 | PASS | 12/12 checks passed |
| case_254 | PASS | 13/13 checks passed |
| case_255 | PASS | 12/12 checks passed |
| case_256 | PASS | 16/16 checks passed |
| case_257 | PASS | 14/14 checks passed |
| case_258 | PASS | 16/16 checks passed |
| case_260 | PASS | 16/16 checks passed |
| case_261 | PASS | 16/16 checks passed |
| case_263 | PASS | 16/16 checks passed |
| case_264 | PASS | 16/16 checks passed |
| case_265 | PASS | 16/16 checks passed |
| case_266 | PASS | 16/16 checks passed |
| case_267 | PASS | 14/14 checks passed |
| case_268 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_270 | PASS | 12/12 checks passed |
| case_272 | PASS | 12/12 checks passed |
| case_273 | PASS | 12/12 checks passed |
| case_274 | PASS | 12/12 checks passed |
| case_275 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_276 | PASS | 14/14 checks passed |
| case_277 | PASS | 12/12 checks passed |
| case_281 | PASS | 16/16 checks passed |
| case_282 | PASS | 13/13 checks passed |
| case_283 | PASS | 14/14 checks passed |
| case_285 | PASS | 12/12 checks passed |
| case_287 | PASS | 12/12 checks passed |
| case_288 | PASS | 13/13 checks passed |
| case_289 | PASS | 13/13 checks passed |
| case_290 | PASS | 13/13 checks passed |
| case_291 | PASS | 13/13 checks passed |
| case_293 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_294 | PASS | 15/15 checks passed |
| case_295 | PASS | 12/12 checks passed |
| case_296 | PASS | 13/13 checks passed |
| case_297 | PASS | 12/12 checks passed |
| case_298 | PASS | 13/13 checks passed |
| case_299 | PASS | 14/14 checks passed |
| case_300 | PASS | 14/14 checks passed |
| case_302 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_303 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_304 | PASS | 14/14 checks passed |
| case_305 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_306 | PASS | 12/12 checks passed |
| case_307 | PASS | 13/13 checks passed |
| case_308 | PASS | 13/13 checks passed |
| case_309 | PASS | 14/14 checks passed |
| case_311 | PASS | 13/13 checks passed |
| case_312 | PASS | 12/12 checks passed |
| case_313 | PASS | 16/16 checks passed |
| case_314 | PASS | 12/12 checks passed |
| case_315 | WARN | 12/13 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_316 | PASS | 13/13 checks passed |
| case_317 | PASS | 15/15 checks passed |
| case_318 | PASS | 15/15 checks passed |
| case_319 | PASS | 16/16 checks passed |
| case_320 | WARN | 17/18 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_322 | PASS | 14/14 checks passed |
| case_323 | PASS | 14/14 checks passed |
| case_325 | PASS | 13/13 checks passed |
| case_326 | PASS | 14/14 checks passed |
| case_327 | PASS | 13/13 checks passed |
| case_328 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_329 | PASS | 12/12 checks passed |
| case_330 | PASS | 16/16 checks passed |
| case_331 | PASS | 14/14 checks passed |
| case_332 | PASS | 16/16 checks passed |
| case_333 | PASS | 16/16 checks passed |
| case_334 | PASS | 16/16 checks passed |
| case_335 | PASS | 13/13 checks passed |
| case_336 | PASS | 12/12 checks passed |
| case_337 | PASS | 15/15 checks passed |
| case_339 | PASS | 12/12 checks passed |
| case_340 | PASS | 12/12 checks passed |
| case_342 | PASS | 12/12 checks passed |
| case_343 | PASS | 13/13 checks passed |
| case_346 | PASS | 13/13 checks passed |
| case_347 | PASS | 15/15 checks passed |
| case_348 | PASS | 12/12 checks passed |
| case_349 | PASS | 13/13 checks passed |
| case_350 | PASS | 12/12 checks passed |
| case_351 | PASS | 12/12 checks passed |
| case_352 | PASS | 19/19 checks passed |
| case_353 | PASS | 16/16 checks passed |
| case_354 | PASS | 12/12 checks passed |
| case_355 | PASS | 15/15 checks passed |
| case_358 | PASS | 14/14 checks passed |
| case_359 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_360 | PASS | 14/14 checks passed |
| case_361 | PASS | 14/14 checks passed |
| case_362 | PASS | 12/12 checks passed |
| case_364 | PASS | 12/12 checks passed |
| case_365 | PASS | 12/12 checks passed |
| case_366 | PASS | 16/16 checks passed |
| case_367 | PASS | 13/13 checks passed |
| case_370 | PASS | 13/13 checks passed |
| case_371 | PASS | 14/14 checks passed |
| case_372 | WARN | 12/13 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_374 | PASS | 19/19 checks passed |
| case_375 | PASS | 16/16 checks passed |
| case_376 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_377 | PASS | 14/14 checks passed |
| case_378 | PASS | 15/15 checks passed |
| case_379 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_380 | PASS | 12/12 checks passed |
| case_382 | PASS | 13/13 checks passed |
| case_383 | PASS | 16/16 checks passed |
| case_384 | PASS | 14/14 checks passed |
| case_385 | PASS | 13/13 checks passed |
| case_386 | PASS | 16/16 checks passed |
| case_387 | PASS | 12/12 checks passed |
| case_388 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_389 | PASS | 12/12 checks passed |
| case_390 | WARN | 13/14 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_391 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_392 | PASS | 16/16 checks passed |
| case_393 | PASS | 15/15 checks passed |
| case_394 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_395 | PASS | 14/14 checks passed |
| case_396 | PASS | 16/16 checks passed |
| case_397 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_398 | PASS | 13/13 checks passed |
| case_399 | PASS | 15/15 checks passed |
| case_400 | PASS | 13/13 checks passed |
| case_401 | PASS | 16/16 checks passed |
| case_402 | PASS | 17/17 checks passed |
| case_404 | PASS | 16/16 checks passed |
| case_406 | PASS | 16/16 checks passed |
| case_407 | PASS | 14/14 checks passed |
| case_408 | PASS | 14/14 checks passed |
| case_409 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_411 | PASS | 15/15 checks passed |
| case_412 | PASS | 15/15 checks passed |
| case_413 | PASS | 12/12 checks passed |
| case_414 | PASS | 19/19 checks passed |
| case_415 | PASS | 15/15 checks passed |
| case_416 | PASS | 16/16 checks passed |
| case_417 | PASS | 14/14 checks passed |
| case_418 | PASS | 12/12 checks passed |
| case_419 | PASS | 16/16 checks passed |
| case_421 | PASS | 13/13 checks passed |
| case_422 | PASS | 12/12 checks passed |
| case_423 | PASS | 13/13 checks passed |
| case_424 | PASS | 15/15 checks passed |
| case_425 | PASS | 12/12 checks passed |
| case_426 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_427 | PASS | 15/15 checks passed |
| case_429 | PASS | 12/12 checks passed |
| case_430 | PASS | 16/16 checks passed |
| case_431 | PASS | 12/12 checks passed |
| case_432 | PASS | 16/16 checks passed |
| case_433 | PASS | 14/14 checks passed |
| case_434 | PASS | 12/12 checks passed |
| case_435 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_436 | PASS | 13/13 checks passed |
| case_437 | PASS | 15/15 checks passed |
| case_438 | PASS | 15/15 checks passed |
| case_440 | PASS | 12/12 checks passed |
| case_441 | PASS | 16/16 checks passed |
| case_442 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_443 | PASS | 12/12 checks passed |
| case_444 | PASS | 16/16 checks passed |
| case_446 | PASS | 19/19 checks passed |
| case_447 | PASS | 12/12 checks passed |
| case_448 | PASS | 12/12 checks passed |
| case_449 | PASS | 15/15 checks passed |
| case_450 | PASS | 12/12 checks passed |
| case_451 | PASS | 14/14 checks passed |
| case_452 | PASS | 14/14 checks passed |
| case_453 | PASS | 14/14 checks passed |
| case_454 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_455 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_456 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_457 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_458 | PASS | 15/15 checks passed |
| case_459 | WARN | 15/16 checks passed. WARN priced test includes cost estimate |
| case_460 | PASS | 12/12 checks passed |
| case_461 | PASS | 14/14 checks passed |
| case_462 | PASS | 13/13 checks passed |
| case_463 | PASS | 16/16 checks passed |
| case_464 | PASS | 12/12 checks passed |
| case_465 | PASS | 17/17 checks passed |
| case_466 | PASS | 14/14 checks passed |
| case_467 | PASS | 12/12 checks passed |
| case_468 | PASS | 12/12 checks passed |
| case_469 | PASS | 12/12 checks passed |
| case_470 | PASS | 11/11 checks passed |
| case_471 | PASS | 15/15 checks passed |
| case_472 | PASS | 16/16 checks passed |
| case_473 | PASS | 13/13 checks passed |
| case_474 | PASS | 15/15 checks passed |
| case_477 | PASS | 12/12 checks passed |
| case_479 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_480 | PASS | 12/12 checks passed |
| case_481 | PASS | 14/14 checks passed |
| case_482 | PASS | 16/16 checks passed |
| case_483 | PASS | 12/12 checks passed |
| case_484 | PASS | 12/12 checks passed |
| case_485 | PASS | 13/13 checks passed |
| case_486 | PASS | 15/15 checks passed |
| case_487 | PASS | 13/13 checks passed |
| case_488 | PASS | 13/13 checks passed |
| case_490 | PASS | 19/19 checks passed |
| case_491 | PASS | 12/12 checks passed |
| case_492 | PASS | 13/13 checks passed |
| case_494 | PASS | 14/14 checks passed |
| case_495 | PASS | 16/16 checks passed |
| case_497 | PASS | 14/14 checks passed |
| case_498 | PASS | 13/13 checks passed |
| case_499 | PASS | 12/12 checks passed |
| case_500 | PASS | 16/16 checks passed |
| case_501 | PASS | 15/15 checks passed |
| case_502 | PASS | 12/12 checks passed |
| case_503 | PASS | 15/15 checks passed |
| case_505 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_507 | PASS | 14/14 checks passed |
| case_510 | PASS | 14/14 checks passed |
| case_512 | PASS | 16/16 checks passed |
| case_513 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_514 | PASS | 13/13 checks passed |
| case_515 | PASS | 16/16 checks passed |
| case_516 | PASS | 14/14 checks passed |
| case_517 | PASS | 12/12 checks passed |
| case_518 | PASS | 13/13 checks passed |
| case_519 | PASS | 13/13 checks passed |
| case_520 | PASS | 12/12 checks passed |
| case_521 | PASS | 14/14 checks passed |
| case_522 | PASS | 13/13 checks passed |
| case_523 | PASS | 16/16 checks passed |
| case_525 | PASS | 16/16 checks passed |
| case_526 | PASS | 16/16 checks passed |
| case_528 | PASS | 15/15 checks passed |
| case_529 | PASS | 16/16 checks passed |
| case_531 | PASS | 15/15 checks passed |
| case_532 | PASS | 13/13 checks passed |
| case_533 | PASS | 17/17 checks passed |
| case_534 | PASS | 12/12 checks passed |
| case_535 | PASS | 12/12 checks passed |
| case_536 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_537 | PASS | 16/16 checks passed |
| case_538 | PASS | 12/12 checks passed |
| case_539 | PASS | 15/15 checks passed |
| case_541 | PASS | 15/15 checks passed |
| case_542 | PASS | 14/14 checks passed |
| case_543 | PASS | 12/12 checks passed |
| case_544 | WARN | 12/13 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_545 | PASS | 13/13 checks passed |
| case_546 | PASS | 16/16 checks passed |
| case_547 | PASS | 12/12 checks passed |
| case_548 | PASS | 12/12 checks passed |
| case_550 | PASS | 15/15 checks passed |
| case_551 | PASS | 14/14 checks passed |
| case_552 | PASS | 16/16 checks passed |
| case_553 | PASS | 14/14 checks passed |
| case_554 | PASS | 12/12 checks passed |
| case_555 | PASS | 13/13 checks passed |
| case_556 | PASS | 16/16 checks passed |
| case_557 | PASS | 13/13 checks passed |
| case_559 | PASS | 13/13 checks passed |
| case_561 | PASS | 15/15 checks passed |
| case_562 | PASS | 14/14 checks passed |
| case_565 | PASS | 14/14 checks passed |
| case_567 | PASS | 12/12 checks passed |
| case_568 | PASS | 12/12 checks passed |
| case_569 | PASS | 13/13 checks passed |
| case_570 | PASS | 15/15 checks passed |
| case_571 | PASS | 16/16 checks passed |
| case_572 | PASS | 14/14 checks passed |
| case_573 | PASS | 12/12 checks passed |
| case_574 | PASS | 12/12 checks passed |
| case_575 | PASS | 16/16 checks passed |
| case_576 | PASS | 13/13 checks passed |
| case_577 | PASS | 14/14 checks passed |
| case_578 | PASS | 16/16 checks passed |
| case_579 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_580 | PASS | 14/14 checks passed |
| case_581 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_582 | PASS | 12/12 checks passed |
| case_584 | PASS | 16/16 checks passed |
| case_585 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_586 | WARN | 13/14 checks passed. WARN priced test includes cost estimate |
| case_587 | PASS | 12/12 checks passed |
| case_588 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_589 | PASS | 12/12 checks passed |
| case_590 | PASS | 14/14 checks passed |
| case_591 | PASS | 16/16 checks passed |
| case_592 | PASS | 19/19 checks passed |
| case_593 | PASS | 12/12 checks passed |
| case_595 | PASS | 14/14 checks passed |
| case_596 | PASS | 13/13 checks passed |
| case_597 | PASS | 13/13 checks passed |
| case_598 | PASS | 19/19 checks passed |
| case_599 | PASS | 14/14 checks passed |
| case_600 | PASS | 17/17 checks passed |
| case_601 | PASS | 14/14 checks passed |
| case_602 | PASS | 12/12 checks passed |
| case_603 | PASS | 12/12 checks passed |
| case_604 | PASS | 12/12 checks passed |
| case_605 | PASS | 16/16 checks passed |
| case_606 | PASS | 12/12 checks passed |
| case_607 | PASS | 12/12 checks passed |
| case_608 | PASS | 13/13 checks passed |
| case_609 | PASS | 13/13 checks passed |
| case_610 | PASS | 14/14 checks passed |
| case_611 | PASS | 13/13 checks passed |
| case_612 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_613 | PASS | 15/15 checks passed |
| case_614 | WARN | 13/14 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_617 | PASS | 12/12 checks passed |
| case_618 | PASS | 16/16 checks passed |
| case_619 | PASS | 13/13 checks passed |
| case_620 | PASS | 16/16 checks passed |
| case_621 | PASS | 12/12 checks passed |
| case_622 | PASS | 12/12 checks passed |
| case_624 | WARN | 12/13 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_625 | WARN | 14/15 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_626 | PASS | 13/13 checks passed |
| case_627 | WARN | 16/17 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_628 | PASS | 17/17 checks passed |
| case_629 | PASS | 14/14 checks passed |
| case_631 | PASS | 16/16 checks passed |
| case_632 | PASS | 15/15 checks passed |
| case_634 | PASS | 12/12 checks passed |
| case_635 | PASS | 12/12 checks passed |
| case_638 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_639 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_640 | PASS | 14/14 checks passed |
| case_641 | PASS | 14/14 checks passed |
| case_642 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
| case_643 | WARN | 15/16 checks passed. WARN creative inspected when the request depends on it: 0 inspections |
