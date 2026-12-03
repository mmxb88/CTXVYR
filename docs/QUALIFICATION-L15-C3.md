# L15-C3 — explicit local JSON configuration

Private alpha 0.1.0a2. Generate a configuration without writing or opening a journal:

```sh
aco config --root /absolute/journal --project demo --source-epoch demo-v1 --as-of 2026-01-01T00:00:00.000000Z > session.json
aco mcp --config session.json
```

Use an existing trusted journal. The config is a local JSON object with schema `aco-local-v1` and exactly four session fields. Absolute root, canonical UTC time and nonempty UTF-8 strings are required. A 16 KiB file cap includes the generated newline. Duplicate members, unknown fields and mixed config/explicit flags are rejected. No environment fallback or automatic project creation. Existing explicit CLI flags remain supported. In a compatible MCP host use the absolute installed executable and arguments `mcp`, `--config`, and the absolute config path. Protect local configuration and journal paths; this is not an authentication or filesystem confinement boundary.

Build with the existing local setuptools and wheel tooling, install with `pip --no-index --no-deps`, and run only `ACO_INSTALLED_CLI=/absolute/venv/bin/aco python -B -m unittest -v tests.test_config_cli`. Four targeted tests cover installed version, generation, identical MCP lookup replies, unchanged source bytes and refusal of invalid or ambiguous configurations. Historical C1 tests refer to the original a1 wheel. No engine logic changes, external client certification, or full regression claim.
