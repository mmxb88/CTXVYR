import os,copy,unittest,signal,hashlib
from pathlib import Path
from test_migration import Tests as Fixture
from cutover import Cutover,config_pin
from ctxvyr_cognitive.dependencies import digest
from ctxvyr_cognitive.selector import decode

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):Fixture.setUpClass()
    @classmethod
    def tearDownClass(cls):Fixture.tearDownClass()
    def setUp(self):
        self.f=Fixture('test_valid');self.f.setUp();self.addCleanup(self.f.doCleanups)
        for f in (self.f.old,self.f.new):f.path.chmod(0o600)
        self.c=Cutover(self.f.g);self.bind()
    def bind(self):
        f=self.f;self.c.bind(f.p1,f.old.path,config_pin(f.old.path),digest(f.p1))
    def activate(self,**kw):
        f=self.f;args=dict(p=f.p2,path=f.new.path,pin=config_pin(f.new.path),approved_payload_pin=digest(f.p2));args.update(kw);return self.c.activate(**args)
    def values(self,version):
        f=self.f;out=self.c.context('all context');p=out['context_provenance'];self.assertEqual(p['catalog_sequence'],version)
        keys=[r['key'] for r in out['constraint_versions']];rows=decode(out['context'],keys);snapshot=f.old if version==1 else f.new
        self.assertEqual(len(rows),248);self.assertTrue(all(r['value']==snapshot.value(r['key']) for r in rows));return len(rows)
    def test_activation(self):self.values(1);self.assertEqual(self.activate()['status'],'ACTIVATED_DIRECT');self.values(2)
    def test_stale_inflight(self):
        with self.assertRaisesRegex(ValueError,'catalog is not current'):self.c.context('all context',hook=self.activate)
        self.values(2)
    def test_before_commit(self):
        def stop(stage):
            if stage=='before-commit':raise RuntimeError('injected')
        with self.assertRaises(RuntimeError):self.activate(hook=stop)
        self.values(1);self.activate();self.values(2)
    def test_after_commit(self):
        def stop(stage):
            if stage=='after-commit':raise RuntimeError('injected')
        with self.assertRaises(RuntimeError):self.activate(hook=stop)
        self.c=Cutover(self.f.g);self.values(2)
        with self.assertRaises(ValueError):self.activate()
    def test_bad_pin(self):
        with self.assertRaisesRegex(ValueError,'config pin'):self.activate(pin='0'*64)
        self.values(1)
    def test_bad_approval(self):
        with self.assertRaisesRegex(ValueError,'approval pin'):self.activate(approved_payload_pin='0'*64)
        self.values(1)
    def test_rebind(self):
        with self.assertRaisesRegex(ValueError,'already bound'):self.bind()
    def test_tamper_config(self):
        p=self.f.old.path;raw=p.read_bytes();p.write_bytes(raw+b' ')
        try:
            with self.assertRaisesRegex(ValueError,'config pin'):self.c.context('all context')
        finally:p.write_bytes(raw)
    def test_legacy_route_loss(self):
        f=self.f
        with f.g._lock():
            s=f.g._read();s.pop('route');f.g._write(s)
        with self.assertRaisesRegex(ValueError,'no admitted route'):self.c.context('all context')
    def test_corrupt_new(self):
        p=self.f.new.index/'nodes-00.bin';raw=p.read_bytes();p.write_bytes(raw+b'x')
        try:
            with self.assertRaises(ValueError):self.activate()
            self.values(1)
        finally:p.write_bytes(raw)
    def kill_at(self,stage):
        pid=os.fork()
        if pid==0:
            try:
                def stop(s):
                    if s==stage:os.kill(os.getpid(),signal.SIGKILL)
                self.activate(hook=stop)
            except BaseException:os._exit(2)
            os._exit(3)
        _,status=os.waitpid(pid,0)
        self.assertTrue(os.WIFSIGNALED(status));self.assertEqual(os.WTERMSIG(status),signal.SIGKILL)
        self.c=Cutover(self.f.g)
    def test_process_killed_before_commit(self):
        self.kill_at('before-commit');self.values(1);self.activate();self.values(2)
    def test_process_killed_after_commit(self):
        self.kill_at('after-commit');self.values(2)
        with self.assertRaises(ValueError):self.activate()
    def test_concurrent_publishers(self):
        pids=[]
        for _ in range(2):
            pid=os.fork()
            if pid==0:
                try:self.activate()
                except ValueError:os._exit(1)
                except BaseException:os._exit(2)
                os._exit(0)
            pids.append(pid)
        statuses=[os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]) for pid in pids]
        self.assertEqual(sorted(statuses),[0,1]);self.values(2)
    def test_snapshot_bytes_unchanged(self):
        def inventory():
            return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for f in (self.f.old,self.f.new) for d in (f.source,f.index) for p in d.rglob('*') if p.is_file()}
        before=inventory();self.values(1);self.activate();self.values(2);self.assertEqual(inventory(),before)
        print('snapshot files unchanged:',len(before))
if __name__=='__main__':unittest.main(verbosity=2)
