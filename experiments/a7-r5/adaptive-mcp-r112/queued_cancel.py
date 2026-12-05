"""Official SDK queued cancellation while a real segmented lookup is active."""
import asyncio, json, pathlib, sys, time, os
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
import official_cancel as tap

# Redirect observer to a dedicated trace file without changing the SDK wrappers.
def record(direction,item):
    if isinstance(item,Exception): raise item
    obj=item.message.model_dump(by_alias=True,mode='json',exclude_none=True)
    row=dict(direction=direction,message=obj);tap.trace.append(row)
    with (tap.O/'queued-trace.jsonl').open('a') as f: f.write(json.dumps(row,ensure_ascii=False)+'\n')
tap.record=record

def ids():
    return [x['message']['id'] for x in tap.trace if x['direction']=='out' and x['message'].get('method')=='tools/call']
def received(ident):
    return any(x['direction']=='in' and x['message'].get('id')==ident for x in tap.trace)
def exact(result,expected):
    assert not result.isError and len(result.content)==1 and result.content[0].type=='text'
    assert json.loads(result.content[0].text)==dict(status='accepted',response=dict(results=expected,action_authorized=False),action_authorized=False)

async def main():
    root=pathlib.Path(sys.argv[1]).resolve();expected=json.loads((root/'expected.json').read_text())[:16];keys=[x['key'] for x in expected]
    params=StdioServerParameters(command='/usr/bin/python',args=['-B',sys.argv[2],sys.argv[3],'-B','-m','ctxvyr_segmented_mcp','--config',str(root/'config.json')])
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY);rows=[]
    try:
        async with stdio_client(params) as (r,w):
            async with ClientSession(tap.Read(r),tap.Write(w)) as s:
                info=await s.initialize();assert info.protocolVersion=='2025-06-18'
                assert [t.name for t in (await s.list_tools()).tools]==['adaptive_lookup']
                for trial in range(3):
                    active=asyncio.create_task(s.call_tool('adaptive_lookup',{'keys':keys}));queued=None
                    try:
                        async with asyncio.timeout(5):
                            while not tap.busy(fd):
                                assert not active.done();await asyncio.sleep(.001)
                        active_id=ids()[-1];count=len(ids())
                        queued=asyncio.create_task(s.call_tool('adaptive_lookup',{'keys':keys[:4]}))
                        async with asyncio.timeout(5):
                            while len(ids())==count:
                                assert not active.done();await asyncio.sleep(.001)
                        queued_id=ids()[-1];assert queued_id!=active_id and tap.busy(fd) and not active.done()
                        await s.send_notification(types.ClientNotification(types.CancelledNotification(params=types.CancelledNotificationParams(requestId=queued_id,reason='R112 queued test'))))
                        assert tap.busy(fd) and not active.done() and not queued.done()
                        exact(await asyncio.wait_for(active,timeout=5),expected)
                        await asyncio.wait_for(s.send_ping(),timeout=5)
                        assert not queued.done() and not received(queued_id) and not tap.busy(fd)
                    finally:
                        for task in (active,queued):
                            if task is not None and not task.done():
                                task.cancel()
                                try:await task
                                except asyncio.CancelledError:pass
                    exact(await asyncio.wait_for(s.call_tool('adaptive_lookup',{'keys':keys}),timeout=5),expected)
                    rows.append(dict(trial=trial+1,active_id=active_id,cancelled_queued_id=queued_id,active_lock_at_notification=True,active_exact_rows=16,recovery_exact_rows=16,queued_response=False))
                assert all(not received(row['cancelled_queued_id']) for row in rows)
    finally:os.close(fd)
    print(json.dumps(dict(sdk=tap.md.version('mcp'),protocol=info.protocolVersion,queued_cancelled=len(rows),queued_replies=0,active_exact_rows=48,recovery_exact_rows=48,trace_messages=len(tap.trace),rows=rows),indent=2))
if __name__=='__main__':asyncio.run(main())
