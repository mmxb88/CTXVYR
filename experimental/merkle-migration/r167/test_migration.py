import copy,json,os,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'tests'))
from scale_fixture import Scaled
from graph_fixture import make
from version_fixture import make_meta
from ctxvyr_cognitive.admission import Gate,envelope
from ctxvyr_cognitive.dependencies import digest
from migration import preflight

class Updated(Scaled):
    def value(self,k):return super().value(k)+(' updated' if k in ('k00000000','k00000017') else '')

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old=Scaled(256);cls.old.setUp();cls.old.conf()
        cls.new=Updated(256);cls.new.setUp();cls.new.conf()
    @classmethod
    def tearDownClass(cls):cls.old.doCleanups();cls.new.doCleanups()
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.key=b'x'*32
        self.g=Gate(Path(self.t.name)/'registry',self.key,'alpha',lambda:1000)
        self.b1=make(list(self.old.keys),self.old.value,self.old.c['audit_sha256']);self.m1=make_meta(self.b1)
        self.b2=make(list(self.new.keys),self.new.value,self.new.c['audit_sha256']);self.m2=make_meta(self.b2)
        # Only changed values receive higher logical versions.
        for r in self.m2['records']:
            if r['key'] in ('k00000000','k00000017'):r['version']+=1
        self.p1=dict(update=envelope(self.key,'alpha',1,'0'*64,self.b1,self.m1,0,2000),bundle=self.b1,metadata=self.m1)
        self.g.provision(self.p1['update'],self.b1,self.m1,self.b1['audit_sha256'],self.b1['allowed_keys'])
        self.resign();self.state=(self.g.root/'state.json').read_bytes()
    def resign(self,seq=2,previous=None):
        self.m2['bundle_sha256']=digest(self.b2)
        self.p2=dict(update=envelope(self.key,'alpha',seq,previous or digest(self.p1['update']['body']),self.b2,self.m2,0,2000),bundle=self.b2,metadata=self.m2)
    def run_pre(self,**kw):
        args=dict(gate=self.g,old_payload=self.p1,old_config=self.old.path,new_payload=self.p2,new_config=self.new.path,approved_pin=digest(self.p2));args.update(kw)
        try:return preflight(**args)
        finally:self.assertEqual((self.g.root/'state.json').read_bytes(),self.state)
    def test_valid(self):
        r=self.run_pre();self.assertEqual((r['old_rows'],r['new_rows'],r['sequence']), (256,256,2));self.assertEqual(r['changed_ids'],['c00000000','c00000017']);print(json.dumps(r,sort_keys=True))
    def test_wrong_approval(self):
        with self.assertRaisesRegex(ValueError,'approval pin'):self.run_pre(approved_pin='0'*64)
    def test_wrong_snapshot(self):
        with self.assertRaises(ValueError):self.run_pre(new_config=self.old.path)
    def test_bad_signature(self):
        self.p2['update']['mac']='0'*64
        with self.assertRaisesRegex(ValueError,'authentication'):self.run_pre()
    def test_fork(self):
        self.resign(previous='f'*64)
        with self.assertRaisesRegex(ValueError,'stale or forked'):self.run_pre()
    def test_skip(self):
        self.resign(seq=3)
        with self.assertRaisesRegex(ValueError,'stale or forked'):self.run_pre()
    def test_version_rollback(self):
        next(r for r in self.m2['records'] if r['key']=='k00000016')['version']=1
        self.resign()
        with self.assertRaises(ValueError):self.run_pre()
    def test_same_version_change(self):
        next(r for r in self.m2['records'] if r['key']=='k00000000')['version']=1;self.resign()
        with self.assertRaisesRegex(ValueError,'same version changed'):self.run_pre()
    def test_downgrade(self):
        self.b2['entries'][0]['mandatory']=False;self.resign()
        with self.assertRaisesRegex(ValueError,'mandatory downgrade'):self.run_pre()
    def test_catalog_value_mismatch(self):
        self.b2['entries'][0]['value_sha256']=digest('not in snapshot');self.resign()
        with self.assertRaisesRegex(ValueError,'snapshot value mismatch'):self.run_pre()
    def test_corrupt_index(self):
        p=self.new.index/'nodes-00.bin';data=p.read_bytes();p.write_bytes(data+b'x')
        try:
            with self.assertRaises(ValueError):self.run_pre()
        finally:p.write_bytes(data)
    def test_corrupt_source(self):
        p=next(self.new.source.glob('segment-*/*.sqlite3'));data=p.read_bytes();p.write_bytes(data+b'x')
        try:
            with self.assertRaises(ValueError):self.run_pre()
        finally:p.write_bytes(data)
    def test_old_head_mismatch(self):
        p=copy.deepcopy(self.p1);p['update']=envelope(self.key,'alpha',1,'0'*64,self.b1,self.m1,1,2000)
        with self.assertRaisesRegex(ValueError,'old catalog not current'):self.run_pre(old_payload=p)
    def test_expiry_during_audit(self):
        clock=iter([1000,2000]);self.g.clock=lambda:next(clock)
        with self.assertRaisesRegex(ValueError,'expired during check'):self.run_pre()
    def test_clock_rollback(self):
        self.g.clock=lambda:999
        with self.assertRaisesRegex(ValueError,'clock rollback'):self.run_pre()
    def test_constraint_expiry_during_audit(self):
        self.m2['records'][0]['expires_at']=1001;self.resign()
        clock=iter([1000,1001]);self.g.clock=lambda:next(clock)
        with self.assertRaisesRegex(ValueError,'inactive latest version'):self.run_pre()
    def test_scope_expansion(self):
        k='added';self.b2['allowed_keys'].append(k);self.b2['entries'].append(dict(key=k,domain='backup',mandatory=False,requires=[],value_sha256=digest(k)))
        self.m2['records'].append(dict(key=k,id='added',slot='added',version=1,priority=0,valid_from=0,expires_at=None));self.resign()
        with self.assertRaisesRegex(ValueError,'scope changed'):self.run_pre()
if __name__=='__main__':sys.exit(not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful())
