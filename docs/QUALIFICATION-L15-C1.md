# L15-C1 — experimental offline installation

Build using an already installed setuptools >=77 and pip; no package download is required:

```sh
python -m pip wheel --no-index --no-deps --no-build-isolation -w dist .
python -m venv /tmp/aco-env
/tmp/aco-env/bin/python -m pip install --no-index --no-deps dist/ai_context_optimizer-0.1.0a1-py3-none-any.whl
ACO_INSTALLED_CLI=/tmp/aco-env/bin/aco ACO_WHEEL=dist/ai_context_optimizer-0.1.0a1-py3-none-any.whl python -B -m unittest -v tests.test_packaging
```

Use `aco --version` or `aco mcp --help`. Start a session against an existing trusted journal using `aco mcp --root /absolute/local/root --project A --source-epoch local-v1 --as-of 2026-01-01T00:00:00.000000Z`. The host must provision the journal through the existing Journal API, supply a stable source epoch, and own source storage and session lifecycle. A changed source requires a new session. SQLite opens with mode=ro and query_only; no implicit source creation. Only local MCP stdio and the existing four advisory read tools are exposed. The fixed CLI budgets are experimental application bounds, not OS resource quotas. No remote listener, authentication, native LLM runtime, or write CLI. No client commands may select another project. The wheel contains the aco package, not research tests or benchmarks.

Sandbox qualification: Python 3.13.5, setuptools 82.0.1, fresh venv, six new tests pass; all four tools exercised through installed command, source hash unchanged, missing/foreign sources rejected and direct write refused. Build and install used no-index/no-deps; no network isolation claim. No byte-reproducibility, other Python/platform qualification, full regression or publication claim. Reconstructed local engine sources were used, not a complete remote-tree attestation. Version 0.1.0a1 is a private alpha label, not a release approval. Confirm license and distribution metadata before any external publication.
