# CTXVYR adaptive SDK — experimental R78 candidate

Linux host companion, separate from CTXVYR a7 and R19. Validated on Linux x86-64 CPython 3.13.5 only. No PyPI publication or production certification. Install using the three verified wheels in an offline environment:

```sh
python -m pip install --no-index --find-links /path/to/verified/wheels ctxvyr-adaptive-sdk==0.1.0a1
```

Public candidate imports: `Budget`, `BudgetExceeded`, `Supervisor`, `retrieve` from `ctxvyr_adaptive`. `retrieve(client, as_of, keys, budget, *, measure, generate, check)` uses a trusted R19 ReadOnlyClient, ordered unique keys (1–16), and a Budget with group cap at most 4. Trusted host callbacks measure and generate the same serialized prompt, honor the generation reserve and share a supervisor. `check()` checks resource admission. The SDK does not independently enforce arbitrary callbacks or provide a network sandbox.

An accepted envelope has exactly `status: accepted`, `response: {results: [...], action_authorized: false}`, `action_authorized: false`. An unavailable envelope has `status: unavailable`, `response: null`, `action_authorized: false`, `reason` from `scope`, `plan`, `prepare`, `budget`, `execution`, `group_verification`, `full_verification`. Errors are coarse and no partial response is returned. Handles stay host-side. Only complete verified results are exposed, no streaming or action dispatch. This is a candidate contract, not a stable production API. No hard aggregate CPU or memory guarantee; supervisor is for trusted sequential children. No native Windows/macOS or MCP integration qualified.

Copyright (c) 2026 Maher Daoud Brikci. MIT.
