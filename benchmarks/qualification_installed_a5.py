import os,sys,unittest,sqlite3
from pathlib import Path
import aco
assert Path(aco.__file__).is_relative_to(Path(sys.prefix))
print('installed',aco.__file__,'Python',sys.version,'SQLite',sqlite3.sqlite_version,flush=True)
exes={os.environ['ACO_INSTALLED_CLI'],os.environ['ACO_RELEASE_A4_CLI']}
def audit(name,args):
    if name=='subprocess.Popen':
        a=args[1]
        if a[0] in exes and a[1] in ('mcp','config','--version'): return
        if a[:4]==[sys.executable,'-B','-m','aco.cli'] and a[4] in ('config','mcp'): return
    if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')): raise RuntimeError('blocked '+name)
sys.addaudithook(audit)
loader=unittest.defaultTestLoader
suite=loader.loadTestsFromNames(['tests.test_packaging.PackagingTests','tests.test_config_cli.ConfigTests','tests.test_mcp_integration_example.IntegrationExampleTests','tests.test_exchange_trust.ExchangeTrustTests','tests.test_shared_trust_snapshot','tests.test_trust_report_pipeline','tests.test_a5_release.A5ReleaseTests'])
from tests.test_portability import PortabilityTests
for name in loader.getTestCaseNames(PortabilityTests):
    if name!='test_installed_wheel_source_and_python310_grammar': suite.addTest(PortabilityTests(name))
r=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not r.wasSuccessful())
