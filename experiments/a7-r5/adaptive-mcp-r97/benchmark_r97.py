"""R97: bounded cross-project scaling, independent local stdio sessions."""
import argparse, hashlib, json, pathlib, selectors, statistics, subprocess, sys, tempfile, time
from aco.journal import Journal
from baseline_r95 import AS_OF, event, frame, digests

PROJECTS = ('alpha', 'beta', 'gamma', 'delta')
N = 25000
COUNTS = (1, 4, 16)
REPEATS = 5


def item(project, i):
    e = event(i)
    e['value'] = project + ':' + e['value']
    return e


def create(root):
    for project in PROJECTS:
        with Journal(root, project) as j:
            for first in range(0, N, 2048):
                j.commit('batch-'+str(first), [item(project,i) for i in range(first,min(N,first+2048))])
            e = item(project,N)
            e.update(key='only-'+project, id='only-'+project+'-1')
            j.commit('exclusive', [e])


def sample(pid):
    data = pathlib.Path(f'/proc/{pid}/smaps_rollup').read_text()
    return {key:int(next(line.split()[1] for line in data.splitlines() if line.startswith(key+':'))) for key in ('Rss','Pss','Private_Clean','Private_Dirty')}


def run(root, agents):
    processes = []
    with selectors.DefaultSelector() as sel:
        try:
            for i in range(agents):
                project=PROJECTS[i%len(PROJECTS)]
                config=root/f'config-{i}.json'
                config.write_text(json.dumps(dict(root=str(root),project=project,as_of=AS_OF,mode='auto')))
                p=subprocess.Popen([sys.executable,'-B','-m','ctxvyr_local_mcp','--config',str(config)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
                processes.append(p)
                sel.register(p.stdout,selectors.EVENT_READ,i)
            def exchange(payloads):
                pending=set(range(agents)); buffers=[bytearray() for _ in processes]; start=[]; replies={}; end={}
                for p,payload in zip(processes,payloads):
                    start.append(time.perf_counter_ns());p.stdin.write(payload)
                deadline=time.monotonic()+8
                while pending:
                    left=deadline-time.monotonic()
                    if left<=0:raise TimeoutError('round deadline')
                    for key,_ in sel.select(left):
                        i=key.data;data=key.fileobj.read(8193)
                        if not data or i not in pending:raise ValueError('unexpected output or EOF')
                        buffers[i].extend(data)
                        if len(buffers[i])>8192:raise ValueError('oversize response')
                        if b'\n' in buffers[i]:
                            if buffers[i].count(b'\n')!=1 or not buffers[i].endswith(b'\n'):raise ValueError('unexpected frames')
                            end[i]=time.perf_counter_ns();replies[i]=json.loads(buffers[i]);pending.remove(i)
                return replies,start,end
            init=frame(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='r97',version='1')))
            replies,_,_=exchange([init]*agents)
            assert all(r['result']['protocolVersion']=='2025-06-18' for r in replies.values())
            for p in processes:p.stdin.write(frame(None,'notifications/initialized'))
            bad=[frame(2,'tools/call',dict(name='adaptive_lookup',arguments=dict(keys=['k00000'],project=PROJECTS[(i+1)%4]))) for i in range(agents)]
            replies,_,_=exchange(bad)
            assert all(r['id']==2 and r['error']['code']==-32602 for r in replies.values())
            rows=[];memory=[]
            def snapshot(label):
                memory.append(dict(label=label,servers=[sample(p.pid) for p in processes],controller=sample(__import__('os').getpid())))
            snapshot('initialized')
            for rep in range(REPEATS):
                for count in COUNTS:
                    ident=3+rep*3+COUNTS.index(count)
                    payloads=[];expected=[]
                    for i in range(agents):
                        project=PROJECTS[i%4];other=PROJECTS[(i+1)%4]
                        indices=[j*(N-1)//max(1,count-1) for j in range(count)]
                        items=[dict(key=item(project,j)['key'],status='available',value=item(project,j)['value']) for j in indices]
                        if count>1:
                            items[-1]=dict(key='only-'+other,status='missing',value=None)
                            items[-2]=dict(key='only-'+project,status='available',value=item(project,N)['value'])
                        expected.append(dict(status='accepted',response=dict(results=items,action_authorized=False),action_authorized=False))
                        payloads.append(frame(ident,'tools/call',dict(name='adaptive_lookup',arguments=dict(keys=[x['key'] for x in items]))))
                    replies,start,end=exchange(payloads)
                    for i,r in replies.items():
                        assert r['id']==ident
                        result=json.loads(r['result']['content'][0]['text'])
                        assert result==expected[i], (i,result,expected[i])
                        rows.append(dict(round=ident,session=i,project=PROJECTS[i%4],keys=count,ms=(end[i]-start[i])/1e6,exact=True,foreign_missing=count>1))
                    if count==16:snapshot('round-'+str(rep+1))
            for p in processes:p.stdin.close()
            for p in processes:
                p.wait(timeout=5);assert p.returncode==0,p.stderr.read()
            summary=[dict(keys=k,requests=sum(r['keys']==k for r in rows),median_ms=statistics.median(r['ms'] for r in rows if r['keys']==k),max_ms=max(r['ms'] for r in rows if r['keys']==k)) for k in COUNTS]
            return dict(sessions=agents,override_refusals=agents,rows=rows,summary=summary,memory=memory,all_exit_zero=True)
        finally:
            for p in processes:
                if p.poll() is None:p.kill();p.wait()
                for f in (p.stdin,p.stdout,p.stderr):f.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('agents',type=int,choices=[8,16]);a=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ctxvyr-r97-') as tmp:
        root=pathlib.Path(tmp);create(root);before=digests(root)
        result=run(root,a.agents);assert before==digests(root)
        result.update(events_per_project=N+1,projects=list(PROJECTS),total_events=(N+1)*4,sqlite_sizes={p.name:p.stat().st_size for p in root.glob('*.sqlite3')},sqlite_unchanged=True,model_calls=0,tokenizer_calls=0)
        print(json.dumps(result,indent=2))
