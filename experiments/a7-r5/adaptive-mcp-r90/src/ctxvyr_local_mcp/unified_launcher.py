"""R86 candidate: one host-pinned entrypoint, direct by default, explicit AI replay.
No natural-language routing, automatic fallback, or client-selected mode.
"""
import argparse
import json
import pathlib
import re
import sys
from datetime import datetime
from aco.mcp_stdio import _unique, _bad_constant


def config(path):
    with path.open('rb') as f:
        raw = f.read(8193)
    if len(raw) > 8192:
        raise ValueError('oversize config')
    c = json.loads(raw.decode('utf8'), object_pairs_hook=_unique, parse_constant=_bad_constant)
    if type(c) is not dict or any(type(v) is not str or not v for v in c.values()):
        raise ValueError('invalid config')
    mode = c.pop('mode', 'auto')
    if mode not in ('auto', 'direct', 'ai'):
        raise ValueError('invalid mode')
    selected = 'ai' if mode == 'ai' else 'direct'
    paths = ('root', 'runtime', 'model') if selected == 'ai' else ('root',)
    if set(c) != set(paths) | {'project', 'as_of'}:
        raise ValueError('invalid config fields')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', c['project']):
        raise ValueError('invalid project')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z', c['as_of']):
        raise ValueError('invalid as_of')
    datetime.strptime(c['as_of'], '%Y-%m-%dT%H:%M:%S.%fZ')
    for key in paths:
        p = pathlib.Path(c[key])
        if not p.is_absolute():
            raise ValueError('absolute paths required')
        p = p.resolve(strict=True)
        if not (p.is_file() if key == 'model' else p.is_dir()):
            raise ValueError('invalid path')
        c[key] = p
    return selected, c


def dispatch(selected, c):
    if selected == 'direct':
        from .direct_launcher import serve
    elif selected == 'ai':
        from .launcher import serve
    else:
        raise ValueError('invalid selected mode')
    # No cross-mode fallback even after an unavailable response or exception.
    return serve(c)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True, type=pathlib.Path)
    args = p.parse_args()
    try:
        dispatch(*config(args.config))
    except Exception:
        print('CTXVYR unified launcher admission or transport failed', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
