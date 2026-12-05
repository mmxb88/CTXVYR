"""Bounded local synthetic scaling and parallel-session benchmark, unchanged CTXVYR."""
import argparse, concurrent.futures, hashlib, json, pathlib, select, statistics, subprocess, sys, tempfile, threading, time
from aco.journal import Journal
from baseline_r95 import AS_OF, event, frame, digests

COUNTS = (1, 4, 16)
REPEATS = 5
BATCH = 2048

def create(root, n, project):
    start = time.perf_counter()
    with Journal(root, project) as j:
        for first in range(0, n, BATCH):
            j.commit('synthetic-'+str(first), [event(i) for i in range(first,min(n,first+BATCH))])
    return time.perf_counter()-start

def memory(pid):
    fields = dict(line.split(':',1) for line in pathlib.Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in line)
    return {key:int(fields[key].split()[0]) for key in ('VmRSS','VmHWM')}

def session(root, n, project, label, barrier=None):
    config=root/('config-'+label+'.json')
    config.write_text(json.dumps(dict(root=str(root),project=project,as_of=AS_OF,mode='auto')))
    rows=[]
    with subprocess.Popen([sys.executable,'-B','-m','ctxvyr_local_mcp','--config',str(config)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        try:
            def exchange(payload):
                t=time.perf_counter_ns()
                p.stdin.write(payload);p.stdin.flush()
                if not select.select([p.stdout],[],[],5)[0]: raise TimeoutError('response deadline')
                raw=p.stdout.readline(8193)
                elapsed=(time.perf_counter_ns()-t)/1e6
                assert raw.endswith(b'\n') and len(raw)<=8192,raw
                return json.loads(raw),elapsed
            info,startup=exchange(frame(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='r96-'+label,version='1'))))
            assert info['result']['protocolVersion']=='2025-06-18'
            p.stdin.write(frame(None,'notifications/initialized'));p.stdin.flush()
            idle=memory(p.pid)
            ident=2
            for rep in range(REPEATS):
                for count in COUNTS:
                    indices=[i*(n-1)//max(1,count-1) for i in range(count)]
                    keys=[event(i)['key'] for i in indices]
                    expected=dict(status='accepted',response=dict(results=[dict(key=event(i)['key'],status='available',value=event(i)['value']) for i in indices],action_authorized=False),action_authorized=False)
                    if barrier: barrier.wait(timeout=10)
                    begin=time.monotonic_ns()
                    reply,ms=exchange(frame(ident,'tools/call',dict(name='adaptive_lookup',arguments=dict(keys=keys))))
                    end=time.monotonic_ns()
                    assert reply['id']==ident
                    result=json.loads(reply['result']['content'][0]['text'])
                    rows.append(dict(rep=rep+1,keys=count,ms=ms,exact=result==expected,status=result.get('status'),reason=result.get('reason'),begin_ns=begin,end_ns=end))
                    ident+=1
            final=memory(p.pid)
            p.stdin.close();p.wait(timeout=5)
            assert p.returncode==0,p.stderr.read()
        finally:
            if p.poll() is None: p.kill();p.wait()
    return dict(label=label,project=project,pid=p.pid,initialize_ms=startup,idle_kib=idle,final_kib=final,rows=rows,exit=p.returncode)

def summarize(sessions):
    summary=[]
    for count in COUNTS:
        rows=[r for s in sessions for r in s['rows'] if r['keys']==count]
        summary.append(dict(keys=count,total=len(rows),passed=sum(r['exact'] for r in rows),median_ms=statistics.median(r['ms'] for r in rows),max_ms=max(r['ms'] for r in rows)))
    return summary

def main(n, agents):
    with tempfile.TemporaryDirectory(prefix='ctxvyr-r96-') as tmp:
        root=pathlib.Path(tmp)
        try:
            creation=create(root,n,'alpha')
        except Exception as exc:
            print(json.dumps(dict(events=n,agents=agents,status='fixture_failed',error=type(exc).__name__,detail=str(exc),files={p.name:p.stat().st_size for p in root.iterdir()}),indent=2));return 2
        before=digests(root)
        if agents==1: sessions=[session(root,n,'alpha','one')]
        else:
            barrier=threading.Barrier(agents)
            with concurrent.futures.ThreadPoolExecutor(max_workers=agents) as executor:
                futures=[executor.submit(session,root,n,'alpha',f'agent-{i}',barrier) for i in range(agents)]
                sessions=[f.result(timeout=30) for f in futures]
        assert before==digests(root)
        overlap=sum(max(s['rows'][i]['begin_ns'] for s in sessions)<min(s['rows'][i]['end_ns'] for s in sessions) for i in range(len(sessions[0]['rows']))) if agents>1 else None
        print(json.dumps(dict(schema='ctxvyr-r96-v1',status='completed',events=n,agents=agents,batch=BATCH,fixture_seconds=creation,sqlite_bytes=sum(p.stat().st_size for p in root.glob('*.sqlite3')),sqlite_unchanged=True,model_calls=0,tokenizer_calls=0,sessions=sessions,all_session_intervals_overlap_rounds=overlap,summary=summarize(sessions)),indent=2))
        return 0

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('events',type=int,choices=[10000,40000,100000]);p.add_argument('agents',type=int,choices=[1,4]);a=p.parse_args();raise SystemExit(main(a.events,a.agents))
