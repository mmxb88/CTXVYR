# L10-D3 — cooperative graph checkpoints

Opt in with `MonitoredUnified.step(..., graph_interval=N)` for a positive integer N. `None` (default) retains L10-D2 behavior. Selected explicit Python loops in context selection, proof and dependency traversal, contradiction grouping, reflection, historical replay and compact materialization poll the existing pressure gate every N checkpoints across one synchronous call. The counter resets each call; no fixed wall-clock bound. The callback is scoped and restored on exceptions. Use only a trusted, serialized synchronous reader; no asynchronous delegation.

If pressure deteriorates, the existing suspension path returns no report; a transaction interrupted at a graph checkpoint rolls back, prior committed slices survive. Sorts, comprehensions, native SQLite/JSON operations and individual large operations remain non-preemptible. No physical quota or live PSI calibration; polling overhead is unmeasured. Earlier commit objects remain intact; existing modules receive opt-in instrumentation with no default polling.

Run only `python -m unittest -v tests.test_graph_checks` in a fresh isolated source copy, synthetic fixtures only, record exact source identity, versions, exit, time and RSS. L08 oracle may be called on new fixtures. No CI, external actions or PC tests without exact guard admission.
