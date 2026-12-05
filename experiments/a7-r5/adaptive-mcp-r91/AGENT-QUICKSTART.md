# CTXVYR R91 — Local agent evaluation candidate

Linux x86-64, CPython 3.13.5. Trusted host, local stdio only. This kit retains the five R90 wheels without changes. No model, API key or external service is needed for exact lookup. A journal with existing data is required; the kit does not create or modify production journals.

From the extracted kit directory, verify and install:

```sh
sha256sum -c SHA256SUMS.txt
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links wheels ctxvyr-local-mcp==0.1.0a1
.venv/bin/python -m pip check
```

Copy `config.example.json` to a separate configuration file; set `root` to your existing journal directory, `project` to your allowed project, and `as_of` to the intended UTC reference instant (six fractional digits). This reference is fixed, not current-time freshness. Keep `mode` as `auto` or `direct`.

Generate a local MCP host configuration without modifying any host settings:

```sh
.venv/bin/python tools/agent_config.py --python "$PWD/.venv/bin/python" --config /absolute/path/to/config.json > agent-profile.json
```

Inspect and merge the `mcpServers.ctxvyr` entry into a compatible local host's configuration. The generator does not install or connect any host. It preserves the virtual-environment executable path and never invokes a shell. The only tool is `adaptive_lookup` with `{"keys":["existing-key"]}`. Use only complete accepted results; treat unavailable/error results as no data. Never infer missing values or authorize actions. Session cap 32 input frames, request/response cap 8192 bytes, one active request. Restart the session when its limit is reached. Do not expose this stdio process remotely. The plain launcher does not install the laboratory seccomp guard.

Official client test is prepared in `tools/official_smoke.py`, not executed in R91. The targeted MCP SDK 1.30.0 wheel is listed at https://pypi.org/project/mcp/1.30.0/ with SHA-256 `666edb5009503e1047c9d60346a756f94b261f05cc2625f23d41c728ffc484d0`. Obtain it and its verified transitive dependencies in a separate test environment, then run the smoke test with the generated profile, a known exact expected response JSON and corresponding keys. No official host/Inspector qualification is claimed. Host configuration format reference: https://py.sdk.modelcontextprotocol.io/get-started/real-host/.

## Disposable synthetic demo

Create a new demo directory (the script refuses an existing directory):

```sh
.venv/bin/python tools/demo_fixture.py "$PWD/ctxvyr-demo"
```

This writes synthetic journal entries only within the new directory, along with `agent-profile.json`, `config.json` and `expected.json`. The five demo keys are `language region text expired missing`. Use the generated profile with your local host, or, once the official SDK and its dependencies have been installed into a separate test environment, run:

```sh
/path/to/official-client-venv/bin/python tools/official_smoke.py --profile "$PWD/ctxvyr-demo/agent-profile.json" --expected "$PWD/ctxvyr-demo/expected.json" language region text expired missing
```

The official-client command is prepared, not qualified by R91. The demo and its generated profile were tested using a raw local stdio client.
