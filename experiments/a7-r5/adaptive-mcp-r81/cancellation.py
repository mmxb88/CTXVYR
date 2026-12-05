"""R81 Linux stdio peer polling for trusted sequential children.
EOF on input is not cancellation: clients may half-close and read replies.
"""
import math
import os
import resource
import select
import signal
import subprocess
import time
from ctxvyr_adaptive.supervisor import Supervisor, BudgetExceeded, cpu_used


class PeerClosed(BudgetExceeded):
    pass


class PeerWatch:
    def __init__(self, fd):
        self.poller = select.poll()
        self.poller.register(fd, select.POLLERR | select.POLLHUP | select.POLLNVAL)

    def check(self):
        if self.poller.poll(0):
            raise PeerClosed('output peer closed')


class CancellableSupervisor(Supervisor):
    def __init__(self, cpu_seconds, wall_seconds, max_calls, peer):
        super().__init__(cpu_seconds, wall_seconds, max_calls)
        self.peer = peer
        self.interruptions = []

    def check(self):
        super().check()
        try:
            self.peer.check()
        except PeerClosed:
            self.failed = True
            raise

    def run(self, argv):
        self.check()
        c, w = self.remaining()
        inherited = resource.getrlimit(resource.RLIMIT_CPU)[1]
        limit = math.floor(c)
        if inherited != resource.RLIM_INFINITY:
            limit = min(limit, inherited)
        if self.calls >= self.max_calls or limit < 1 or w <= 0:
            self.failed = True
            raise BudgetExceeded('no admitted child')
        def cap():
            resource.setrlimit(resource.RLIMIT_CPU, (limit, limit))
        self.calls += 1
        start, before = time.monotonic(), cpu_used()
        try:
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True, preexec_fn=cap) as child:
                try:
                    while True:
                        self.check()
                        try:
                            stdout, stderr = child.communicate(timeout=min(0.05, max(0, self.remaining()[1])))
                            break
                        except subprocess.TimeoutExpired:
                            continue
                except BaseException as exc:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.communicate()
                    self.interruptions.append(dict(pid=child.pid, exit=child.returncode,
                        reason='peer' if isinstance(exc, PeerClosed) else 'budget_or_error',
                        elapsed=time.monotonic()-start))
                    raise
                if child.returncode:
                    raise BudgetExceeded('child failed or CPU exhausted: '+str(child.returncode))
                self.check()
                return dict(stdout=stdout, stderr=stderr, child_cpu_limit=limit,
                            elapsed=time.monotonic()-start, cpu_delta=cpu_used()-before)
        except BaseException:
            self.failed = True
            raise
