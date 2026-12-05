"""Real cooperating process contention on disposable Linux directories."""
import os, pathlib, select, signal, subprocess, sys, tempfile, unittest
from ctxvyr_segmented_mcp.maintenance import maintenance, MaintenanceBusy
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from ctxvyr_segmented_mcp.recovery import recover
from ctxvyr_segmented_mcp.segmented import sha
from test_segmented import event, bucket
from aco.journal import Journal

HOLDER = '''
import sys
from pathlib import Path
from ctxvyr_segmented_mcp.maintenance import maintenance
with maintenance(Path(sys.argv[1])):
    print('locked',flush=True)
    sys.stdin.readline()
'''
PUBLISHER = '''
import sys
from pathlib import Path
import ctxvyr_segmented_mcp.seal_snapshot as m
original=m.inspect_streaming
def pause(*a):
    print('locked',flush=True);sys.stdin.readline();return original(*a)
m.inspect_streaming=pause
m.seal_snapshot(Path(sys.argv[1]),'alpha',2)
'''
RECOVERER = '''
import sys
from pathlib import Path
import ctxvyr_segmented_mcp.recovery as m
original=m.StreamingSnapshot
def pause(*a):
    print('locked',flush=True);sys.stdin.readline();return original(*a)
m.StreamingSnapshot=pause
m.recover(Path(sys.argv[1]),'alpha',sys.argv[2],'.snapshot-abcdefgh',apply=True,offline_confirmed=True)
'''
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name)
        for i in range(2):
            k=next(f'k{n}' for n in range(100) if bucket(f'k{n}',2)==i)
            with Journal(self.root/f'segment-{i:02d}','alpha') as j:j.commit('base',[event(k)])
        self.before={p:sha(p) for p in self.root.glob('segment-*/*.sqlite3')}
    def tearDown(self):self.assertEqual(self.before,{p:sha(p) for p in self.before})
    def start(self,code,*args):
        p=subprocess.Popen([sys.executable,'-B','-c',code,str(self.root),*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        def cleanup():
            if p.poll() is None:p.kill();p.wait(timeout=5)
            for f in (p.stdin,p.stdout,p.stderr):f.close()
        self.addCleanup(cleanup)
        self.assertTrue(select.select([p.stdout],[],[],5)[0]);self.assertEqual(p.stdout.readline(),'locked\n');return p
    def finish(self,p):
        p.stdin.write('\n');p.stdin.flush();self.assertEqual(p.wait(timeout=5),0,p.stderr.read())
    def published(self):
        pin=seal_snapshot(self.root,'alpha',2);(self.root/'.snapshot-abcdefgh').write_bytes((self.root/'snapshot.json').read_bytes());return pin
    def test_publish_vs_publish(self):
        p=self.start(PUBLISHER)
        with self.assertRaises(MaintenanceBusy):seal_snapshot(self.root,'alpha',2)
        self.assertFalse((self.root/'snapshot.json').exists());self.finish(p)
        with self.assertRaises(FileExistsError):seal_snapshot(self.root,'alpha',2)
    def test_publish_vs_recover(self):
        p=self.start(PUBLISHER)
        with self.assertRaises(MaintenanceBusy):recover(self.root,'alpha','0'*64,'.snapshot-abcdefgh')
        self.finish(p)
    def test_recover_vs_publish(self):
        pin=self.published();p=self.start(RECOVERER,pin)
        with self.assertRaises(MaintenanceBusy):seal_snapshot(self.root,'alpha',2)
        self.finish(p);self.assertEqual(sha(self.root/'snapshot.json'),pin)
    def test_recover_vs_recover(self):
        pin=self.published();p=self.start(RECOVERER,pin)
        with self.assertRaises(MaintenanceBusy):recover(self.root,'alpha',pin,'.snapshot-abcdefgh',apply=True,offline_confirmed=True)
        self.assertTrue((self.root/'.snapshot-abcdefgh').exists());self.finish(p);self.assertFalse((self.root/'.snapshot-abcdefgh').exists())
    def test_kill_releases(self):
        p=self.start(HOLDER);p.kill();self.assertEqual(p.wait(timeout=5),-signal.SIGKILL)
        self.assertEqual(len(seal_snapshot(self.root,'alpha',2)),64)
    def test_distinct_roots(self):
        p=self.start(HOLDER)
        with tempfile.TemporaryDirectory() as other:
            with maintenance(other):pass
        self.finish(p)
    def test_exception_releases(self):
        with self.assertRaises(RuntimeError):
            with maintenance(self.root):raise RuntimeError('injected')
        with maintenance(self.root):pass
    def test_alias_same_inode(self):
        p=self.start(HOLDER)
        with tempfile.TemporaryDirectory() as other:
            alias=pathlib.Path(other)/'alias';alias.symlink_to(self.root,target_is_directory=True)
            with self.assertRaises(MaintenanceBusy):maintenance_alias(alias)
        self.finish(p)
    def test_no_lock_file(self):
        before=set(self.root.iterdir())
        with maintenance(self.root):self.assertEqual(set(self.root.iterdir()),before)
        self.assertEqual(set(self.root.iterdir()),before)

def maintenance_alias(alias):
    with maintenance(alias):pass
