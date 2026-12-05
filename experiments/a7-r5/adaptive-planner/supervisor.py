"""R74 experimental sequential child supervisor; no cgroup-wide hard CPU claim."""
import math
import os
import resource
import signal
import subprocess
import time


class BudgetExceeded(RuntimeError):
    pass


def cpu_used():
    return sum(getattr(r, f) for r in (resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)) for f in ('ru_utime', 'ru_stime'))


class Supervisor:
    def __init__(self, cpu_seconds, wall_seconds, max_calls):
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in (cpu_seconds, wall_seconds)) or type(max_calls) is not int or max_calls <= 0:
            raise ValueError('invalid limits')
        self.cpu_cap = cpu_seconds
        self.wall_cap = wall_seconds
        self.max_calls = max_calls
        self.start_cpu = cpu_used()
        self.start_wall = time.monotonic()
        self.calls = 0
        self.failed = False

    def remaining(self):
        return self.cpu_cap - (cpu_used()-self.start_cpu), self.wall_cap - (time.monotonic()-self.start_wall)

    def check(self):
        c,w = self.remaining()
        if self.failed or c <= 0 or w <= 0:
            self.failed = True
            raise BudgetExceeded('request unavailable')

    def run(self, argv):
        self.check()
        c,w = self.remaining()
        inherited = resource.getrlimit(resource.RLIMIT_CPU)[1]
        limit = math.floor(c)
        if inherited != resource.RLIM_INFINITY:
            limit = min(limit, inherited)
        if self.calls >= self.max_calls or limit < 1 or w <= 0:
            self.failed = True
            raise BudgetExceeded('no admitted child')
        def cap():
            resource.setrlimit(resource.RLIMIT_CPU, (limit,limit))
        self.calls += 1
        start = time.monotonic()
        before = cpu_used()
        try:
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, preexec_fn=cap) as child:
                try:
                    stdout,stderr = child.communicate(timeout=max(0,self.remaining()[1]))
                except subprocess.TimeoutExpired:
                    try: os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    child.communicate()
                    raise BudgetExceeded('wall deadline expired')
                if child.returncode:
                    raise BudgetExceeded('child failed or CPU exhausted: '+str(child.returncode))
                self.check()
                return dict(stdout=stdout,stderr=stderr,child_cpu_limit=limit,elapsed=time.monotonic()-start,cpu_delta=cpu_used()-before)
        except BaseException:
            self.failed = True
            raise
