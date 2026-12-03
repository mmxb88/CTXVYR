"""L15-B4: paired fresh-process benchmark; no model inference."""
import hashlib
import json
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BASE = '59150b66eed0bd9100552bd4a4ec98cf78cd138c'
CANDIDATE = '6df97b52c41c98ab38bf995c182d57304a67e888'
CHANGED = {
    'cache_checks.py': ('fa43404a22c46a85ac9d95e06375e1300eec788d','f55ee5e0aa0e000c526b733564c030fc2fdcde56'),
    'chunked.py': ('a7f08d9d832f3873180888376e256adba5abad8a','e5b5ba392067a503472f1c378a53d177df34d4b3'),
    'hierarchy.py': ('af20c2adf36adcf3646d005110e636f31821203f','43e02ed2f433137f6cd077eb38c1819d3cfb1892'),
    'journal.py': ('fd113abc028b99219ebab2bf9dda90c40b5cc9a2','622be6924f48dd206afba8abf4ce256a7f28a87b'),
}


def manifest(root):
    out={}
    for p in (root/'aco').rglob('*.py'):
        raw=p.read_bytes()
        out[str(p.relative_to(root/'aco'))]=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    return out


def worker(root,n):
    sys.path.insert(0,str(root))
    def audit(name,args):
        if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')):
            raise RuntimeError('external operation blocked')
    sys.addaudithook(audit)
    from aco.journal import Journal, canonical, Conflict
    from aco.chunked import SliceCaps
    from aco.chunked_unified import ChunkedUnified
    from aco.disk_index import advance
    from aco.relevance import IndexCaps, SearchCaps
    from aco.retrieval import RetrievalCaps
    from aco.sdk import CognitiveSession
    from aco.model_adapter import ExchangeCaps, prepare, validate
    from aco.context import BudgetExceeded
    from tests.test_journal import T, event, proof
    from tests.test_progress import task
    phases, hashes = {}, []
    def measure(name,fn):
        cpu,wall=time.process_time_ns(),time.perf_counter_ns()
        result=fn()
        phases[name]=dict(cpu_ns=time.process_time_ns()-cpu,wall_ns=time.perf_counter_ns()-wall)
        return result
    def remember(value):
        hashes.append(hashlib.sha256(canonical(value).encode('ascii')).hexdigest())
    with tempfile.TemporaryDirectory() as tmp, Journal(tmp,'A') as j:
        p=Path(tmp); index=p/'index.sqlite'; engine=ChunkedUnified(p/'cache',mode='single')
        try:
            def write():
                j.commit('base',[proof(),event('o1','goal','objective',evidence=['p1']),event('c1','rule','constraint',evidence=['p1']),
                    task(critical=['o1','c1']),task('b1','task:b',deps=['task:a'],critical=['o1','c1'])])
                for start in range(0,n,64):
                    j.commit('batch:'+str(start),[event('f'+str(i),'key:'+str(i),'fact',
                        ('quartz' if i%2 else 'cobalt')+' item '+str(i)+' '+('z'*512),evidence=['p1'])
                        for i in range(start,min(n,start+64))])
                for i in range(0,n,32):
                    j.commit('revision:'+str(i),[event('r'+str(i),'key:'+str(i),'fact',
                        'quartz revised '+str(i),version=2,supersedes='f'+str(i),evidence=['p1'])])
            measure('write',write)
            sc=SliceCaps(64,10000,2000000,5000,10000000)
            ic=IndexCaps(5000,10000,20000000,100000)
            rc=RetrievalCaps(1000,5000,10000,10000000,10000000)
            search=SearchCaps(1000,20,10000,5000,2000000)
            ec=ExchangeCaps(200000,10000,4,1000,8)
            def stage(job):
                for _ in range(100):
                    if engine.current.step(j,job=job,source_epoch='bench',as_of=T,caps=sc)['complete']: break
                else: raise AssertionError('incomplete stage')
                return advance(index,j,source_epoch='bench',as_of=T,caps=ic,max_postings=100000)
            measure('stage',lambda:stage('initial'))
            session=CognitiveSession(j,'bench',T)
            def exchange(s,job,query,budget):
                opts=dict(job=job,task_key='task:b',query=query,limit=20,current_caps=sc,
                    search_caps=search,retrieval_caps=rc,budget_bytes=budget)
                r=prepare(s,engine,index,question='next step?',context_options=opts,caps=ec)
                c=json.loads(json.loads(r.body)['messages'][1]['content'])['context']
                assert {e['id'] for e in c['immediate']+c['working']}=={'o1','c1','p1','a1','b1'}
                assert not {e['id'] for e in c['retrieved']} & {'f'+str(i) for i in range(0,n,32)}
                raw=canonical(dict(request_id=r.request_id,observations=[dict(text='fixture',references=['o1'])])).encode()
                result=json.loads(validate(s,r,raw,caps=ec))
                assert result['truth_verified'] is False and result['journal_write_authorized'] is False
                result.pop('request_id'); remember([c,result])
            def reads():
                for i in range(8): exchange(session,'initial',('quartz','cobalt')[i%2],(9000,16000)[(i//2)%2])
                try: exchange(session,'initial','quartz',1)
                except BudgetExceeded as exc: remember(['budget',exc.required])
                else: raise AssertionError('budget refusal missing')
            measure('exchange',reads)
            def delta():
                j.commit('delta',[event('last','last','fact','sapphire',evidence=['p1'])])
                try: session.describe()
                except Conflict: remember('stale refusal')
                else: raise AssertionError('stale session accepted')
                assert stage('next')['decoded_rows']==1
                exchange(CognitiveSession(j,'bench',T),'next','sapphire',9000)
            measure('delta',delta)
            remember(j.recover(as_of=T))
        finally: engine.close()
    print(json.dumps(dict(keys=n+5,phases=phases,hashes=hashes,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),sort_keys=True))


def main(roots):
    a,b=map(manifest,roots)
    if a.keys()!=b.keys() or {k for k in a if a[k]!=b[k]}!=set(CHANGED): raise ValueError('unexpected source differences')
    if any((a[k],b[k])!=v for k,v in CHANGED.items()): raise ValueError('source blob mismatch')
    print(json.dumps(dict(baseline=BASE,candidate=CANDIDATE,source_blobs=[a,b]),sort_keys=True),flush=True)
    for n in (128,512):
        pairs=[]
        for rep in range(3):
            pair={}
            for arm in (rep%2,1-rep%2):
                cmd=[sys.executable,'-B',str(Path(__file__).resolve()),'worker',str(roots[arm]),str(n)]
                r=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
                if r.returncode: raise RuntimeError(r.stderr)
                pair[arm]=json.loads(r.stdout)
                print(json.dumps(dict(n=n,rep=rep,arm=arm,**pair[arm]),sort_keys=True),flush=True)
            assert pair[0]['hashes']==pair[1]['hashes']
            if pairs: assert pair[0]['hashes']==pairs[0][0]['hashes']
            pairs.append(pair)
        summary={}
        for arm in (0,1):
            summary[arm]={m:statistics.median(sum(p[arm]['phases'][k][m] for k in p[arm]['phases']) for p in pairs) for m in ('cpu_ns','wall_ns')}
            summary[arm]['rss_kib']=statistics.median(p[arm]['rss_kib'] for p in pairs)
            summary[arm]['phase_cpu_ns']={k:statistics.median(p[arm]['phases'][k]['cpu_ns'] for p in pairs) for k in pairs[0][arm]['phases']}
        print('SUMMARY',json.dumps(dict(n=n,pairs=len(pairs),parity_hashes=len(pairs[0][0]['hashes']),summary=summary),sort_keys=True),flush=True)


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='worker': worker(Path(sys.argv[2]).resolve(),int(sys.argv[3]))
    elif len(sys.argv)==3: main(tuple(Path(x).resolve() for x in sys.argv[1:]))
    else: raise SystemExit('usage: paired_engine.py BASE_TREE CANDIDATE_TREE')
