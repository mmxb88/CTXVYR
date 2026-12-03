# L16-A — consolidated private alpha qualification

Candidate 0.1.0a2 at remote base 3fab694ae7fee25937fbb54de9c0251b08e801b2. The reconstructed local source contains 51 test modules. From the repository root, with the existing offline SentencePiece 0.2.1 dependency and the a2 wheel installed in an isolated environment, run:

```sh
ACO_INSTALLED_CLI=/absolute/venv/bin/aco ACO_WHEEL=/absolute/ai_context_optimizer-0.1.0a2-py3-none-any.whl python -B benchmarks/qualification_l16.py
```

The runner enumerates locally defined unittest cases and deduplicates IDs to avoid counting imported fixture classes twice. It rejects Python-audited network and unrelated process operations; only the installed CLI and the existing two crash-test command forms are admitted. This is a trusted-test harness, not a native-code sandbox or a PC guard modification. No remote inference, downloads or external service calls. All tests use local synthetic data, temporary storage and existing model doubles.

First pass: 424/426, two historical packaging assertions expected a1. Only those two expectations were updated to a2; no engine changes, tests removed or skips added. Final pass: 426/426, no skips, 14.262 s unittest, 15.21 s elapsed, 15.38 s combined CPU, maximum RSS reported by time 163600 KiB. Python 3.13.5, SQLite 3.46.1. The 38 Python modules in the wheel, installed environment and local source are byte-identical. Wheel SHA-256 204cb858d55d8fe374efeb7b681c0ea181885568ee40402a4923bad1a340cf6b.

First log SHA-256 3faccc39a39f0f6adb11adac10264b8b3dae951799d6ad56348b1ac848d9692c. Final log SHA-256 9cc53d4cdf13867a94a20589114d719ce525d59b3ecf81bf02948854a5c38ee1.

This is the consolidated suite of the reconstructed local candidate, not an attestation of the complete remote tree, a qualification on the user's PC, or a multiplatform or real-LLM evaluation. The separate paired benchmark is not rerun here. Do not add these repeated tests to the historical cumulative count. Real hallucination reduction, vendor token counts and third-party MCP compatibility remain unqualified.
