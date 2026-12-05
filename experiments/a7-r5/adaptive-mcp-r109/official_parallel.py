"""Two official MCP sessions on the same frozen R109 synthetic snapshot."""
import asyncio, contextlib, fcntl, importlib.metadata as md, json, os, pathlib, resource, statistics, sys, time
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

async def run(root,guard,python):
    assert md.version('mcp')=='1.30.0'
    expected=json.loads((root/'expected.json').read_text())
    params=StdioServerParameters(command='/usr/bin/python',args=['-B',guard,python,'-B','-m','ctxvyr_segmented_mcp','--config',str(root/'config.json')])
    start=time.perf_counter(); rows=[]; rejects=[]; busy=[]
    async with contextlib.AsyncExitStack() as stack:
        sessions=[]
        for i in range(2):
            r,w=await stack.enter_async_context(stdio_client(params))
            sessions.append(await stack.enter_async_context(ClientSession(r,w)))
        info=await asyncio.gather(*(s.initialize() for s in sessions)); startup=time.perf_counter()-start
        assert all(x.protocolVersion=='2025-06-18' for x in info)
        tools=await asyncio.gather(*(s.list_tools() for s in sessions))
        assert all([t.name for t in x.tools]==['adaptive_lookup'] for x in tools)
        for i,s in enumerate(sessions):
            for args in ({'keys':[expected[0]['key']],'project':'beta'},{'keys':[expected[0]['key']]*2}):
                try: await s.call_tool('adaptive_lookup',args)
                except McpError as e:
                    assert e.error.code==-32602; rejects.append(dict(session=i,code=e.error.code))
                else: raise AssertionError('invalid request accepted')
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for i,s in enumerate(sessions):
                result=await s.call_tool('adaptive_lookup',{'keys':[expected[0]['key']]})
                assert result.isError and len(result.content)==1 and result.content[0].type=='text'
                out=json.loads(result.content[0].text)
                assert out==dict(status='unavailable',response=None,action_authorized=False,reason='execution'),out
                busy.append(dict(session=i,result=out))
            fcntl.flock(fd,fcntl.LOCK_UN)
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            async def lookup(i,s,subset,n,rep):
                begin=time.perf_counter_ns(); result=await s.call_tool('adaptive_lookup',{'keys':[x['key'] for x in subset]}); end=time.perf_counter_ns()
                assert not result.isError and len(result.content)==1 and result.content[0].type=='text'
                assert json.loads(result.content[0].text)==dict(status='accepted',response=dict(results=subset,action_authorized=False),action_authorized=False)
                return dict(session=i,keys=n,rep=rep,begin_ns=begin,end_ns=end,ms=(end-begin)/1e6,exact=True)
            for n in (4,8,16):
                for rep in range(3):
                    subset=expected[:n] if rep!=2 else expected[:n-1]+[dict(key='missing',status='missing',value=None)]
                    rows.extend(await asyncio.gather(*(lookup(i,s,subset,n,rep+1) for i,s in enumerate(sessions))))
        finally: os.close(fd)
    overlaps=sum(max(a['begin_ns'],b['begin_ns'])<min(a['end_ns'],b['end_ns']) for a,b in zip(rows[::2],rows[1::2]))
    print(json.dumps(dict(sdk=md.version('mcp'),protocol=info[0].protocolVersion,sessions=2,initialization_seconds=startup,requests=len(rows),exact_rows=sum(x['keys'] for x in rows),invalid_refusals=rejects,exclusive_refusals=busy,overlapping_request_rounds=overlaps,median_ms_by_keys={n:statistics.median(x['ms'] for x in rows if x['keys']==n) for n in (4,8,16)},max_ms=max(x['ms'] for x in rows),reaped_child_maxrss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,wall_seconds=time.perf_counter()-start,rows=rows),indent=2))
if __name__=='__main__': asyncio.run(run(pathlib.Path(sys.argv[1]).resolve(),sys.argv[2],sys.argv[3]))
