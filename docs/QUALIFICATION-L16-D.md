# L16-D — separate JavaScript wire client smoke test

The pinned alpha a2 wheel is unchanged (SHA-256 204cb858d55d8fe374efeb7b681c0ea181885568ee40402a4923bad1a340cf6b). No third-party MCP SDK was available locally. This test uses a new Node.js client built only with standard modules, not ACO's Python reference client. It checks a subset of the historical 2025-06-18 stdio lifecycle; it is not official SDK certification or qualification of newer protocol versions.

Use a trusted fresh local environment with the pinned wheel installed without an index or dependencies. Set ACO_WIRE_CLI to its absolute aco executable path and ACO_WIRE_ROOT to a new empty temporary directory. Using the installed Python interpreter, create two synthetic journals:

```python
import os
from aco.journal import Journal
for p in ('A','B'):
    with Journal(os.environ['ACO_WIRE_ROOT'], p) as j:
        j.commit('base', [dict(id='o1', key='goal', kind='objective', value=p+' objective',
            version=1, at='2026-01-01T00:00:00.000000Z', source='fixture',
            supersedes=None, expires=None, evidence=[])])
```

Run `node --test benchmarks/mcp_wire_node.mjs`. Never use production journals for this fixture. The client spawns only the supplied local CLI with a restricted environment. It checks live sequential handshake and ping, advertised tool schema properties, four correlated tool replies and their pinned identity, lifecycle and invalid argument refusals, project separation, unchanged source file hashes, and closure after an oversized request. No full schema validation, fuzzing, parallel load, third-party host, model calls or new engine changes. A timeout is bounded by the test harness, not a general server latency guarantee. There is no independent network namespace or native-code confinement. Any PC execution requires existing guard admission; do not change it implicitly.

Observed under Linux: Node.js 22.16.0, installed aco 0.1.0a2, 6/6 first-run tests, 0.86 s elapsed, 0.88 s combined CPU, maximum RSS reported by time 30712 KiB. All 38 installed modules verified against the pinned wheel. Official MCP SDK and newer protocol compatibility remain pending.
