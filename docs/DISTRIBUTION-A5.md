# Private alpha a5 — installation and rollback

Linux sandbox candidate, not a production release. Use an isolated Python 3.10+ environment; Python 3.13.5 was actually tested. No external runtime dependencies. Verify the trusted manifest and wheel digest before installation. The manifest is unsigned; obtain its digest from a separately trusted channel. Extract only into a new private directory.

Install offline with `python -m pip install --no-index --no-deps ai_context_optimizer-0.1.0a5-py3-none-any.whl`. Check `aco --version`. For rollback use a separate environment and install `ai_context_optimizer-0.1.0a4-py3-none-any.whl` the same way. Keep the original journal and backups; the read-only MCP parity check covered a synthetic journal only.

The opt-in Python adapter `aco.exchange_trust.ExchangeTrust` requires a current host-controlled policy, attestations, review time and caps at preparation and response validation. It refuses the whole context on doubt; it does not prove semantic truth. Never pass real keys into prompts or logs. The CLI/MCP tools retain legacy advisory behavior and do not activate strict mode. No real model, native Windows/macOS execution, or official MCP SDK qualification.

The L19-B/C optimizations share the audit snapshot only within each phase and avoid internal report decodes; fresh response admission and exact byte caps remain. The paired L19-D synthetic benchmark measured 28.54–47.03% lower median CPU, not production throughput.
