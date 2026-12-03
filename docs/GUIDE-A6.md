# ACO 0.1.0a6 — private candidate

Unsigned local research distribution. Runtime source commit `9e3d946f85b49e645381795672ea37ee13178c6b`; version metadata changed locally to a6. Verify the archive SHA-256 using a separately trusted receipt. Extract to a new private directory and run `python bundle.py verify .`.

Use an isolated Python environment and `python -m pip install --no-index --no-deps ai_context_optimizer-0.1.0a6-py3-none-any.whl`. Check `aco --version`. The wheel has no runtime dependencies. Standard MCP: `aco mcp --config /absolute/session.json` with an existing journal. Strict MCP: explicitly provision a trusted POSIX host with `aco trust-init --config /absolute/session.json --trust-policy /absolute/private-policy.json --trust-state /absolute/private-state-dir`, then serve with `aco mcp --strict` and the same three path arguments. Only use an approved private policy and state directory; never put real keys in MCP arguments, source control or evidence. Do not reinitialize a lost guard to bypass revocation. Rollback to a5 restores the old standard interface, not strict-mode protection; do not downgrade a strict connection.

No native Windows or macOS qualification, official SDK certification, real LLM evaluation or release signature. Do not deploy in production.
