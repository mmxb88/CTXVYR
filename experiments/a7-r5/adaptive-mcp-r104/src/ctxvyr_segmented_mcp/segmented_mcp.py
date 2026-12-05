"""R103 experimental host-pinned frozen segmented snapshot over local MCP."""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime
from aco.mcp_stdio import WireCaps, _unique, _bad_constant
from ctxvyr_adaptive_mcp import CancellableSupervisor
from ctxvyr_local_mcp.protocol_cancel import CancelStdio
from .four_worker_snapshot import FourWorkerSnapshot


def config(path):
    with path.open('rb') as f:
        raw = f.read(8193)
    if len(raw) > 8192:
        raise ValueError('oversize config')
    c = json.loads(raw.decode('utf8'), object_pairs_hook=_unique, parse_constant=_bad_constant)
    if type(c) is not dict or set(c) != {'root', 'project', 'as_of', 'manifest_sha256'} or any(type(v) is not str or not v for v in c.values()):
        raise ValueError('invalid config')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', c['project']) or not re.fullmatch(r'[0-9a-f]{64}', c['manifest_sha256']):
        raise ValueError('invalid project or pin')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z', c['as_of']):
        raise ValueError('invalid reference time')
    datetime.strptime(c['as_of'], '%Y-%m-%dT%H:%M:%S.%fZ')
    root = Path(c['root'])
    if not root.is_absolute() or not root.resolve(strict=True).is_dir():
        raise ValueError('invalid root')
    c['root'] = root.resolve(strict=True)
    return c


def serve(c):
    snapshot = FourWorkerSnapshot(c['root'], c['project'], c['manifest_sha256'])
    def lookup(keys):
        supervisor = CancellableSupervisor(24, 25, 1, server)
        return snapshot.lookup(c['as_of'], list(keys), supervisor.check)
    server = CancelStdio(lookup, WireCaps(8192, 8192, 32))
    server.tool['description'] = 'Read-only retrieval from a host-pinned frozen segmented constraint snapshot; no model or action authorization.'
    server.serve(sys.stdin.buffer, sys.stdout.buffer)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True, type=Path)
    args = p.parse_args()
    try:
        serve(config(args.config))
    except Exception:
        print('CTXVYR segmented snapshot admission or transport failed', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
