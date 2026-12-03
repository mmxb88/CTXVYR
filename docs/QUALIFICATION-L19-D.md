# L19-D — paired strict exchange performance

Compare reconstructed a4 sources (6a0d740cebae8323396531ba710de30b57e0cadb) with L19-C (301ff0b3a4f6264892a0e790016a3952fcd8f582). All 42 baseline Python modules byte-match the pinned a4 wheel; the four changed module Git blob IDs are pinned in the benchmark and all other engine modules match. This is not exhaustive remote tree or fixture attestation.

Run `python -B benchmarks/paired_trust.py BASE_SOURCE CANDIDATE_SOURCE A4_WHEEL` with dedicated local sources and the pinned wheel. For each of 20, 132 and 516 journal events, stage three separate synthetic journals using a4; for each pair use the same physical journal, cache and index, two fresh sequential worker processes, alternating order, one warmup and three timed strict exchanges per worker. Separate tracemalloc measurement, no tracing during timed exchanges. Workers reject network and child-process operations via Python audit hook (not OS isolation); the orchestrator launches only the local worker. Compare five hashes per pair: request, validated proposal, authenticated report, revoked report, recovered journal. All 45 match; revoked preparation fails in both arms. No real model inference.

Final run: 9 process pairs / 27 timed exchange pairs, exit 0, elapsed 29.84 s, peak reported RSS 108700 KiB. Medians (ms CPU / ms elapsed, allocations bytes, process peak RSS KiB):

| Events | a4 CPU | Candidate CPU | a4 elapsed | Candidate elapsed | a4 traced peak | Candidate traced peak | a4 RSS | Candidate RSS |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|20|6.786852|4.849573|6.789231|4.851842|91978|79267|102400|102284|
|132|29.201112|15.466398|29.202612|15.483295|470365|451799|103304|103304|
|516|97.447024|51.821276|97.454748|51.826991|1700533|1640873|108568|108424|

CPU decreases 28.54%, 47.03%, 46.82%; elapsed decreases 28.54%, 46.98%, 46.82%. Traced peak decreases 13.82%, 3.95%, 3.51%; RSS essentially unchanged. Medians descriptive, no population inference or production latency claim. No full suite or wheel rebuild. First launcher timeout and subsequent complete preliminary run may have overlapped; preliminary log retained separately and not used for the final figures. Final run started after checking no prior benchmark worker remained. Reported aggregate CPU time exceeds elapsed in this environment; do not interpret it as a reliable single-core utilization measurement. No CPU isolation or affinity claimed. Repeated timings are not additional unique tests.
