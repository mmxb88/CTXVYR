# R11 — local read-only agent bridge (pilot candidate)

The bridge exposes a single exact-key lookup tool over the MCP 2025-06-18 stdio subset. It uses the unmodified R10 installed SDK wheels. The trusted host fixes the journal directory, project, observation time and allowed keys; the client cannot choose any of those except selecting from the key allowlist. This is not an authentication boundary or a production multi-tenant service.

## Reproduce the local check

Use the authenticated R10 kit and an isolated Linux environment with Python 3.13.5 and Ruby 3.3.8. Install both wheels offline according to the R10 instructions. Place bridge.py, client.rb, run.py and the two wheels together in a read-only input directory. From a fresh writable working directory, run the following under the independent original network/resource guard:

    /path/to/venv/bin/python -I -B /path/to/input/run.py /path/to/input

The test driver creates two synthetic journals; never run it in a customer journal directory. It verifies the wheel digests and installed package sources before launching the independent Ruby client.

## Host configuration example

The command below requires a pre-existing host-owned journal:

    /path/to/venv/bin/python -I -B /path/to/bridge.py /path/to/journal demo 2026-02-10T00:00:00.000000Z region lease missing

The host must choose an appropriate observation time and approved keys. The server may process at most 64 input frames, each at most 65536 bytes; start a new connection when needed. It does not provide its own OS sandbox, wall-clock watchdog, authentication, journal truth verification, or general prompt-injection protection. A new lookup may observe a new committed revision; there is no connection-wide snapshot promise.

## Evidence

13/13 checks passed on 2026-12-05 with Ruby 3.3.8 as a separate process. Both synthetic journal byte hashes were unchanged. The original network/resource guard was inherited; no model or API was called. R10 kit SHA-256: 2ab8c178860478cc1ddc03e032813ce961e2338c4d006947c8b30fba7f2b2ea1.

This is a locally written independent protocol client, not the official MCP SDK or a third-party AI agent. Full MCP compatibility, client lifecycle variations, boundary-size handling, external agent integration, production authentication and load qualification remain untested. The official MCP SDK is unavailable in the current installed environment; native dependency wheels collected previously target Windows/macOS, not this Linux target. The public a7 release remains unchanged.
