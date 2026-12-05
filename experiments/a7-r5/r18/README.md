# CTXVYR R18 — Developer onboarding candidate

Use the unchanged R12 Linux kit (SHA-256: `215a847c6fea68e45fb4d3360d7171782a3bb50cc42b7004aa924a9d93b29d96`) and its offline installation instructions. The kit is not yet publicly distributed. Python 3.13.5 on Linux x86-64 is the tested environment.

## Prepare a synthetic example

From an isolated, trusted workspace, using the R12 virtual environment:

    /absolute/kit/.venv/bin/python -I -B /absolute/r18/prepare_demo.py /absolute/new-demo /absolute/kit/bridge.py

The destination must not exist; its parent must already exist. The script creates only synthetic journals and two JSON configuration examples. It does not edit agent settings or launch a model. It expects the verified R12 bridge, and does not authenticate that file on its own. The host must verify the kit and trusted paths before use.

## Configure an agent for a trial

- VS Code editor-managed MCP: use the server entry in mcp.vscode.example.json (top-level servers).
- Native Copilot configuration: use the server entry in mcp.copilot.example.json (top-level mcpServers). Choose the local workspace or user configuration described in the client documentation.

Merge the entry into an appropriate existing configuration without replacing other settings. Paths refer to the host on which the server actually runs. Do not forward the example to a remote host with different paths. Do not store customer data, secrets, or sensitive paths in shared configuration.

The generated command is a local stdio command, not an OS sandbox. Before enabling it, arrange independent resource and network isolation, retain existing protections, review the server trust and tool approvals, and use synthetic data only. Do not weaken the existing guard to make a client work. An agent application may separately require a model account and may transmit tool results to that model; no free model access is promised.

References:
- https://code.visualstudio.com/docs/agents/reference/mcp-configuration
- https://code.visualstudio.com/docs/agent-customization/mcp-servers

Suggested test request: use ctxvyr_lookup to retrieve exactly region, lease and missing. The expected result is region=Quebec (available), lease=expired (null), missing=missing (null), action_authorized=false. The reference time is deliberately historical. This is a smoke demonstration, not a blind model accuracy benchmark.

Stop the server after testing. The bridge is read-only and permits at most 64 input frames per connection. It provides no production authentication, persistent availability or arbitrary natural-language routing.

## Verified R18 checks

Under the unchanged independent network/resource guard, with the previously installed R12 runtime verified against all 51 Python source files:
- Two JSON configurations generated; equivalent stdio command and arguments verified, including a path with spaces.
- Direct SDK query returned all three expected statuses.
- A second preparation into the existing destination was refused and file hashes remained unchanged.
- Exit 0. No external agent application, model, or network call launched.
- R12 archive and guard hashes unchanged. No historical suite rerun.

Reproduce the new check from an empty working directory under the independent guard:

    /absolute/kit/.venv/bin/python -I -B /absolute/r18/test_prepare.py /absolute/r18/prepare_demo.py /absolute/kit/bridge.py

R17 separately validated five protocol checks with the official Go SDK. R18 verifies generated configuration and synthetic data, not a real VS Code or Copilot execution. That external integration and release approval remain pending. No public a7 change or paid infrastructure.
