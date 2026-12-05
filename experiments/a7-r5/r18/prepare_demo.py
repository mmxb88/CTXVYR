"""Create a synthetic CTXVYR demo and local MCP configuration snippets; no agent is launched."""
import argparse
import json
from pathlib import Path
import sys
from aco.journal import Journal

AT = '2026-02-01T00:00:00.000000Z'
AS_OF = '2026-02-10T00:00:00.000000Z'
KEYS = ['region', 'lease', 'missing']


def event(i, key, value, version=1, prior=None, expires=None):
    return dict(id=i, key=key, kind='constraint', version=version, at=AT,
                source='r18-synthetic', value=value, supersedes=prior,
                expires=expires, evidence=[])


def prepare(destination, bridge):
    bridge = Path(bridge).resolve(strict=True)
    if not bridge.is_file() or bridge.name != 'bridge.py':
        raise ValueError('provide the verified R12 bridge.py')
    destination = Path(destination).absolute()
    # Never overwrite an existing directory or journal, including a symlink.
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    root = destination / 'journals'
    with Journal(root, 'demo') as j:
        j.commit('initial', [event('e1', 'region', 'Canada'),
                            event('e2', 'lease', 'old', expires=AS_OF)])
        j.commit('revision', [event('e3', 'region', 'Quebec', 2, 'e1')])
    with Journal(root, 'other') as j:
        j.commit('initial', [event('e4', 'missing', 'foreign')])
    server = {'type': 'stdio', 'command': str(Path(sys.executable).absolute()),
              'args': ['-I', '-B', str(bridge), str(root), 'demo', AS_OF, *KEYS]}
    snippets = {'mcp.vscode.example.json': {'servers': {'ctxvyr_demo': server}},
                'mcp.copilot.example.json': {'mcpServers': {'ctxvyr_demo': server}}}
    for name, value in snippets.items():
        with (destination / name).open('x', encoding='utf-8') as f:
            json.dump(value, f, indent=2)
            f.write('\n')
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('bridge', type=Path)
    args = parser.parse_args()
    print(prepare(args.destination, args.bridge))
