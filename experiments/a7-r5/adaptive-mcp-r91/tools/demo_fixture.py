"""Create a new isolated synthetic CTXVYR demo. Never use an existing directory."""
import argparse
import json
from pathlib import Path
from aco.journal import Journal
from agent_config import host_config
import sys

NOW = '2026-02-10T00:00:00.000000Z'
VALUES = {'language': 'français', 'region': 'Québec', 'text': '東京 — مرحبا', 'expired': 'old'}
KEYS = ['language', 'region', 'text', 'expired', 'missing']


def write(root, key, value):
    with Journal(root, 'demo') as j:
        j.commit('demo-'+key, [dict(id=key+'-1', key=key, kind='constraint', version=1,
            at='2026-02-01T00:00:00.000000Z', source='r91-demo-synthetic', value=value,
            supersedes=None, expires='2026-02-02T00:00:00.000000Z' if key == 'expired' else '2026-03-01T00:00:00.000000Z', evidence=[])])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    a = p.parse_args()
    target = a.directory.absolute()
    try:
        target.mkdir(exist_ok=False)
    except OSError:
        p.exit(2, 'Demo requires a new directory\n')
    journals = target/'journals'; journals.mkdir()
    for key, value in VALUES.items():
        write(journals, key, value)
    config = target/'config.json'
    config.write_text(json.dumps(dict(mode='auto', root=str(journals), project='demo', as_of=NOW), indent=2)+'\n')
    expected = dict(status='accepted', response=dict(results=[dict(key=k, status='expired' if k=='expired' else 'missing' if k=='missing' else 'available', value=None if k in ('expired','missing') else VALUES[k]) for k in KEYS], action_authorized=False), action_authorized=False)
    (target/'expected.json').write_text(json.dumps(expected, ensure_ascii=False, indent=2)+'\n')
    (target/'agent-profile.json').write_text(json.dumps(host_config(sys.executable, config), indent=2)+'\n')
    print(json.dumps({'synthetic': True, 'directory': str(target), 'keys': KEYS}))


if __name__ == '__main__':
    main()
