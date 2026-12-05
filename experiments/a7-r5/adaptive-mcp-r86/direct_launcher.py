"""R85 experimental deterministic MCP retrieval; no model or tokenizer."""
import argparse
import copy
import json
import pathlib
import re
import sys
from datetime import datetime
from aco.mcp_stdio import WireCaps, _unique, _bad_constant
from ctxvyr_router.host_sdk import ReadOnlyClient
from ctxvyr_adaptive.atomic import checked
from ctxvyr_adaptive import BudgetExceeded
from ctxvyr_adaptive_mcp import DisconnectSafeStdio, CancellableSupervisor, PeerWatch


def config(path):
    with path.open('rb') as f:
        raw = f.read(8193)
    if len(raw) > 8192:
        raise ValueError('oversize config')
    c = json.loads(raw.decode('utf8'), object_pairs_hook=_unique, parse_constant=_bad_constant)
    if type(c) is not dict or set(c) != {'root', 'project', 'as_of'} or any(type(v) is not str or not v for v in c.values()):
        raise ValueError('invalid config')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', c['project']):
        raise ValueError('invalid project')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z', c['as_of']):
        raise ValueError('invalid as_of')
    datetime.strptime(c['as_of'], '%Y-%m-%dT%H:%M:%S.%fZ')
    root = pathlib.Path(c['root'])
    if not root.is_absolute() or not root.resolve(strict=True).is_dir():
        raise ValueError('invalid root')
    c['root'] = root.resolve(strict=True)
    return c


def retrieve_direct(client, as_of, keys, check):
    def deny(reason):
        return dict(status='unavailable', response=None, action_authorized=False, reason=reason)
    try:
        keys = tuple(keys)
        if not 1 <= len(keys) <= 16 or any(type(k) is not str or not k.strip() or len(k) > 128 for k in keys) or len(set(keys)) != len(keys):
            return deny('scope')
        check()
        handle, prepared = client.prepare(as_of, list(keys))
        if handle is None or prepared['status'] != 'prepared' or prepared['action_authorized'] is not False:
            return deny('prepare')
        candidate = copy.deepcopy(checked(prepared['context'], keys))
        encoded = json.dumps(candidate, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
        encoded.encode('utf8', errors='strict')
        check()
        verified = client.verify(handle, encoded)
        if verified['status'] != 'accepted' or verified['action_authorized'] is not False or verified['response'] != candidate:
            return deny('full_verification')
        check()
        return dict(status='accepted', response=candidate, action_authorized=False)
    except BudgetExceeded:
        return deny('budget')
    except Exception:
        return deny('execution')


def serve(c):
    client = ReadOnlyClient(c['root'], c['project'])
    def lookup(keys):
        supervisor = CancellableSupervisor(24, 25, 1, PeerWatch(sys.stdout.fileno()))
        return retrieve_direct(client, c['as_of'], keys, supervisor.check)
    server = DisconnectSafeStdio(lookup, WireCaps(8192, 8192, 32))
    server.tool['description'] = 'Read-only deterministic retrieval, verified against the journal; no model or action authorization.'
    server.serve(sys.stdin.buffer, sys.stdout.buffer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=pathlib.Path)
    args = parser.parse_args()
    try:
        serve(config(args.config))
    except Exception:
        print('CTXVYR direct launcher admission or transport failed', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
