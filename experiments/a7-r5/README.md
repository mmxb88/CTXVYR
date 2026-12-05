# CTXVYR a7 — R5 experimental abstention gate

This isolated experiment validates model-proposed structured answers against a host-selected, read-only CTXVYR journal lookup. It rejects unsupported values, incorrect status, duplicate keys, incomplete coverage and requests for authorization. It never repairs model answers or authorizes actions.

## Scope and evidence

- The original 0.1.0a7 engine and distribution are unchanged.
- The local synthetic diagnostic recorded 27/27 passing tests (10 accepted, 17 rejected). The source and synthetic tests here are byte-identical to that diagnostic.
- A separate four-inference local SmolLM2-360M experiment recorded one correct answer accepted and three incorrect answers rejected. This is not a general hallucination-rate estimate. Abstention is not a corrected answer.
- No model weights, private logs, prompts, databases, secrets or private evidence archives are included.
- No native Windows or macOS qualification, production integration, PyPI release or GitHub Actions execution is implied.

## Reproduction

Use an isolated Linux environment with the verified a7 wheel installed. The test runner verifies the wheel SHA-256 and all 47 installed Python source files before creating temporary synthetic journals. Run:

    python test_gate.py /path/to/ctxvyr-0.1.0a7-py3-none-any.whl

Expected wheel SHA-256: `0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419`.

The runner itself does not install a sandbox: apply the original independent resource and network protections externally. Do not use this experimental validator as an authorization boundary.

## Limitations

The host must supply trustworthy project, time and key selections. The gate checks exact equality against the lookup result, not general semantic truth. It cannot independently establish the correctness of journal contents, broad free-text claims, or production concurrency guarantees. Further experimental evaluation is pending.
