"""Trusted local stdio client example; not a third-party MCP certification."""
import argparse
import json
import os
import subprocess
from pathlib import Path

VERSION = '2025-06-18'
TOOLS = {'describe', 'lookup', 'audit', 'inspect'}


def server_config(executable, root, project, epoch, as_of):
    exe, source = Path(executable), Path(root)
    if not exe.is_absolute() or not source.is_absolute():
        raise ValueError('absolute executable and root required')
    if any(type(s) is not str or not s.strip() for s in (project, epoch, as_of)):
        raise ValueError('explicit source identity required')
    return dict(command=str(exe), args=['mcp', '--root', str(source), '--project', project,
        '--source-epoch', epoch, '--as-of', as_of])


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON member')
        result[key] = value
    return result


def bad_constant(value):
    raise ValueError('nonfinite JSON constant')


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)


def frames(keys):
    if type(keys) is not list or not 1 <= len(keys) <= 32 or any(
            type(k) is not str or not k.strip() for k in keys) or len(set(keys)) != len(keys):
        raise ValueError('one to 32 distinct exact keys required')
    def request(ident, method, params):
        return dict(jsonrpc='2.0', id=ident, method=method, params=params)
    return [request(1, 'initialize', dict(protocolVersion=VERSION, capabilities={},
                 clientInfo=dict(name='aco-local-example', version='1'))),
            dict(jsonrpc='2.0', method='notifications/initialized'),
            request(2, 'tools/list', {}),
            request(3, 'tools/call', dict(name='describe', arguments={})),
            request(4, 'tools/call', dict(name='lookup', arguments=dict(keys=keys))),
            request(5, 'tools/call', dict(name='audit', arguments={})),
            request(6, 'tools/call', dict(name='inspect', arguments={}))]


def checked_replies(raw, project, as_of):
    lines = raw.splitlines()
    if len(lines) != 6 or any(len(line) >= 262144 for line in lines):
        raise ValueError('missing or oversized reply')
    results = []
    for ident, line in enumerate(lines, 1):
        reply = decode(line)
        if (type(reply) is not dict or reply.get('jsonrpc') != '2.0' or
                type(reply.get('id')) is not int or reply['id'] != ident or
                'error' in reply or type(reply.get('result')) is not dict):
            raise ValueError('invalid or failed reply')
        results.append(reply['result'])
    if results[0].get('protocolVersion') != VERSION:
        raise ValueError('unsupported protocol')
    tools = results[1].get('tools')
    if type(tools) is not list or len(tools) != 4 or {t['name'] for t in tools} != TOOLS:
        raise ValueError('unexpected tools')
    reports = {}
    for name, result in zip(('describe','lookup','audit','inspect'), results[2:]):
        content = result.get('content')
        if (result.get('isError') is not False or type(content) is not list or len(content) != 1
                or content[0].get('type') != 'text'):
            raise ValueError('cognitive read refused')
        data = decode(content[0]['text'])
        if (type(data) is not dict or data.get('project') != project or data.get('as_of') != as_of
                or 'checkpoint' not in data or type(data.get('cursor')) is not int
                or data.get('action_authorized') is not False or data.get('truth_verified', False) is not False):
            raise ValueError('unexpected source or advisory flags')
        reports[name] = data
    pin = reports['describe']
    if any((v['checkpoint'], v['cursor']) != (pin['checkpoint'],pin['cursor']) for v in reports.values()):
        raise ValueError('mixed checkpoint replies')
    if not pin.get('resume_token') or reports['inspect'].get('resume_token') != pin['resume_token']:
        raise ValueError('mixed session replies')
    return reports


def run(executable, root, project, epoch, as_of, keys):
    config = server_config(executable, root, project, epoch, as_of)
    payload = ''.join(json.dumps(f, ensure_ascii=True, separators=(',', ':'))+'\n' for f in frames(keys)).encode('ascii')
    if any(len(line)+1 > 16384 for line in payload.splitlines()):
        raise ValueError('request exceeds wire limit')
    env = dict(os.environ); env.pop('PYTHONPATH', None); env.pop('PYTHONHOME', None)
    result = subprocess.run([config['command'], *config['args']], input=payload,
        capture_output=True, cwd=root, env=env, timeout=15)
    if result.returncode or result.stderr:
        raise ValueError('local server failed')
    return checked_replies(result.stdout, project, as_of)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('executable','root','project','epoch','as-of'):
        p.add_argument('--'+name, required=True)
    p.add_argument('--config-only', action='store_true')
    p.add_argument('--key', action='append', default=[])
    a = p.parse_args()
    args = (a.executable,a.root,a.project,a.epoch,a.as_of)
    result = ({'mcpServers': {'aco': server_config(*args)}} if a.config_only else run(*args,a.key))
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
