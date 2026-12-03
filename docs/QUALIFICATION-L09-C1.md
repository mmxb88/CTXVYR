# L09-C1 — current-only compact diagnostics
Apply after the exact L09-B candidate, whose original patch SHA-256 is a6b635513df9f82181e4743b22841b1034620c73e9e19d042c8bf559e6447aa4. Record its actual admitted commit/tree before applying this additive patch. No previous file modified. On PC use existing guard, exact SHA admission, five locks and sequential queue. One targeted run:

    PYTHONDONTWRITEBYTECODE=1 python -m unittest -v tests.test_compact_diagnostics

Expected 11 tests. Preserve log and record versions, exit, wall, CPU/RAM, SHA/tree. L02-L05 serve as oracles on new synthetic fixtures only. No previous suite, network, remote CI or deployment. Sandbox execution is preliminary and not PC qualification.

The module recomputes current diagnostics from L09-B's compact snapshot, not incrementally maintaining individual diagnostic outputs. It excludes L06/L07 loop history and the L08 full-history digest. All reports explicitly deny authorization and truth verification. An error returns no report but may leave the valid L09-B projection advanced. It assumes trusted append-only source and cache, caller-managed epoch, no concurrent source replacement, and does not attest freshness after the pinned snapshot. Reading the persisted compact state and the diagnostic computations still scan it; output and projection limits are not global CPU/RAM/disk limits. Do not substitute this report for L08. No performance or LLM quality claim.
