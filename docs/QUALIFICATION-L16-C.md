# L16-C — portable installed-wheel smoke qualification

Scope: existing private alpha a2 wheel, SHA-256 `204cb858d55d8fe374efeb7b681c0ea181885568ee40402a4923bad1a340cf6b`. No engine change or wheel rebuild. The new standalone smoke suite runs against an installed wheel using Python isolated mode and standard library dependencies only. It is not the full historical suite.

## Native execution instructions

After verifying the wheel digest against a trusted source, install it into a fresh local venv without an index or dependencies. The test script must be available locally. Use absolute paths for the wheel and script. Linux/macOS (POSIX shell):

```sh
python3 -m venv /absolute/aco-test-venv
/absolute/aco-test-venv/bin/python -m pip install --no-index --no-deps --disable-pip-version-check /absolute/ai_context_optimizer-0.1.0a2-py3-none-any.whl
ACO_WHEEL=/absolute/ai_context_optimizer-0.1.0a2-py3-none-any.whl /absolute/aco-test-venv/bin/python -I -B /absolute/tests/test_portability.py
```

Windows (PowerShell, paths illustrative; use a short writable local path):

```powershell
py -3 -m venv C:\aco-test-venv
& C:\aco-test-venv\Scripts\python.exe -m pip install --no-index --no-deps --disable-pip-version-check C:\artifacts\ai_context_optimizer-0.1.0a2-py3-none-any.whl
$env:ACO_WHEEL = 'C:\artifacts\ai_context_optimizer-0.1.0a2-py3-none-any.whl'
& C:\aco-test-venv\Scripts\python.exe -I -B C:\artifacts\tests\test_portability.py
```

Record the actual OS, Python and SQLite versions, exact command, exit status and complete output. A failure or unavailable dependency is not a pass. The test invokes only the installed local Python CLI in dedicated temporary directories; no download, remote service, model, or system setting is required. Any execution on the user's PC must use the existing admission/guard policy; do not change it implicitly. The historical consolidated L16-A harness has not been changed to admit this new subprocess command or run the release tests.

## Results and boundaries

Linux x86_64, Python 3.13.5, SQLite 3.46.1: first run 6/6, 0.409 s unittest, 0.53 s elapsed, 0.50 s combined CPU, maximum RSS reported by time 23356 KiB. All 38 installed Python modules match the wheel and parse with Python 3.10 grammar; the wheel tag is `py3-none-any`. This is not execution on Python 3.10. The suite verifies Unicode names and URI-sensitive characters in local paths, CRLF config and protocol framing, four MCP tools, source bytes unchanged, read-only SQLite, missing project refusal, JSON SQL capability and a persistent projection. Windows absolute drive/UNC path syntax and drive URI escaping are checked with PureWindowsPath on Linux, not with a Windows filesystem. Unsupported PSI is simulated by removing clock support and must suspend the optional adaptive path. Linux PSI is not a Windows/macOS feature and is not necessary for the MCP CLI. The full projection path requires SQLite JSON functions (normally built in from SQLite 3.38, but verify the actual runtime). No claim about network shares, Windows long paths, case folding, macOS normalization, permissions, file locks or durability on those operating systems. Native Windows and macOS execution remain pending. No independent network confinement in this smoke run; only local subprocesses were invoked by the harness.
