# L15-C2 — Local assistant integration (private alpha)

ACO 0.1.0a1 is a local stdio server exposing four advisory read tools. It is not a hosted ChatGPT connector, a model, or an automatic memory writer. A trusted host provisions an existing SQLite journal via the Python API. Use a separate journal root or project for each intended scope; do not grant arbitrary clients access to sensitive records.

## Install and provision

In an activated local Python virtual environment, install the verified L15-C1 wheel using `python -m pip install --no-index --no-deps /absolute/path/ai_context_optimizer-0.1.0a1-py3-none-any.whl`. Check `aco --version`. The following example creates a synthetic journal only; use an unused directory and do not run against real project storage.

```python
from aco.journal import Journal
with Journal('/absolute/path/demo-journal', 'demo') as journal:
    journal.commit('demo-start', [dict(id='goal-1', key='goal', kind='objective',
        value='Keep verified evidence', version=1, at='2026-01-01T00:00:00.000000Z',
        source='synthetic-demo', supersedes=None, expires=None, evidence=[])])
```

## Configure a compatible local host

For hosts accepting a local command/args configuration, the example shape is:

```json
{"mcpServers":{"aco":{"command":"/absolute/path/venv/bin/aco","args":["mcp","--root","/absolute/path/demo-journal","--project","demo","--source-epoch","demo-v1","--as-of","2026-01-01T00:00:00.000000Z"]}}}
```

Replace all paths and pin values. On Windows use the absolute installed executable path (typically `Scripts/aco.exe`) and JSON-escaped backslashes; Windows has not been tested. Host configuration locations and support vary. The example does not certify any named third-party client. The host must support MCP 2025-06-18 negotiation, local newline-delimited JSON-RPC over stdio and the initialization notification. No shell string is needed.

## Verify without an LLM

From the private repository, run the standalone example:

```sh
python examples/mcp_local.py --executable /absolute/path/venv/bin/aco --root /absolute/path/demo-journal --project demo --epoch demo-v1 --as-of 2026-01-01T00:00:00.000000Z --key goal --key absent
```

Use `--config-only` instead of keys to print the illustrative configuration without launching the server. The batch client is intended for a trusted installed CLI, not an untrusted arbitrary process; it captures its bounded protocol replies, uses a 15-second timeout, checks the response IDs, project, time, checkpoint, cursor and advisory flags, and rejects incomplete batches. It is not a general MCP client or a security boundary.

| Tool | Use | Limit |
| --- | --- | --- |
| describe | Establish the session pin | Resume token is not authentication |
| lookup | Exact business keys and evidence | At most 32 keys; not semantic search |
| audit | Explicit rule and contradiction checks | Not proof of factual truth |
| inspect | Combined advisory diagnostics | Not permission to act |

Treat `missing`, `expired` and `unsupported` as unavailable; do not invent a replacement. `available` does not turn hypotheses into facts. The source pin is fixed until the server exits; a trusted host must restart and re-establish it after journal changes. The CLI caps each connection at 256 input messages and uses fixed application byte/work budgets. On budget errors reduce the scope or use a trusted SDK host; do not silently drop mandatory constraints. The hierarchical context composer and model exchange adapter are SDK APIs, not exposed by these four MCP tools. No automatic writes, cross-project requests, tool execution, cloud transport or real model calls are implemented here.

## Qualification

Use `ACO_INSTALLED_CLI=/absolute/path/venv/bin/aco python -B -m unittest -v tests.test_mcp_integration_example`. Five new tests exercise the L15-C1 installed wheel with synthetic sources, exact lookup and proof closure, project isolation, config quoting, request limits, and rejection of mixed or incomplete replies. This is a local reference client, not proof of compatibility with an external assistant. No new wheel or engine modification in L15-C2. The private alpha still needs full regression and real-model evaluation.
