# L11-A — selective exact-key retrieval

Run `python -m unittest -v tests.test_retrieval` on synthetic data only. No previous suite is rerun. Record exit code, wall time, RSS and source identity. PC qualification requires existing guard admission.

Exact business keys use the existing SQLite unique index; future revisions are skipped, expired revisions do not fall back. Current transitive proofs are included atomically or the requested entry is marked unsupported. Read transaction pins the latest committed checkpoint. The result is advisory and not a complete context; callers must retain L02 critical-context checks. Explicit caps limit requested keys, decoded rows and serialized bytes, not physical CPU/RAM, SQLite scans or total historical integrity. Trusted append-only storage required. No semantic search, model or external action.
