"""Experimental MCP stdio subset for exact, host-allowlisted CTXVYR lookups."""
import json
import sys
from ctxvyr_router import ReadOnlyClient
from ctxvyr_router.abstention import parse

VERSION = '2025-06-18'
LIMIT = 65536


def serve(client, as_of, allowed, reader, writer):
    if not allowed or len(allowed) > 16 or any(type(k) is not str or not k.strip() for k in allowed):
        raise ValueError('invalid host allowlist')
    allowed = frozenset(allowed)
    phase = 'new'
    tool = {'name': 'ctxvyr_lookup', 'description': 'Read exact allowed knowledge keys; no action authorization.',
            'inputSchema': {'type': 'object', 'properties': {'keys': {'type': 'array', 'items': {'type': 'string', 'enum': sorted(allowed)}, 'minItems': 1, 'maxItems': len(allowed), 'uniqueItems': True}}, 'required': ['keys'], 'additionalProperties': False},
            'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False}}
    for _ in range(64):
        raw = reader.readline(LIMIT + 1)
        if not raw or len(raw) > LIMIT or not raw.endswith(b'\n'):
            return
        ident = None
        def error(code, msg):
            return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': code, 'message': msg}}
        def result(value):
            return {'jsonrpc': '2.0', 'id': ident, 'result': value}
        try:
            obj = parse(raw.decode('utf-8'))
            if type(obj) is not dict or set(obj) - {'jsonrpc','id','method','params'} or obj.get('jsonrpc') != '2.0' or type(obj.get('method')) is not str:
                raise ValueError('invalid request')
            method = obj['method']; params = obj.get('params', {})
            if 'id' not in obj:
                if method == 'notifications/initialized' and phase == 'initializing' and params == {}:
                    phase = 'ready'
                continue
            rid = obj['id']
            if not ((type(rid) is int and abs(rid) <= 2**53-1) or (type(rid) is str and 0 < len(rid) <= 64)):
                raise ValueError('invalid id')
            ident = rid
            if type(params) is not dict:
                reply = error(-32602, 'Invalid params')
            elif method == 'initialize' and phase == 'new':
                info = params.get('clientInfo')
                if set(params) != {'protocolVersion','capabilities','clientInfo'} or type(params.get('protocolVersion')) is not str or type(params.get('capabilities')) is not dict or type(info) is not dict or any(type(info.get(k)) is not str or not info[k] for k in ('name','version')):
                    reply = error(-32602, 'Invalid initialization')
                else:
                    phase = 'initializing'
                    reply = result({'protocolVersion': VERSION, 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'ctxvyr-pilot', 'version': '0.1.0a1'}})
            elif method == 'ping' and params == {}:
                reply = result({})
            elif phase != 'ready':
                reply = error(-32002, 'Not initialized')
            elif method == 'tools/list' and params == {}:
                reply = result({'tools': [tool]})
            elif method == 'tools/call':
                args = params.get('arguments')
                keys = args.get('keys') if type(args) is dict else None
                if set(params) != {'name','arguments'} or params['name'] != 'ctxvyr_lookup' or type(args) is not dict or set(args) != {'keys'} or type(keys) is not list or not 0 < len(keys) <= len(allowed) or any(type(k) is not str or k not in allowed for k in keys) or len(set(keys)) != len(keys):
                    reply = error(-32602, 'Lookup refused')
                else:
                    out = client.direct(as_of, keys)
                    accepted = out['status'] == 'accepted' and out['action_authorized'] is False
                    # Never export internal handles, filesystem paths or journal pins.
                    value = out['response'] if accepted else {'error': 'lookup_refused', 'action_authorized': False}
                    reply = result({'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=True, allow_nan=False)}], 'isError': not accepted})
            else:
                reply = error(-32601, 'Method not found')
        except (ValueError, UnicodeError, RecursionError, TypeError, KeyError):
            reply = error(-32600, 'Invalid request')
        data = json.dumps(reply, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii') + b'\n'
        if len(data) > LIMIT:
            return
        writer.write(data)
        writer.flush()


if __name__ == '__main__':
    # All CLI arguments are trusted host configuration, never supplied by model messages.
    root, project, as_of, *allowed = sys.argv[1:]
    serve(ReadOnlyClient(root, project), as_of, allowed, sys.stdin.buffer, sys.stdout.buffer)
