import pathlib, tempfile, threading, unittest, time
from unittest.mock import patch
from ctxvyr_segmented_mcp.interruptible import digest, all_digests, InterruptibleSnapshot
from ctxvyr_segmented_mcp.segmented import sha, bucket
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from ctxvyr_segmented_mcp.maintenance import maintenance
from aco.journal import Journal
NOW='2026-02-10T00:00:00.000000Z'

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name)
        self.keys=[]
        for i in range(2):
            k=next(f'k{n}' for n in range(100) if bucket(f'k{n}',2)==i);self.keys.append(k)
            with Journal(self.root/f'segment-{i:02d}','alpha') as j:j.commit('base',[dict(id=k+'-1',key=k,kind='constraint',version=1,at='2026-02-01T00:00:00.000000Z',source='r111',value=k,supersedes=None,expires=None,evidence=[])])
        self.s=InterruptibleSnapshot(self.root,'alpha',seal_snapshot(self.root,'alpha',2))
    def test_digest(self):
        p=self.root/'large';p.write_bytes(bytes(range(256))*3000)
        self.assertEqual(digest(p,threading.Event()),sha(p))
    def test_digest_stopped(self):
        stop=threading.Event();stop.set()
        with self.assertRaises(RuntimeError):digest(self.s.paths[0],stop)
    def test_owner_only(self):
        owner=threading.get_ident();calls=[]
        def check():self.assertEqual(threading.get_ident(),owner);calls.append(True)
        self.assertEqual(all_digests(self.s.paths,check),[sha(p) for p in self.s.paths]);self.assertGreaterEqual(len(calls),3)
    def test_all_files_twice(self):
        with patch('ctxvyr_segmented_mcp.interruptible.digest',wraps=digest) as d:
            self.assertEqual(self.s.lookup(NOW,self.keys[:1])['status'],'accepted')
        for p in self.s.paths:self.assertEqual(sum(c.args[0]==p for c in d.call_args_list),2)
    def test_cancel_joins_workers(self):
        active=threading.Event();finished=[]
        def slow(p,stop):
            active.set();stop.wait(2);finished.append(p);raise RuntimeError('stopped')
        def check():
            if active.is_set():raise RuntimeError('cancel')
        with patch('ctxvyr_segmented_mcp.interruptible.digest',side_effect=slow):self.assertIsNone(self.s.lookup(NOW,self.keys,check)['response'])
        self.assertTrue(finished)
        with maintenance(self.root):pass
        self.assertEqual(self.s.lookup(NOW,self.keys)['status'],'accepted')
    def test_worker_error(self):
        with patch('ctxvyr_segmented_mcp.interruptible.digest',side_effect=OSError('injected')):self.assertIsNone(self.s.lookup(NOW,self.keys)['response'])
        with maintenance(self.root):pass
    def test_unrequested_mutation(self):
        p=self.s.paths[1];p.write_bytes(p.read_bytes()+b'x')
        self.assertIsNone(self.s.lookup(NOW,self.keys[:1])['response'])
    def test_manifest_mutation(self):
        self.s.root.joinpath('snapshot.json').write_text('{}')
        self.assertIsNone(self.s.lookup(NOW,self.keys)['response'])
    def test_postcheck_cancel(self):
        from ctxvyr_segmented_mcp.interruptible import all_digests as original
        count=[0]
        def fail_second(paths,check):
            count[0]+=1
            if count[0]==2:raise RuntimeError('cancel')
            return original(paths,check)
        with patch('ctxvyr_segmented_mcp.interruptible.all_digests',side_effect=fail_second):self.assertIsNone(self.s.lookup(NOW,self.keys)['response'])
        self.assertEqual(count[0],2)
        with maintenance(self.root):pass
if __name__=='__main__':unittest.main()
