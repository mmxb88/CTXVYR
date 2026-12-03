# L16-F — alpha a3 packaging and targeted regression

The source baseline is 3027960fbbd5623783084913a81633054203fd79 (L16-E). The reconstructed local source has a3 package metadata, three updated a2 version assertions in two test files, and three new a3 tests. No new engine change beyond L16-E. The a2 release artifacts and verifier remain unchanged. Build with locally available setuptools and `python -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir /absolute/output .`; install with `--no-index --no-deps` into a fresh venv. No network namespace guarantee. The wheel is not claimed reproducible across builds.

Run from repository root with `ACO_INSTALLED_CLI`, `ACO_WHEEL`, `ACO_RELEASE_A2_CLI` and `ACO_RELEASE_A2_WHEEL` pointing to the two separately installed pinned versions and their wheels:

```
python -B -m unittest -v tests.test_a3_release tests.test_packaging tests.test_config_cli tests.test_mcp_integration_example tests.test_wire_robustness tests.test_mcp_stdio
```

First run 34/34 (3 new, 31 repeats), 1.934 s unittest, 2.87 s wall, 3.20 s combined CPU, 101644 KiB max RSS reported by time, Python 3.13.5 and SQLite 3.46.1. Python audit hook in the parent refused sockets and unrelated process operations; exact local CLI paths and mcp/config/--version arguments admitted, not a native sandbox. The a3 wheel differs from a2 in only one of 38 Python modules, mcp_stdio.py, whose Git blob SHA is 60e7e8901c26a6d1c2fdcb17d221ed97bf3b7d89. All 38 modules in each installed environment matched the corresponding wheel, checked outside the source root. Valid MCP replies unchanged through a2/a3/a2 with unchanged synthetic journal; a3 rejects two malformed requests accepted by a2. No complete regression of a3, full remote-tree attestation, native Windows/macOS, official MCP SDK, real LLM, migration rollback or public release claim.

Wheel a3 SHA-256 088df94ba190e49befd49d3a9dfc8af0cd0cfbecbe1daaf5ebee04918362559c (82634 bytes). Test log SHA-256 6f950799c64a5fb14391e6e718dc4a29715306ae8e8425fdf0947f05d96786e2. Build log SHA-256 cb98d08d5d2ab67898047a81c323abcacfa53329af48fa94f46ed05335c09dcd.

Build the private ZIP via `python -B release/bundle_a3.py build /absolute/artifacts /absolute/new.zip`. It contains the pinned wheels and two L16-F logs, this document, the guide, verifier and manifest. ZIP byte reproducibility is separate from wheel reproducibility. The verifier assumes trusted quiescent local storage, is not a signature, and does not install anything.
