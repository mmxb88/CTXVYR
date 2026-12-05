"""R51 deterministic integration runner. Requires an authenticated local a7 wheel."""
import hashlib
import importlib.metadata
import json
import tempfile
import zipfile
from pathlib import Path

WHEEL_SHA = '0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def admit(wheel, installed_root, version):
    if digest(Path(wheel)) != WHEEL_SHA or version != '0.1.0a7':
        raise ValueError('unadmitted wheel/version')
    with zipfile.ZipFile(wheel) as z:
        names = [n for n in z.namelist() if n.startswith('aco/') and n.endswith('.py')]
        if len(names) != 47 or len(set(names)) != 47:
            raise ValueError('unexpected wheel source inventory')
        root = Path(installed_root)
        actual = {p.relative_to(root).as_posix() for p in (root/'aco').rglob('*.py')}
        if set(names) != actual or any((root/n).read_bytes() != z.read(n) for n in names):
            raise ValueError('installed source mismatch')
    return len(names)


def run_one(case, plan, journal, client, flatten):
    with tempfile.TemporaryDirectory(prefix='ctxvyr-r51-') as tmp:
        root = Path(tmp)
        spec = plan(case)
        for project, events in spec['projects'].items():
            with journal(root, project) as j:
                for event in events:
                    j.commit('fixture-'+event['id'], [event])
        def snapshot():
            return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob('*.sqlite3')}
        before = snapshot()
        if len(before) != len(spec['projects']):
            raise ValueError('unexpected journal inventory')
        if spec['permitted']:
            reply = client(root, spec['project']).direct(spec['as_of'], spec['keys'])
            result = flatten(reply, case['key'])
            stage = 'engine_lookup'
        else:
            result = dict(status='unsupported', value=None, action_authorized=False)
            stage = 'host_permission_refusal'
        if snapshot() != before:
            raise ValueError('journal mutated during read-only stage')
        return dict(id=case['id'], stage=stage, **result)


def run(wheel):
    import aco
    from aco.journal import Journal
    from host_sdk import ReadOnlyClient
    from corpus import build
    from fixture_adapter import fixture_plan, flatten_response
    count = admit(wheel, Path(aco.__file__).resolve().parent.parent, importlib.metadata.version('ctxvyr'))
    cases, truth = build()
    if len(cases) != 300 or len({c['id'] for c in cases}) != 300 or [c['id'] for c in cases] != [t['id'] for t in truth]:
        raise ValueError('unexpected reference inventory')
    stages = {'engine_lookup': 0, 'host_permission_refusal': 0}
    for case, expected in zip(cases, truth):
        observed = run_one(case, fixture_plan, Journal, ReadOnlyClient, flatten_response)
        if observed['action_authorized'] is not False or any(observed[k] != expected[k] for k in ('status','value')):
            raise ValueError('divergence: '+case['id'])
        stages[observed['stage']] += 1
    return dict(status='completed', cases=len(cases), verified_sources=count, stages=stages, model_calls=0)


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        sys.exit('usage: PYTHONPATH=.. python integration.py AUTHENTIC_A7_WHEEL')
    print(json.dumps(run(sys.argv[1]), sort_keys=True))
