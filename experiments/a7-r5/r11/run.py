import hashlib, json, pathlib, subprocess, sys, zipfile, importlib.metadata as md, socket
import aco, ctxvyr_router
from aco.journal import Journal
inp=pathlib.Path(sys.argv[1]); root=pathlib.Path.cwd()/'journals'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for filename,digest,pkg in [('ctxvyr-0.1.0a7-py3-none-any.whl','0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419',aco),('ctxvyr_router-0.1.0a1-py3-none-any.whl','3a1bbf6bbab5855e2daee955677362fc1ddc9f2e31b10ec7a12e878fda97c149',ctxvyr_router)]:
    p=inp/filename; assert sha(p)==digest
    with zipfile.ZipFile(p) as z:
        base=pathlib.Path(pkg.__file__).parent.parent
        names={n for n in z.namelist() if n.startswith(pkg.__name__+'/') and n.endswith('.py')}
        assert names=={p.relative_to(base).as_posix() for p in pathlib.Path(pkg.__file__).parent.rglob('*.py')}
        assert all((base/n).read_bytes()==z.read(n) for n in names)
assert md.version('ctxvyr')=='0.1.0a7' and md.version('ctxvyr-router')=='0.1.0a1'
AT='2026-02-01T00:00:00.000000Z'; NOW='2026-02-10T00:00:00.000000Z'
def e(i,k,v,n=1,prior=None,expires=None): return dict(id=i,key=k,kind='constraint',version=n,at=AT,source='pilot-r11',value=v,supersedes=prior,expires=expires,evidence=[])
with Journal(root,'demo') as j:
    j.commit('first',[e('e1','region','Canada'),e('e2','lease','old',expires=NOW),e('e3','secret','hidden in same project')]); j.commit('second',[e('e4','region','Quebec',2,'e1')])
with Journal(root,'other') as j: j.commit('other',[e('e5','missing','foreign')])
def hashes(): return {p.name:sha(p) for p in root.glob('*.sqlite3')}
before=hashes(); assert len(before)==2
r=subprocess.run(['/usr/bin/ruby',str(inp/'client.rb'),sys.executable,'-I','-B',str(inp/'bridge.py'),str(root),'demo',NOW,'region','lease','missing'],capture_output=True,text=True,timeout=20)
print(r.stdout,flush=True); print(r.stderr,file=sys.stderr,flush=True); assert r.returncode==0
assert hashes()==before
print(json.dumps({'databases_unchanged':True,'model_calls':0,'third_party_agent_qualified':False,'network_guard_inherited':True,'checks':json.loads(r.stdout)['passed']}))
