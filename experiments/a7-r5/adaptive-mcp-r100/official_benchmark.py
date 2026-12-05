"""R100 official client benchmark of one frozen segmented snapshot."""
import asyncio, importlib.metadata as md, json, pathlib, sys, time, statistics
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

async def run(root):
    assert md.version('mcp')=='1.30.0'
    expected=json.loads((root/'expected.json').read_text())
    params=StdioServerParameters(command='/usr/bin/python',args=['-B','/mnt/data/ctxvyr-r54/guard.py','/mnt/data/ctxvyr-r94/.venv/bin/python','-B',str(pathlib.Path(__file__).resolve().parent/'segmented_mcp.py'),'--config',str(root/'config.json')])
    rows=[]; rejects=[]; start=time.perf_counter()
    async with stdio_client(params) as (r,w):
        async with ClientSession(r,w) as s:
            info=await s.initialize(); startup=time.perf_counter()-start
            assert info.protocolVersion=='2025-06-18'
            tools=await s.list_tools(); assert [t.name for t in tools.tools]==['adaptive_lookup']
            for args in ({'keys':[expected[0]['key']],'project':'beta'},{'keys':[expected[0]['key']]*2}):
                try: await s.call_tool('adaptive_lookup',args)
                except McpError as e:
                    assert e.error.code==-32602; rejects.append(e.error.code)
                else: raise AssertionError('invalid request accepted')
            for n in (4,8,16):
                for rep in range(3):
                    subset=expected[:n]
                    if rep==2: subset=subset[:-1]+[dict(key='missing',status='missing',value=None)]
                    t=time.perf_counter(); result=await s.call_tool('adaptive_lookup',{'keys':[x['key'] for x in subset]}); ms=(time.perf_counter()-t)*1000
                    assert not result.isError and len(result.content)==1 and result.content[0].type=='text'
                    out=json.loads(result.content[0].text)
                    assert out==dict(status='accepted',response=dict(results=subset,action_authorized=False),action_authorized=False),out
                    rows.append(dict(keys=n,rep=rep+1,ms=ms,exact=True))
    import resource
    memory=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    print(json.dumps(dict(sdk=md.version('mcp'),protocol=info.protocolVersion,initialization_seconds=startup,requests=len(rows),exact_rows=sum(x['keys'] for x in rows),rejections=rejects,median_ms_by_keys={n:statistics.median(x['ms'] for x in rows if x['keys']==n) for n in (4,8,16)},max_ms=max(x['ms'] for x in rows),reaped_child_maxrss_kib=memory,wall_seconds=time.perf_counter()-start,rows=rows),indent=2))
if __name__=='__main__': asyncio.run(run(pathlib.Path(sys.argv[1]).resolve()))
