"""Prepared official MCP v1 client check. Not executed in R91; no SDK available."""
import argparse
import asyncio
import json
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(args):
    profile = json.loads(args.profile.read_text())['mcpServers']['ctxvyr']
    server = StdioServerParameters(command=profile['command'], args=profile['args'])
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            info = await session.initialize()
            assert info.protocolVersion == '2025-06-18'
            tools = await session.list_tools()
            assert [t.name for t in tools.tools] == ['adaptive_lookup']
            result = await session.call_tool('adaptive_lookup', {'keys': args.keys})
            assert result.isError is False
            assert len(result.content) == 1 and result.content[0].type == 'text'
            response = json.loads(result.content[0].text)
            expected = json.loads(args.expected.read_text())
            assert response == expected
            assert response['action_authorized'] is False
            print(json.dumps({'protocol': info.protocolVersion, 'rows': len(args.keys), 'exact': True}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile', type=Path, required=True)
    p.add_argument('--expected', type=Path, required=True)
    p.add_argument('keys', nargs='+')
    asyncio.run(check(p.parse_args()))
