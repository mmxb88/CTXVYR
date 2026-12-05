"""Validate a disposable CTXVYR demo via local stdio, without the official SDK."""
import argparse, json, pathlib, subprocess, sys


def check(directory):
    directory = pathlib.Path(directory).resolve(strict=True)
    expected = json.loads((directory/'expected.json').read_text(encoding='utf8'))
    keys = [r['key'] for r in expected['response']['results']]
    def frame(i, method, params=None):
        obj = dict(jsonrpc='2.0', method=method)
        if i is not None: obj['id'] = i
        if params is not None: obj['params'] = params
        return json.dumps(obj)+'\n'
    wire = ''.join([frame(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='r95-demo',version='1'))),frame(None,'notifications/initialized'),frame(2,'tools/list'),frame(3,'tools/call',dict(name='adaptive_lookup',arguments=dict(keys=keys)))])
    # Use this interpreter and fixed module, not executable paths from a profile.
    p = subprocess.run([sys.executable,'-B','-m','ctxvyr_local_mcp','--config',str(directory/'config.json')],input=wire,text=True,encoding='utf8',capture_output=True,timeout=10)
    if p.returncode or len(p.stdout)>24576:
        raise ValueError('server failed or oversized output')
    replies=[json.loads(line) for line in p.stdout.splitlines()]
    if [r.get('id') for r in replies]!=[1,2,3] or replies[0]['result']['protocolVersion']!='2025-06-18' or [t['name'] for t in replies[1]['result']['tools']]!=['adaptive_lookup']:
        raise ValueError('unexpected protocol or tools')
    result=json.loads(replies[2]['result']['content'][0]['text'])
    if result!=expected or result.get('status')!='accepted' or result.get('action_authorized') is not False:
        raise ValueError('demo result mismatch')
    return dict(protocol='2025-06-18',rows=len(keys),exact=True,client='raw local stdio (not official SDK)')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('directory',type=pathlib.Path);a=p.parse_args()
    try:
        print(json.dumps(check(a.directory)))
    except (OSError,ValueError,KeyError,TypeError,IndexError,subprocess.TimeoutExpired):
        p.exit(2,'Demo verification failed\n')
