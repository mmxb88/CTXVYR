"""Official MCP 1.30.0 client using public call_tool/send_notification APIs.
Stream observation records actual SDK request IDs and response frames.
"""
import asyncio, hashlib, importlib.metadata as md, json, pathlib, time, os
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
O=pathlib.Path(__file__).resolve().parent
trace=[]
def record(direction,item):
 if isinstance(item,Exception): raise item
 o=item.message.model_dump(by_alias=True,mode='json',exclude_none=True)
 trace.append(dict(direction=direction,message=o))
 with (O/'baseline-trace.jsonl').open('a') as f:f.write(json.dumps(trace[-1],ensure_ascii=False)+'\n')
class Read:
 def __init__(self,stream):self.stream=stream
 async def __aenter__(self):await self.stream.__aenter__();return self
 async def __aexit__(self,*args):return await self.stream.__aexit__(*args)
 async def __aiter__(self):
  async for item in self.stream:
   record('in',item);yield item
class Write:
 def __init__(self,stream):self.stream=stream
 async def __aenter__(self):await self.stream.__aenter__();return self
 async def __aexit__(self,*args):return await self.stream.__aexit__(*args)
 async def send(self,item):record('out',item);await self.stream.send(item)
import fcntl,sys

def busy(fd):
 try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:return True
 fcntl.flock(fd,fcntl.LOCK_UN);return False

async def main():
 assert md.version('mcp')=='1.30.0'
 root=pathlib.Path(sys.argv[1]).resolve(); expected=json.loads((root/'expected.json').read_text())[:16];keys=[x['key'] for x in expected]
 params=StdioServerParameters(command='/usr/bin/python',args=['-B',sys.argv[2],sys.argv[3],'-B','-m','ctxvyr_segmented_mcp','--config',str(root/'config.json')])
 fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY);rows=[]
 try:
  async with stdio_client(params) as (r,w):
   async with ClientSession(Read(r),Write(w)) as s:
    info=await s.initialize();assert info.protocolVersion=='2025-06-18'
    tools=await s.list_tools();assert [t.name for t in tools.tools]==['adaptive_lookup'];assert not busy(fd)
    for trial in range(3):
     task=asyncio.create_task(s.call_tool('adaptive_lookup',{'keys':keys}))
     try:
      async with asyncio.timeout(5):
       while not busy(fd):
        assert not task.done();await asyncio.sleep(.001)
      ident=[x['message']['id'] for x in trace if x['direction']=='out' and x['message'].get('method')=='tools/call'][-1];assert not task.done()
      t=time.monotonic()
      await s.send_notification(types.ClientNotification(types.CancelledNotification(params=types.CancelledNotificationParams(requestId=ident,reason='R112 controlled test'))))
      await asyncio.wait_for(s.send_ping(),timeout=5);elapsed=time.monotonic()-t
      assert not busy(fd);assert not task.done();assert not any(x['direction']=='in' and x['message'].get('id')==ident for x in trace)
     finally:
      task.cancel()
      try:await task
      except asyncio.CancelledError:pass
     result=await asyncio.wait_for(s.call_tool('adaptive_lookup',{'keys':keys}),timeout=5)
     assert not result.isError and len(result.content)==1 and result.content[0].type=='text'
     assert json.loads(result.content[0].text)==dict(status='accepted',response=dict(results=expected,action_authorized=False),action_authorized=False)
     rows.append(dict(trial=trial+1,cancelled_id=ident,active_lock_observed=True,lock_released=True,ping_ms=elapsed*1000,recovery_rows=len(keys),exact=True))
    assert all(not any(x['direction']=='in' and x['message'].get('id')==row['cancelled_id'] for x in trace) for row in rows)
 finally:os.close(fd)
 print(json.dumps(dict(sdk=md.version('mcp'),protocol=info.protocolVersion,cancelled_calls=len(rows),cancelled_replies=0,recovery_rows=sum(x['recovery_rows'] for x in rows),trace_messages=len(trace),rows=rows),indent=2))
if __name__=='__main__':asyncio.run(main())
