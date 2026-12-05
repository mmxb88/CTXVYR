import sys
from aco.mcp_stdio import WireCaps
from ctxvyr_local_mcp.protocol_cancel import CancelStdio

def lookup(keys):
    server.check()
    return dict(status='accepted',response=dict(results=[dict(key=k,status='available',value='ok') for k in keys],action_authorized=False),action_authorized=False)
server=CancelStdio(lookup,WireCaps(8192,8192,32))
server.serve(sys.stdin.buffer,sys.stdout.buffer)
