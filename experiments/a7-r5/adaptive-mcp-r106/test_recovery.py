import os, pathlib, tempfile, unittest
from unittest.mock import patch
from aco.journal import Journal
from ctxvyr_segmented_mcp.segmented import bucket, sha
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from recovery import recover

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=pathlib.Path(t.name)
        for i in range(2):
            k=next(f'k{n}' for n in range(100) if bucket(f'k{n}',2)==i)
            with Journal(self.root/f'segment-{i:02d}','alpha') as j:
                j.commit('base',[dict(id=k+'-1',key=k,kind='constraint',version=1,at='2026-02-01T00:00:00.000000Z',source='r106',value=k,supersedes=None,expires=None,evidence=[])])
        self.pin=seal_snapshot(self.root,'alpha',2); self.target=self.root/'snapshot.json'; self.tmp=self.root/'.snapshot-abcdefgh'; self.tmp.write_bytes(self.target.read_bytes())
        self.before={p:sha(p) for p in self.root.glob('segment-*/*.sqlite3')}
    def tearDown(self):
        self.assertEqual(self.before,{p:sha(p) for p in self.before})
    def call(self, **kw):
        return recover(self.root,kw.pop('project','alpha'),kw.pop('pin',self.pin),kw.pop('name',self.tmp.name),**kw)
    def apply(self):return self.call(apply=True,offline_confirmed=True)
    def test_dry_run(self):self.assertEqual(self.call()['status'],'eligible'); self.assertTrue(self.tmp.exists())
    def test_remove_copy(self):self.assertEqual(self.apply()['status'],'removed');self.assertFalse(self.tmp.exists());self.assertEqual(sha(self.target),self.pin)
    def test_remove_shared_inode(self):
        self.tmp.unlink();os.link(self.target,self.tmp);self.assertTrue(self.apply()['shared_inode']);self.assertEqual(sha(self.target),self.pin)
    def test_no_confirmation(self):
        with self.assertRaises(ValueError):self.call(apply=True)
        self.assertTrue(self.tmp.exists())
    def test_no_target(self):
        self.target.unlink()
        with self.assertRaises(FileNotFoundError):self.apply()
        self.assertTrue(self.tmp.exists())
    def test_partial(self):
        self.tmp.write_bytes(b'{')
        with self.assertRaises(ValueError):self.apply()
        self.assertTrue(self.tmp.exists())
    def test_wrong_pin(self):
        with self.assertRaises(ValueError):self.call(pin='0'*64)
    def test_wrong_project(self):
        with self.assertRaises(ValueError):self.apply_wrong_project()
    def apply_wrong_project(self):return self.call(project='beta',apply=True,offline_confirmed=True)
    def test_traversal(self):
        with self.assertRaises(ValueError):self.call(name='../'+self.tmp.name)
    def test_symlink(self):
        self.tmp.unlink();self.tmp.symlink_to(self.target)
        with self.assertRaises(OSError):self.apply()
        self.assertTrue(self.tmp.is_symlink())
    def test_extra_hardlink(self):
        os.link(self.tmp,self.root/'other')
        with self.assertRaises(ValueError):self.apply()
        self.assertTrue(self.tmp.exists())
    def test_invalid_segment_inventory(self):
        (next(self.root.glob('segment-*'))/'extra').touch()
        with self.assertRaises(ValueError):self.apply()
        self.assertTrue(self.tmp.exists())
    def test_directory_sync_failure(self):
        with patch('recovery.os.fsync',side_effect=OSError('injected')):
            with self.assertRaises(OSError):self.apply()
        self.assertFalse(self.tmp.exists());self.assertEqual(sha(self.target),self.pin)
if __name__=='__main__':unittest.main()
