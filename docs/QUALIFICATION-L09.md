# L09 — exact snapshot persistent cache (first increment)
Parent 062e266b3c5c40c77eda6bde5418c6efcc9f94c4, tree 782cbe40943c7024bb8637421af9080e281a7a0f.
Verify original patch SHA-256 from delivery, three added paths only, clean isolated local tree and exact candidate SHA/tree. No remote. Only after existing guard admits exact SHA, under five existing locks, sequential queue and network isolation, run once:

    PYTHONDONTWRITEBYTECODE=1 python -m unittest -v tests.test_resume

Expected nine tests, exit 0; record versions, stdout/stderr, wall/CPU, peak cgroup/RSS, swap/OOM and log SHA-256. No rerun or guard changes. Synthetic fixtures only. No earlier suite rerun; L08 is an oracle on new fixtures. Failure: preserve original and report.

Trusted local append-only journal and trusted cache; no malicious writer protection. Cache hit requires exact checkpoint, cursor, project, timestamp and policy. Changed state recomputes L08, not incremental suffix processing. One report per project; no global storage or CPU/RAM bound. No guarantee of freshness after return, power-loss qualification, or cognitive quality. No autonomous actions.
