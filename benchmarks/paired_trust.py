"""L19-D: sequential fresh-process pairs on identical physical synthetic journals."""
import hashlib
import json
import resource
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BASE = '6a0d740cebae8323396531ba710de30b57e0cadb'
CANDIDATE = '301ff0b3a4f6264892a0e790016a3952fcd8f582'
CHANGED = {
    'aco/claim_quarantine.py': ('592b62e0f57e3848681163a56adbf3701f4ad33e','72db7b58ba89378289c860ee046add6785a50964'),
    'aco/claim_support.py': ('26a8218862a29ac033398c31d3f67c6047b46819','1fb91c7bfb99c5c7125c7c2b738d72e8bd6dff52'),
    'aco/source_trust.py': ('a24ba23aa6151d07cd2f2ad06d5e1b961e915182','e586b9c77a16ffbc01b969f438bbd2fc7a770c1e'),
    'aco/exchange_trust.py': ('f593d2c3c6bccd9ae1cdb509314400182dd60941','ea7e09b8acd96c9590d586fd1fcfa94a9c0894c7'),
}
WHEEL = 'bfd5410dbf299b7554c9016e96247e4bdececca94db53fe15edf4240fedbf29c'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def modules(root):
    return {str(p.relative_to(root)):p.read_bytes() for p in (root/'aco').rglob('*.py')}


def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def worker(source, root, n, stage):
    sys.path.insert(0,str(source))
    def guard(name,args):
        if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')):
            raise RuntimeError('external operation blocked')
    sys.addaudithook(guard)
    from aco.journal import canonical, Conflict
    from aco.model_adapter import validate
    from aco.sdk import CognitiveSession
    from aco.claim_quarantine import audit_transitive_quarantine
    from tests.test_exchange_trust import ExchangeTrustTests
    from tests.test_claim_support import claim
    from tests.test_journal import T
    if stage and any(root.iterdir()):
        raise ValueError('stage requires empty dedicated directory')
    if not stage and not (root/'index.sqlite').is_file():
        raise ValueError('missing staged fixture')
    f=ExchangeTrustTests()
    with patch('tempfile.TemporaryDirectory',return_value=SimpleNamespace(name=str(root),cleanup=lambda:None)):
        f.setUp()
    try:
        proofs=[f.proof('p')]+[f.proof('extra'+str(i),subject='unrelated'+str(i)) for i in range(n)]
        f.audit_caps=replace(f.audit_caps,rows=4096,input_bytes=4000000,visits=100000,output_bytes=2000000)
        if stage:
            f.stage([*proofs,claim()],mandatory=('p',))
            return
        f.s=CognitiveSession(f.j,'epoch',T)
        trust=f.trust(*proofs)
        before=f.j.recover(as_of=T)
        def exchange():
            r=f.request(trust)
            out=validate(f.s,r,f.response(r),caps=f.caps,trust=trust)
            assert json.loads(out)['truth_verified'] is False
            return sha(r.body),sha(out)
        expected=exchange()
        samples=[]
        for _ in range(3):
            cpu,wall=time.process_time_ns(),time.perf_counter_ns()
            result=exchange()
            samples.append([(time.process_time_ns()-cpu)/1e6,(time.perf_counter_ns()-wall)/1e6])
            assert result==expected
        tracemalloc.start()
        try:
            assert exchange()==expected
            peak=tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        revoked=replace(trust,policy=replace(trust.policy,keys=(replace(f.keys[0],revoked=True),f.keys[1])))
        try:
            f.request(revoked)
        except Conflict:
            pass
        else:
            raise AssertionError('revocation accepted')
        reports=[]
        for t in (trust,revoked):
            reports.append(sha(audit_transitive_quarantine(f.s,policy=t.policy,attestations=t.attestations,review_at=t.review_at,caps=t.caps)))
        assert f.j.recover(as_of=T)==before
        print(json.dumps(dict(events=len(before['history']),samples_ms=samples,peak_bytes=peak,
            rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            hashes=[*expected,*reports,sha(canonical(before).encode('ascii'))]),sort_keys=True))
    finally:
        f.doCleanups()


def main(a,b,wheel):
    left,right=modules(a),modules(b)
    if sha(wheel.read_bytes())!=WHEEL:
        raise ValueError('a4 wheel mismatch')
    with zipfile.ZipFile(wheel) as z:
        installed={p:z.read(p) for p in z.namelist() if p.startswith('aco/') and p.endswith('.py')}
    if installed!=left or left.keys()!=right.keys() or {p for p in left if left[p]!=right[p]}!=set(CHANGED):
        raise ValueError('module set mismatch')
    if any((blob(left[p]),blob(right[p]))!=v for p,v in CHANGED.items()):
        raise ValueError('changed blob mismatch')
    print(json.dumps(dict(baseline=BASE,candidate=CANDIDATE,wheel_sha256=WHEEL,modules=len(left),changed=CHANGED,python=sys.version,sqlite=sqlite3.sqlite_version)),flush=True)
    script=Path(__file__).resolve()
    def run(source,root,n,mode):
        return subprocess.check_output([sys.executable,'-B',str(script),'worker',str(source),str(root),str(n),mode],text=True,cwd=root,timeout=45)
    for n in (16,128,512):
        pairs=[]
        for rep in range(3):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                run(a,root,n,'stage')
                pair={}
                for i in (rep%2,1-rep%2):
                    pair[str(i)]=json.loads(run((a,b)[i],root,n,'reuse'))
                assert pair['0']['hashes']==pair['1']['hashes']
                assert pair['0']['events']==pair['1']['events']==n+4
                pairs.append(pair)
                print(json.dumps(dict(n=n,rep=rep,pair=pair),sort_keys=True),flush=True)
        def stats(k):
            rows=[p[k] for p in pairs]
            return dict(cpu_ms=statistics.median(x[0] for r in rows for x in r['samples_ms']),
                wall_ms=statistics.median(x[1] for r in rows for x in r['samples_ms']),
                peak_bytes=statistics.median(r['peak_bytes'] for r in rows),rss_kib=statistics.median(r['rss_kib'] for r in rows))
        print(json.dumps(dict(events=n+4,baseline=stats('0'),candidate=stats('1'),matching_hashes=15),sort_keys=True),flush=True)


if __name__=='__main__':
    if sys.argv[1]=='worker':
        worker(Path(sys.argv[2]),Path(sys.argv[3]),int(sys.argv[4]),sys.argv[5]=='stage')
    else:
        main(*(Path(s).resolve(strict=True) for s in sys.argv[1:]))
