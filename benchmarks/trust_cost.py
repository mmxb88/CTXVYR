"""Paired local a4 exchange cost on synthetic journals; no model calls."""
import hashlib
import json
import resource
import sqlite3
import statistics
import sys
import time
import tracemalloc
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

from aco import claim_support, source_trust, claim_quarantine
from aco.model_adapter import validate
from tests.test_claim_support import claim
from tests.test_exchange_trust import ExchangeTrustTests


def measure(n):
    f = ExchangeTrustTests()
    f.setUp()
    try:
        p = f.proof('p')
        proofs = [p] + [f.proof('extra'+str(i), subject='unrelated'+str(i)) for i in range(n)]
        f.audit_caps = replace(f.audit_caps, rows=4096, input_bytes=4000000,
                               visits=100000, output_bytes=2000000)
        f.stage([*proofs, claim()], mandatory=('p',))
        trust = f.trust(*proofs)
        before = f.j.recover(as_of=f.s.as_of)
        def exchange(strict):
            t = trust if strict else None
            r = f.request(t)
            result = validate(f.s, r, f.response(r), caps=f.caps, trust=t)
            context = f.context(r)
            marker = context.pop('trust_review', None)
            assert (marker is not None) == strict
            assert json.loads(result)['truth_verified'] is False
            return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest(), result, len(r.body)
        base, strict = exchange(False), exchange(True)
        assert base[:2] == strict[:2] or (base[0] == strict[0] and
            {k:v for k,v in json.loads(base[1]).items() if k!='request_id'} ==
            {k:v for k,v in json.loads(strict[1]).items() if k!='request_id'})
        samples = {False: [], True: []}
        for i in range(5):
            for mode in (False, True) if i%2==0 else (True, False):
                cpu, wall = time.process_time_ns(), time.perf_counter_ns()
                result = exchange(mode)
                samples[mode].append([(time.process_time_ns()-cpu)/1e6,(time.perf_counter_ns()-wall)/1e6])
                assert result == (strict if mode else base)
        report = {}
        for mode in (False, True):
            tracemalloc.start()
            try:
                assert exchange(mode) == (strict if mode else base)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            with ExitStack() as stack:
                spies = {m.__name__:stack.enter_context(patch.object(m,'_read',wraps=m._read))
                         for m in (claim_support,source_trust,claim_quarantine)}
                assert exchange(mode) == (strict if mode else base)
                reads = {name:s.call_count for name,s in spies.items()}
            report['strict' if mode else 'legacy'] = dict(
                cpu_ms=statistics.median(x[0] for x in samples[mode]),
                wall_ms=statistics.median(x[1] for x in samples[mode]),
                raw_ms=samples[mode], traced_peak_bytes=peak, audit_reads=reads,
                request_bytes=(strict if mode else base)[2])
        assert before == f.j.recover(as_of=f.s.as_of)
        return dict(events=len(before['history']), evidence=len(proofs), context_sha256=base[0], **report)
    finally:
        f.doCleanups()


def main():
    def guard(name,args):
        if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')):
            raise RuntimeError('external operation blocked: '+name)
    sys.addaudithook(guard)
    print('Python',sys.version,'SQLite',sqlite3.sqlite_version,flush=True)
    for n in (16,128,512):
        print(json.dumps(measure(n),sort_keys=True),flush=True)
    print('process peak RSS KiB',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)


if __name__ == '__main__':
    main()
