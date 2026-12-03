import os, sys, sqlite3, unittest, importlib, pathlib, inspect
root=pathlib.Path.cwd(); sys.path.insert(0,str(root)); exe=os.environ.get('ACO_INSTALLED_CLI','')
from tests import test_journal
import ast
source=ast.parse(inspect.getsource(test_journal)); child=next(x.value.value for x in ast.walk(source) if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='child' for t in x.targets) and isinstance(x.value,ast.Constant))
def allowed(argv):
    if not isinstance(argv,(tuple,list)) or not argv: return False
    a=list(argv)
    if a[0]==exe: return len(a)>1 and a[1] in ('mcp','config','--version')
    if a[:4]==[sys.executable,'-B','-c',child] and len(a)==5: return True
    return a[:4]==[sys.executable,'-B','-m','tests.test_crash_recovery'] and len(a)==7 and a[5] in ('journal','index','projection') and a[6] in ('before','after')
def audit(name,args):
    if name in ('subprocess.Popen','os.posix_spawn') and allowed(args[1]): return
    if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')): raise RuntimeError('external operation blocked: '+name)
sys.addaudithook(audit)
print('Python',sys.version,'SQLite',sqlite3.sqlite_version,flush=True)
suite=unittest.TestSuite(); seen=set()
for p in sorted((root/'tests').glob('test_*.py')):
    if p.stem in {'test_packaging','test_config_cli','test_a3_release','test_a4_release','test_a5_release','test_distribution_bundle','test_portability','test_mcp_integration_example'}:
        print('separate installed/historical suite:',p.stem,flush=True); continue
    m=importlib.import_module('tests.'+p.stem)
    for cls in vars(m).values():
        if isinstance(cls,type) and issubclass(cls,unittest.TestCase) and cls.__module__==m.__name__:
            for t in unittest.defaultTestLoader.loadTestsFromTestCase(cls):
                if t.id() not in seen: suite.addTest(t); seen.add(t.id())
print('unique tests',suite.countTestCases(),flush=True)
r=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not r.wasSuccessful())
