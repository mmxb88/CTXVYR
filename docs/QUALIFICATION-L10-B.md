# L10-B — shared event decoding (opt-in)

Apply only after L10-A, in an isolated copy; all prior paths remain intact.
Use standard Python/SQLite, synthetic data and no network/provider. On the PC,
require exact SHA admission, existing five locks and sequential queue. Run only
`python -B -m unittest -v tests.test_shared_decode` once per admitted candidate.
Record SHA/tree, patch and log SHA-256, versions, exit, elapsed/CPU/RSS and any
failure; preserve originals. L10-A is an oracle on new fixtures, not a rerun.

Acceptance: all 13 tests pass; exact report bytes and unchanged logical budgets
on admitted fixtures. Bootstrap: six logical visits, three actual decoder calls;
one-event suffix: two visits, one decode. Memo hits require full row equality;
mutable results are independent. Invalid data and budgets fail closed, no partial
report. Project isolation and critical pressure refusal remain intact.

Memo caps count distinct rows and UTF-8 input bytes, not physical memory. The
adapter is per call, never persisted, behind the L10-A aggregate meter. Source
SQL reads and child cache writes remain separate. The extra copies and retained
rows may raise RAM/CPU cost; no speed or RSS improvement is claimed. Trusted
append-only source and serialized calls remain prerequisites. No autonomous action,
network, remote compute, push or publication is required.
