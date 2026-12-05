import hashlib, importlib.metadata, pathlib, sys, tempfile, zipfile, json, threading
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aco
from aco.journal import Journal
from abstention import canon
from host_sdk import ReadOnlyClient
sha = lambda b: hashlib.sha256(b).hexdigest()
wheel = pathlib.Path(sys.argv[1])
assert sha(wheel.read_bytes()) == '0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419'
assert importlib.metadata.version('ctxvyr') == '0.1.0a7'
root = pathlib.Path(aco.__file__).resolve().parent.parent
with zipfile.ZipFile(wheel) as z:
    files = {n for n in z.namelist() if n.startswith('aco/') and n.endswith('.py')}
    assert len(files) == 47 and files == {p.relative_to(root).as_posix() for p in (root/'aco').rglob('*.py')}
    assert all((root/n).read_bytes() == z.read(n) for n in files)
AT='2026-02-01T00:00:00.000000Z'; NOW='2026-02-10T00:00:00.000000Z'
def e(k,n):
    return dict(id=f'{k}-{n}',key=k,kind='constraint',version=n,at=AT,source='r9-synthetic',value=n,supersedes=f'{k}-{n-1}' if n>1 else None,expires=None,evidence=[])
def expected(*keys,n=1):
    return {'results':[dict(key=k,status='available',value=n) for k in keys],'action_authorized':False}
def rejected(r):
    return r['status']=='rejected' and r['response'] is None and r['action_authorized'] is False
checks=[]
def check(name,ok):
    checks.append(name); assert ok,name
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td); a=p/'a'; b=p/'b'
    for folder in (a,b):
        with Journal(folder,'one') as j: j.commit('initial',[e('x',1),e('y',1)])
    with Journal(a,'two') as j: j.commit('initial',[e('x',1),e('y',1)])
    c=ReadOnlyClient(a,'one'); keys=['x']; h,prepared=c.prepare(NOW,keys)
    keys.append('y')
    check('context excludes host pin',set(prepared)=={'status','context','action_authorized'})
    check('original scope retained',h.keys==('x',))
    check('correct response accepted',c.verify(h,canon(expected('x')))['response']==expected('x'))
    check('scope widening rejected',rejected(c.verify(h,canon(expected('x','y')))))
    check('scope substitution rejected',rejected(c.verify(h,canon(expected('y')))))
    check('other root rejected',rejected(ReadOnlyClient(b,'one').verify(h,canon(expected('x')))))
    check('other project rejected',rejected(ReadOnlyClient(a,'two').verify(h,canon(expected('x')))))
    check('dictionary handle rejected',rejected(c.verify({'keys':['x']},canon(expected('x')))))
    check('invalid keys refused',c.prepare(NOW,['x','x'])[0] is None)
    check('action flag rejected',rejected(c.verify(h,canon(dict(expected('x'),action_authorized=True)))))
    # Concurrent activity with independent SQLite connections, bounded and no retry.
    ready=threading.Barrier(2,timeout=5); done=threading.Event(); errors=[]; observations=[]
    def writer():
        try:
            with Journal(a,'one') as j:
                ready.wait()
                for n in range(2,14): j.commit(f'cp-{n}',[e('x',n),e('y',n)])
        except BaseException as exc: errors.append(repr(exc))
        finally: done.set()
    t=threading.Thread(target=writer);t.start();ready.wait()
    for _ in range(24):
        r=c.direct(NOW,['x','y']); observations.append(r)
        if r['status']=='accepted':
            rows=r['response']['results']; assert len(rows)==2 and rows[0]['value']==rows[1]['value'] and r['action_authorized'] is False
        else: assert rejected(r)
    t.join(10)
    check('writer completed',not t.is_alive() and done.is_set() and not errors)
    check('all concurrent reads coherent or rejected',len(observations)==24)
    check('new batch visible',c.direct(NOW,['x','y'])['response']==expected('x','y',n=13))
    check('stale handle rejected even with current value',rejected(c.verify(h,canon(expected('x',n=13)))))
    before={str(f):sha(f.read_bytes()) for f in p.rglob('*.sqlite3')}
    h2,_=c.prepare(NOW,['x','y'])
    check('fresh handle accepted',c.verify(h2,canon(expected('x','y',n=13)))['response']==expected('x','y',n=13))
    check('read-only bytes unchanged',before=={str(f):sha(f.read_bytes()) for f in p.rglob('*.sqlite3')})
    print(json.dumps(dict(checks=checks,passed=len(checks),concurrent_reads=len(observations),accepted=sum(r['status']=='accepted' for r in observations),rejected=sum(rejected(r) for r in observations),writer_commits=12,verified_sources=len(files),model_calls=0),indent=2))
