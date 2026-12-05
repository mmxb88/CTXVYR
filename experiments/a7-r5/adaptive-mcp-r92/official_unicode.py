"""R92 official SDK client, successful lookup after two rejected requests."""
import argparse, asyncio, importlib.metadata as md, json, pathlib
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

async def run(root):
    assert md.version('mcp')=='1.30.0'
    profile=json.loads((root/'guarded-agent-profile.json').read_text())['mcpServers']['ctxvyr']
    expected=json.loads((root/'expected.json').read_text())
    keys=[r['key'] for r in expected['response']['results']]
    rejects=[]
    async with stdio_client(StdioServerParameters(command=profile['command'],args=profile['args'])) as (reader,writer):
        async with ClientSession(reader,writer) as session:
            info=await session.initialize()
            assert info.protocolVersion=='2025-06-18'
            tools=await session.list_tools()
            assert [t.name for t in tools.tools]==['adaptive_lookup']
            for name,args in [('foreign_project',{'keys':keys,'project':'beta'}),('duplicate_keys',{'keys':[keys[0],keys[0]]})]:
                try:
                    await session.call_tool('adaptive_lookup',args)
                except McpError as e:
                    assert e.error.code==-32602
                    rejects.append({'case':name,'code':e.error.code})
                else: raise AssertionError('invalid arguments accepted')
            result=await session.call_tool('adaptive_lookup',{'keys':keys})
            assert result.isError is False and len(result.content)==1 and result.content[0].type=='text'
            out=json.loads(result.content[0].text)
            assert out==expected and out['action_authorized'] is False
    print(json.dumps({'sdk':md.version('mcp'),'protocol':info.protocolVersion,'rows':len(keys),'exact':True,'rejections':rejects,'response':out},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('fixture',type=pathlib.Path);asyncio.run(run(p.parse_args().fixture))
