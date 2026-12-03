# L10-A — aggregate decoder budgets and explicit pressure admission

Adds three files only, on top of L09-D. Standard library, synthetic fixtures,
no external providers. Run from a fresh reconstructed tree or exact admitted
local candidate: `python -B -m unittest -v tests.test_resources`.
Do not rerun old suites. Report both successes and failures, Python/SQLite,
exit code, elapsed and CPU time, RSS, and SHA-256 of patch and log. The PC
qualification still requires exact SHA admission, five locks and sequential queue.

The two L09-D child caches share an input-decode meter. Duplicate decodes
count twice. Exact row/byte boundaries are accepted; exceeding them rejects
before delegating the next decode. The last published report remains historical
on rejection. A child cache may already have advanced; the next call may resume
from that state. No automatic retries or resets of cognitive counters.

Normal and constrained caps are explicit and monotonically non-increasing;
critical pressure refuses admission. No production thresholds or hardware
measurement are supplied. Logical loop thresholds and context budgets are not
silently reduced. The underlying engine can still reject an insufficient budget.
The caller must serialize use and use trusted local storage.

These are per-call decoded input limits, not bounds on fetched bytes, SQLite
page scans, JSON temporaries, total replay visits, wall/CPU time, actual RSS,
cache directory size, or cumulative work across calls. No LLM-quality gain or
production readiness is implied. No real actions or permissions are granted.
