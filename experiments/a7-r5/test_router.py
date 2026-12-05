import hashlib, importlib.metadata, pathlib, sys, tempfile, zipfile, json
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aco
from aco.journal import Journal
from abstention import canon
from router import route

sha = lambda b: hashlib.sha256(b).hexdigest()
wheel = pathlib.Path(sys.argv[1])
assert sha(wheel.read_bytes()) == '0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419'
assert importlib.metadata.version('ctxvyr') == '0.1.0a7'
root = pathlib.Path(aco.__file__).resolve().parent.parent
with zipfile.ZipFile(wheel) as z:
    files = {n for n in z.namelist() if n.startswith('aco/') and n.endswith('.py')}
    assert len(files) == 47 and files == {p.relative_to(root).as_posix() for p in (root/'aco').rglob('*.py')}
    assert all((root/n).read_bytes() == z.read(n) for n in files)
AT = '2026-02-01T00:00:00.000000Z'
NOW = '2026-02-10T00:00:00.000000Z'
def event(i, k, v, version=1, prior=None, expires=None):
    return dict(id=i, key=k, kind='constraint', version=version, at=AT, source='r8-synthetic', value=v, supersedes=prior, expires=expires, evidence=[])
def row(k, status, value=None):
    return dict(key=k, status=status, value=value)
checks = []
def check(name, good):
    checks.append({'name': name, 'pass': bool(good)})
    assert good, name
with tempfile.TemporaryDirectory() as td:
    p = pathlib.Path(td)
    with Journal(p, 'one') as j: j.commit('initial', [event('e1','color','cyan'),event('e2','lease','valid',expires=NOW)])
    with Journal(p, 'two') as j: j.commit('initial', [event('e3','secret','other')])
    def hashes(): return {f.name:sha(f.read_bytes()) for f in p.glob('*.sqlite3')}
    def call(keys, mode='direct', **kw): return route(p,'one',NOW,keys,mode,**kw)
    def denied(r): return r['status']=='rejected' and r['response'] is None and r['context'] is None and r['action_authorized'] is False
    initial=hashes()
    direct=call(['color','lease','secret'])
    expected={'results':[row('color','available','cyan'),row('lease','expired'),row('secret','missing')], 'action_authorized':False}
    check('direct multi-key',direct['status']=='accepted' and direct['response']==expected)
    prep=call(['color','lease','secret'],'prepare')
    check('prepare no answer',prep['status']=='prepared' and prep['response'] is None and prep['context']==expected)
    token=prep['resume_token']
    check('same pin candidate accepted',call(['color','lease','secret'],'verify',candidate=canon(expected),resume_token=token)['response']==expected)
    check('incorrect value rejected',denied(call(['color','lease','secret'],'verify',candidate=canon({'results':[row('color','available','red')], 'action_authorized':False}),resume_token=token)))
    check('authorization rejected',denied(call(['color','lease','secret'],'verify',candidate=canon(dict(expected,action_authorized=True)),resume_token=token)))
    check('duplicate JSON rejected',denied(call(['color'],'verify',candidate='{"results":[],"results":[],"action_authorized":false}',resume_token=token)))
    check('unknown mode rejected',denied(call(['color'],'interpret')))
    check('duplicate keys rejected',denied(call(['color','color'])))
    check('empty keys rejected',denied(call([])))
    check('missing pin rejected',denied(call(['color'],'verify',candidate='{}')))
    check('unrequested candidate rejected',denied(call(['color'],candidate='{}')))
    check('missing project rejected',denied(route(p,'missing',NOW,['color'],'direct')))
    check('other project token rejected',denied(route(p,'two',NOW,['secret'],'verify',candidate='{}',resume_token=token)))
    check('different observation time rejected',denied(route(p,'one',AT,['color'],'verify',candidate='{}',resume_token=token)))
    check('read-only bytes unchanged',hashes()==initial)
    with Journal(p,'one') as j: j.commit('revision',[event('e4','color','navy',2,'e1')])
    after=hashes()
    check('old pin rejected after revision',denied(call(['color','lease','secret'],'verify',candidate=canon(expected),resume_token=token)))
    check('new read observes revision',call(['color'])['response']=={'results':[row('color','available','navy')],'action_authorized':False})
    check('post-revision read-only bytes unchanged',hashes()==after)
print(json.dumps({'tests':len(checks),'passed':sum(c['pass'] for c in checks),'runtime_sources_verified':len(files),'model_calls':0,'checks':checks},indent=2))
