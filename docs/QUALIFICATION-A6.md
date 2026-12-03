# A6 qualification scope

46 runtime blobs match GitHub and the installed wheel. 83 original Python test and fixture files match the recorded Git blobs. Candidate wheel was built twice with identical bytes; rollback a6/a5/a6 verified on synthetic standard MCP.

Selected cases: 4 installed process tests, 166 phase 1, 395 phase 2, 12 phase 3 = 577 successful cases. Phase 2 initially had six harness errors at posix_spawn; only those six were retried successfully. Phase 3 derives four packaging checks by replacing historical expected version/hash/count; originals unchanged. Five reference-client and three tokenizer tests run unmodified. SentencePiece 0.2.1 is an existing test-only dependency. The measured token counts are synthetic BPE prompt-content counts, not LLM quality or billing. Old a1–a5 release-specific suites not rerun as a6 tests. Python audit hooks constrain parent operations, not native OS isolation. No actual LLM, official MCP SDK, native Windows/macOS, or power-loss qualification.

This is a private candidate, not a signed or complete production qualification.
