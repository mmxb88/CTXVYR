import asyncio,contextlib,hashlib,json,os,sys,time,uuid,subprocess
from pathlib import Path
from datetime import timedelta
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from test_cutover import Tests as Fixture
from cutover import config_pin
from ctxvyr_cognitive.dependencies import digest
from ctxvyr_cognitive.selector import decode
from routed_gateway import Routed
from peer_route import capture,seal
from test_lifecycle import until,socket_ready
HERE=Path(__file__).resolve().parent
async def main():
    Fixture.setUpClass();t=Fixture('test_activation');t.setUp();f=t.f;children=[];checks=[];counts=[0,0];start=time.monotonic();backends=[];overlap=[]
    def check(n,b):assert b,n;checks.append(n);print(n,file=sys.stderr,flush=True)
    def inv():return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for x in (f.old,f.new) for d in (x.source,x.index) for p in d.rglob('*') if p.is_file()}
    def run(*args):return subprocess.check_output([sys.executable,'-I','-B','-m',*map(str,args)],timeout=10)
    def diag():return [json.loads(run('ctxvyr_service.cli','diagnose',*sa,*a)) for sa,a in backends]
    before=inv();cfg=Path(f.t.name)/'gateway.json';key=Path(f.t.name)/'key';key.write_bytes(f.key);key.chmod(0o600)
    # Fixture has fixed clock; re-provision authenticated payloads with real validity times.
    from ctxvyr_cognitive.admission import Gate,envelope
    from cutover import Cutover
    now=int(time.time());g=Gate(Path(f.t.name)/'real-registry',f.key,'alpha');f.p1['update']=envelope(f.key,'alpha',1,'0'*64,f.b1,f.m1,now-1,now+600);f.p2['update']=envelope(f.key,'alpha',2,digest(f.p1['update']['body']),f.b2,f.m2,now-1,now+600)
    g.provision(f.p1['update'],f.b1,f.m1,f.b1['audit_sha256'],f.b1['allowed_keys']);c=Cutover(g);c.bind(f.p1,f.old.path,config_pin(f.old.path),digest(f.p1))
    def activate():return c.activate(f.p2,f.new.path,config_pin(f.new.path),digest(f.p2))
    routes={}
    async def launch(x):
        d=x.root/'sock';d.mkdir(mode=0o700);a=['--config',str(x.path),'--coordinator',str(x.root/'coord'),'--epoch',uuid.uuid4().hex,'--limit','8'];sa=['--socket-dir',str(d)]
        run('ctxvyr_merkle_mcp.autonomous',*a[:6],'--role','initialize');run('ctxvyr_watchdog.cli','provision',*a)
        p=subprocess.Popen([sys.executable,'-I','-B','-m','ctxvyr_service.cli','daemon',*sa,*a]);children.append(p);backends.append((sa,a));await until(lambda:socket_ready(d/'mcp.sock'));routes[str(x.path)]=capture(d,p.pid,config_pin(x.path))
    def exact(obj,seq):
        keys=[r['key'] for r in obj['constraint_versions']];rows=decode(obj['context'],keys);x=f.old if seq==1 else f.new
        assert obj['context_provenance']['catalog_sequence']==seq and obj['context_provenance']['action_authorized'] is False
        assert len(rows)==248 and rows==[dict(key=k,status='available',value=x.value(k)) for k in keys];counts[seq-1]+=len(rows)
    try:
        await launch(f.old);await launch(f.new);await asyncio.sleep(.2);initial=diag();conf=dict(registry=str(g.root),key_file=str(key),project='alpha',routes=seal(f.key,routes));cfg.write_text(json.dumps(conf));cfg.chmod(0o600)
        async with contextlib.AsyncExitStack() as stack:
            ss=[]
            for i in range(4):
                rd,wr=await stack.enter_async_context(stdio_client(StdioServerParameters(command=sys.executable,args=['-B',str(HERE/'routed_gateway.py'),'--config',str(cfg)])))
                s=await stack.enter_async_context(ClientSession(rd,wr,read_timeout_seconds=timedelta(seconds=20)));await s.initialize();assert [x.name for x in (await s.list_tools()).tools]==['cognitive_context'];ss.append(s)
            check('four official sessions',len(ss)==4)
            async def read(s,seq):
                r=await s.call_tool('cognitive_context',{'query':'all context'});assert not r.isError,r;exact(json.loads(r.content[0].text),seq)
            await asyncio.gather(*(read(s,1) for s in ss));check('four V1 requests exact',counts[0]==992)
            # Force a cutover after old data retrieval, before final validation.
            # This independent instance uses the same service path as the MCP frontends.
            engine=Routed(conf)
            async def overlap_read(s):
                r=await s.call_tool('cognitive_context',{'query':'all context'})
                if r.isError:
                    assert not r.structuredContent,r
                    overlap.append('refused');return
                obj=json.loads(r.content[0].text);seq=obj['context_provenance']['catalog_sequence'];assert seq in (1,2);exact(obj,seq);overlap.append(f'exact-v{seq}')
            tasks=[]
            async def cut():
                tasks.extend(asyncio.create_task(overlap_read(s)) for s in ss)
                await asyncio.sleep(.03)
                check('four overlap requests launched',len(tasks)==4 and any(not t.done() for t in tasks))
                await asyncio.to_thread(activate)
            try:await engine.context('all context',hook=cut)
            except ValueError as e:check('stale in-flight context refused','catalog is not current' in str(e))
            else:raise AssertionError('stale result accepted')
            await asyncio.gather(*tasks);check('overlap outcomes exact or refused',len(overlap)==4)
            children[0].terminate();check('old daemon retired after overlap drain',children[0].wait(timeout=12)==0 and not (f.old.root/'sock'/'mcp.sock').exists())
            n=counts[1];await asyncio.gather(*(read(s,2) for s in ss));check('same four MCP sessions read V2',counts[1]-n==992)
            try:activate()
            except ValueError:check('replay rejected',True)
            else:raise AssertionError('replay accepted')
            bad=await ss[0].call_tool('adaptive_lookup',{'keys':['k00000000']});check('raw tool not exposed',bad.isError)
        check('budgets unchanged',initial==diag());check('snapshot files unchanged',inv()==before)
        for p in children:
            if p.poll() is None:p.terminate();check('clean daemon stop',p.wait(timeout=12)==0)
        print(json.dumps(dict(checks=checks,rows_by_generation=counts,overlap=overlap,files=len(before),budgets=initial,elapsed=time.monotonic()-start),indent=2))
    finally:
        for p in children:
            if p.poll() is None:p.terminate();p.wait(timeout=12)
        t.doCleanups();Fixture.tearDownClass()
if __name__=='__main__':asyncio.run(main())
