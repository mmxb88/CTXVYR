# CTXVYR R177 — bounded concurrent qualification
R176 runtime unchanged. The five original unbounded parallel runs failed; retained logs show reader initialize timeout (500 ms admission in watchdog), planned rotation failure, context refusal, or changed restart budgets. Root cause not established; CPU contention is plausible, not proven. A separate initial pair of concurrent pre/post runs passed 44 checks and 4960 exact rows. Then bounded_qualification.py submitted all five R176 cases to a two-worker executor: five passes, 110 checks, 7936 exact rows, peak two, 33.253 s wall time. No retries, no modification of runtime timeouts, budgets, or safety rules. Host cgroup quota four CPU equivalents, 4 GiB memory; CPU throttled periods increased by three, OOM counters unchanged during bounded run. The admission cap is per test-runner instance, not a cross-process or production service limit. The five independent cases are queued; not five simultaneous runtime instances. This is evidence of bounded concurrency in this environment only. R176 failure logs preserved. No real LLM, IP network during test, package build, or deployment. Further investigation of runtime timeout and rotation behavior under load is required before claiming a fix.

Run using the already verified R176/R161 offline installation:

```sh
python bounded_qualification.py --python /path/to/venv/bin/python --source /path/to/r176 --output /new/output --width 2
```
