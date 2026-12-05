"""Real shared-reader contention, using the installed package."""
import pathlib, select, subprocess, sys, tempfile, unittest
from unittest.mock import patch
from aco.journal import Journal
from ctxvyr_segmented_mcp.maintenance import reading, maintenance, MaintenanceBusy
from ctxvyr_segmented_mcp.shared_snapshot import SharedSnapshot
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from ctxvyr_segmented_mcp.recovery import recover
from ctxvyr_segmented_mcp.segmented import bucket, sha
from test_segmented import event, NOW

HOLD = '''
import pathlib,sys
from ctxvyr_segmented_mcp.maintenance import reading,maintenance
with (reading if sys.argv[2]=='shared' else maintenance)(pathlib.Path(sys.argv[1])):
    print('locked',flush=True);sys.stdin.readline()
'''

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name)
        self.keys=[]
        for i in range(2):
            k=next(f'k{n}' for n in range(100) if bucket(f'k{n}',2)==i);self.keys.append(k)
            with Journal(self.root/f'segment-{i:02d}','alpha') as j:j.commit('base',[event(k)])
        self.pin=seal_snapshot(self.root,'alpha',2)
        self.before={p:sha(p) for p in self.root.glob('segment-*/*.sqlite3')}
    def tearDown(self):self.assertEqual(self.before,{p:sha(p) for p in self.before})
    def snap(self):return SharedSnapshot(self.root,'alpha',self.pin)
    def hold(self,mode):
        p=subprocess.Popen([sys.executable,'-B','-c',HOLD,str(self.root),mode],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        def cleanup():
            if p.poll() is None:p.kill();p.wait(timeout=5)
            for f in (p.stdin,p.stdout,p.stderr):f.close()
        self.addCleanup(cleanup)
        self.assertTrue(select.select([p.stdout],[],[],5)[0]);self.assertEqual(p.stdout.readline(),'locked\n');return p
    def finish(self,p):
        p.stdin.write('\n');p.stdin.flush();self.assertEqual(p.wait(timeout=5),0)
    def test_two_readers(self):
        p=self.hold('shared');self.assertEqual(self.snap().lookup(NOW,self.keys)['status'],'accepted');self.finish(p)
    def test_admission_busy(self):
        p=self.hold('exclusive')
        with self.assertRaises(MaintenanceBusy):self.snap()
        self.finish(p)
    def test_lookup_busy(self):
        s=self.snap();p=self.hold('exclusive')
        self.assertEqual(s.lookup(NOW,self.keys),dict(status='unavailable',response=None,action_authorized=False,reason='maintenance_busy'))
        self.finish(p);self.assertEqual(s.lookup(NOW,self.keys)['status'],'accepted')
    def test_reader_blocks_seal(self):
        p=self.hold('shared')
        with self.assertRaises(MaintenanceBusy):seal_snapshot(self.root,'alpha',2)
        self.finish(p)
    def test_reader_blocks_recovery(self):
        tmp=self.root/'.snapshot-abcdefgh';tmp.write_bytes((self.root/'snapshot.json').read_bytes());p=self.hold('shared')
        with self.assertRaises(MaintenanceBusy):recover(self.root,'alpha',self.pin,tmp.name,apply=True,offline_confirmed=True)
        self.assertTrue(tmp.exists());self.finish(p)
        self.assertEqual(recover(self.root,'alpha',self.pin,tmp.name,apply=True,offline_confirmed=True)['status'],'removed')
    def test_lock_held_during_both_hash_checks(self):
        s=self.snap();checks=[];original=s.check
        def verify():
            with self.assertRaises(MaintenanceBusy):
                with maintenance(self.root):pass
            checks.append(True);original()
        with patch.object(s,'check',side_effect=verify):self.assertEqual(s.lookup(NOW,self.keys)['status'],'accepted')
        self.assertEqual(len(checks),2)
        with maintenance(self.root):pass
    def test_lock_held_during_admission(self):
        import ctxvyr_segmented_mcp.streaming_snapshot as mod
        old=mod.inspect_streaming
        def inspect(*a):
            with self.assertRaises(MaintenanceBusy):
                with maintenance(self.root):pass
            return old(*a)
        with patch.object(mod,'inspect_streaming',side_effect=inspect):self.snap()
    def test_cancel_callback_releases(self):
        s=self.snap()
        def stop():raise RuntimeError('injected cancellation')
        self.assertIsNone(s.lookup(NOW,self.keys,stop)['response'])
        with maintenance(self.root):pass
    def test_reader_kill_releases(self):
        p=self.hold('shared');p.kill();self.assertEqual(p.wait(timeout=5),-9)
        with maintenance(self.root):pass
    def test_lock_no_extra_files(self):
        s=self.snap();before=set(self.root.iterdir());s.lookup(NOW,self.keys);self.assertEqual(before,set(self.root.iterdir()))
