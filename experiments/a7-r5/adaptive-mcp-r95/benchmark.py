"""R95 synthetic journal-size benchmark, installed local MCP, no inference."""
import hashlib, json, pathlib, statistics, subprocess, sys, tempfile, time
from aco.journal import Journal

AS_OF = '2026-02-10T00:00:00.000000Z'
SIZES = (16, 128, 512, 2048)
COUNTS = (1, 4, 16)
REPEATS = 5

def frame(i, method, params=None):
    value = dict(jsonrpc='2.0', method=method)
    if i is not None: value['id'] = i
    if params is not None: value['params'] = params
    return (json.dumps(value, ensure_ascii=True) + '\n').encode('ascii')

def event(i):
    key = f'k{i:05d}'
    return dict(id=key+'-1', key=key, kind='constraint', version=1,
        at='2026-02-01T00:00:00.000000Z', source='r95-synthetic',
        value=f'Valeur {i:05d} — Québec 東京', supersedes=None,
        expires='2026-03-01T00:00:00.000000Z', evidence=[])

def digests(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('*.sqlite3'))}

def run_case(root, n):
    events = [event(i) for i in range(n)]
    with Journal(root, 'alpha') as journal:
        journal.commit('synthetic', events)
    before = digests(root)
    config = root/'config.json'
    config.write_text(json.dumps(dict(root=str(root), project='alpha', as_of=AS_OF, mode='auto')))
    measurements = []
    with subprocess.Popen([sys.executable, '-B', '-m', 'ctxvyr_local_mcp', '--config', str(config)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        def exchange(payload):
            t = time.perf_counter_ns()
            p.stdin.write(payload); p.stdin.flush()
            raw = p.stdout.readline(8193)
            elapsed = (time.perf_counter_ns()-t)/1e6
            assert raw.endswith(b'\n') and len(raw)<=8192, raw
            return json.loads(raw), elapsed, len(payload), len(raw)
        init, startup, _, _ = exchange(frame(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='r95-benchmark',version='1'))))
        assert init['result']['protocolVersion']=='2025-06-18'
        p.stdin.write(frame(None,'notifications/initialized')); p.stdin.flush()
        ident=2
        for rep in range(REPEATS):
            for count in COUNTS:
                indices = [j*(n-1)//max(1,count-1) for j in range(count)]
                keys = [events[i]['key'] for i in indices]
                expected = dict(status='accepted',response=dict(results=[dict(key=events[i]['key'],status='available',value=events[i]['value']) for i in indices],action_authorized=False),action_authorized=False)
                reply,ms,req_bytes,resp_bytes=exchange(frame(ident,'tools/call',dict(name='adaptive_lookup',arguments=dict(keys=keys))))
                assert reply['id']==ident, reply
                result=json.loads(reply['result']['content'][0]['text'])
                exact = result==expected
                measurements.append(dict(repetition=rep+1,requested_keys=count,ms=ms,request_bytes=req_bytes,response_bytes=resp_bytes,exact=exact,status=result.get('status'),reason=result.get('reason')))
                ident+=1
        p.stdin.close(); p.wait(timeout=5); stderr=p.stderr.read().decode()
        assert p.returncode==0, stderr
    assert before==digests(root), 'journal changed'
    return dict(events=n,sqlite_bytes=sum(p.stat().st_size for p in root.glob('*.sqlite3')),initialize_ms=startup,measurements=measurements,sqlite_unchanged=True)

if __name__=='__main__':
    cases=[]
    with tempfile.TemporaryDirectory(prefix='ctxvyr-r95-') as temp:
        for n in SIZES:
            root=pathlib.Path(temp)/str(n);root.mkdir()
            cases.append(run_case(root,n))
    summary=[]
    for case in cases:
        for count in COUNTS:
            rows=[x for x in case['measurements'] if x['requested_keys']==count]
            summary.append(dict(events=case['events'],keys=count,passed=sum(x['exact'] for x in rows),total=len(rows),median_ms=statistics.median(x['ms'] for x in rows),max_ms=max(x['ms'] for x in rows)))
    print(json.dumps(dict(schema='ctxvyr-r95-benchmark-v1',synthetic=True,python=sys.version,mode='auto/direct',model_calls=0,tokenizer_calls=0,cases=cases,summary=summary),indent=2))
