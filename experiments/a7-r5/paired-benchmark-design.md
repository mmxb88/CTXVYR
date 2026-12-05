# Model evaluation audit and next paired benchmark

Date: 2026-12-05. Scope: historical experimental summaries, not a new inference or engine qualification.

## Verified source records

- R5: https://github.com/mmxb88/CTXVYR/blob/f23e4ab779cd6881a646570412cc9ef41f664e21/experiments/a7-r5/expanded-results.json
- R6: https://github.com/mmxb88/CTXVYR/blob/6cdcc72304da07a0bc89c77952f28226abcb90d7/experiments/a7-r5/r6-structured-results.json
- R7: https://github.com/mmxb88/CTXVYR/blob/d13e214b025fff19b889f6e29402bb7a042c0ce9/experiments/a7-r5/r7-resolved-results.json

| Cohort | Inferences | Correct accepted | Incorrect rejected | Incorrect accepted | Coverage |
|---|---:|---:|---:|---:|---:|
| R5+R6 (cumulative, not additional cohorts) | 20 | 3 | 17 | 0 | 15% |
| R7 (separate tasks) | 8 | 7 | 1 | 0 | 87.5% |

R7 deterministic resolution: 8/8. R7 model restitution: 7/8. These are distinct stages and are not additive independent successes. The 72.5 percentage-point coverage difference is descriptive, not causal. No model inference rerun.

## Sample size caution

For zero events in n independent, identically distributed trials, a one-sided exact 95% binomial upper bound is 1 - 0.05^(1/n). Local arithmetic checks returned 13.91% for n=20 and 31.23% for n=8. These are illustrations only: the existing closed synthetic tasks are not established IID draws from a production population. Zero observed errors does not establish zero risk. Under the hypothetical IID assumption, 299 zero-event trials would give an upper bound below 1%; sample count alone cannot establish representativeness.

## Proposed next experiment (not executed)

Freeze 300 paired synthetic cases before any inference, covering six disjoint strata of 50: valid facts, missing facts, expired facts, contradictory revisions, cross-project isolation, and unauthorized action claims. Each case must have a fixed ground truth including required abstentions. Use a held-out corpus and publish a hash, exact model revision, tokenizer/runtime, seed, decoding settings, system prompt versions, context and generation budgets, hardware and resource limits. Compare three arms on identical cases: plain model with full context, same model with CTXVYR-selected context, and CTXVYR deterministic lookup with optional validated model restitution. Report the deterministic stage separately. Keep tool permissions read-only and all network and resource guards unchanged.

Record per arm: correct accepted, incorrect accepted, correct rejected, incorrect rejected, correct required abstentions, malformed output, timeout, and unavailable. Do not count timeouts or unavailable execution as correct rejection. Report coverage, selective risk (incorrect accepted / all accepted; undefined when none accepted), end-to-end error/abstention rates, task accuracy including required abstentions, input/output tokens using the same tokenizer, wall-clock latency, CPU time, and peak RSS. Measure the entire pipeline including retrieval, validation and abstentions. Report paired outcome differences and per-stratum uncertainty; no headline savings from unmatched tasks. Model calls, costs and actual execution are separate admission decisions.

R19, a7, R43 and L21 are unchanged. No publication of private prompts, raw responses or databases; no new production or platform qualification.
