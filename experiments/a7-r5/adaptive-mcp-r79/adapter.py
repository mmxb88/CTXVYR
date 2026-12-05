"""R79 experimental bounded MCP stdio adapter, one host-pinned session.
Uses the a7 wire primitives; not a remote or concurrent transport.
"""
import json
from aco.mcp_stdio import (VERSION, WireCaps, StdioServer, _unique,
    _bad_constant, _valid_json_values, _error, _result, _tool_result)


class AdaptiveStdio:
    serve = StdioServer.serve
    _write_frame = staticmethod(StdioServer._write_frame)

    def __init__(self, lookup, wire):
        if not callable(lookup) or type(wire) is not WireCaps:
            raise ValueError('invalid host configuration')
        self.lookup, self.wire, self.phase = lookup, wire, 'new'
        self.tool = dict(name='adaptive_lookup', description='Read-only verified retrieval; no action authorization.',
            inputSchema=dict(type='object', properties={'keys': dict(type='array', minItems=1, maxItems=16,
                uniqueItems=True, items=dict(type='string', minLength=1, maxLength=128))},
                required=['keys'], additionalProperties=False),
            annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False))

    def handle(self, raw):
        if self.phase == 'closed': return None
        if len(raw) > self.wire.request_bytes: return _error(None,-32600,'Request too large')
        try:
            o=json.loads(raw.decode('utf8'),object_pairs_hook=_unique,parse_constant=_bad_constant)
            _valid_json_values(o)
        except (ValueError,UnicodeError,RecursionError): return _error(None,-32700,'Parse error')
        if type(o) is not dict or o.get('jsonrpc')!='2.0' or type(o.get('method')) is not str or not o['method'] or set(o)-{'jsonrpc','id','method','params'}:
            return _error(None,-32600,'Invalid request')
        i=o.get('id'); p=o.get('params',{}); m=o['method']
        if 'id' not in o:
            if m=='notifications/initialized' and self.phase=='initializing' and type(p) is dict and not set(p)-{'_meta'} and type(p.get('_meta',{})) is dict: self.phase='ready'
            return None
        if type(i) not in (str,int) or (type(i) is str and len(i)>64) or (type(i) is int and abs(i)>2**53-1): return _error(None,-32600,'Invalid request ID')
        if type(p) is not dict or type(p.get('_meta',{})) is not dict: return _error(i,-32602,'Invalid params')
        if m=='initialize':
            info=p.get('clientInfo')
            if self.phase!='new': return _error(i,-32600,'Already initialized')
            if type(p.get('protocolVersion')) is not str or not p['protocolVersion'].strip() or type(p.get('capabilities')) is not dict or type(info) is not dict or any(type(info.get(k)) is not str or not info[k].strip() for k in ('name','version')): return _error(i,-32602,'Invalid initialize params')
            self.phase='initializing'
            return _result(i,dict(protocolVersion=VERSION,capabilities={'tools':{}},serverInfo=dict(name='ctxvyr-adaptive-experimental',version='0.1.0a1')))
        if m=='ping': return _error(i,-32602,'Invalid params') if set(p)-{'_meta'} else _result(i,{})
        if self.phase!='ready': return _error(i,-32002,'Not initialized')
        if m=='tools/list': return _error(i,-32602,'Invalid params') if set(p)-{'_meta'} else _result(i,dict(tools=[self.tool]))
        if m!='tools/call': return _error(i,-32601,'Method not found')
        args=p.get('arguments'); name=p.get('name')
        if set(p)-{'name','arguments','_meta'} or name!='adaptive_lookup' or type(args) is not dict or set(args)!={'keys'}: return _error(i,-32602,'Invalid tool params')
        keys=args['keys']
        if type(keys) is not list or not 1<=len(keys)<=16 or any(type(k) is not str or not k.strip() or len(k)>128 for k in keys) or len(set(keys))!=len(keys): return _error(i,-32602,'Invalid keys')
        from ctxvyr_adaptive.atomic import checked
        try:
            out=self.lookup(tuple(keys))
            if type(out) is not dict or out.get('action_authorized') is not False: raise ValueError('invalid envelope')
            if out.get('status')=='accepted' and set(out)=={'status','response','action_authorized'}:
                checked(out['response'],keys)
                return _result(i,_tool_result(out))
            if out.get('status')=='unavailable' and set(out)=={'status','response','action_authorized','reason'} and out['response'] is None and out['reason'] in ('scope','plan','prepare','budget','execution','group_verification','full_verification'):
                return _result(i,_tool_result(out,True))
        except Exception: pass
        return _result(i,_tool_result(dict(status='unavailable',response=None,action_authorized=False,reason='execution'),True))
