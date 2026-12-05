import hashlib
import os
from unittest import TestCase, mock
from pathlib import Path
import tempfile
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from ctxvyr_segmented_mcp.streaming_snapshot import StreamingSnapshot
from ctxvyr_segmented_mcp.segmented import bucket, sha
from aco.journal import Journal
from test_segmented import event, NOW


class Tests(TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.target = self.root/'snapshot.json'
        self.keys = [next(f'k{i}' for i in range(100) if bucket(f'k{i}',2)==j) for j in range(2)]
        for i,k in enumerate(self.keys):
            with Journal(self.root/f'segment-{i:02d}', 'alpha') as j:
                j.commit('base',[event(k)])
    def seal(self): return seal_snapshot(self.root,'alpha',2)
    def test_publish_and_admit(self):
        before = [sha(p) for p in self.root.glob('segment-*/*.sqlite3')]
        pin = self.seal()
        self.assertEqual(pin,hashlib.sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(StreamingSnapshot(self.root,'alpha',pin).lookup(NOW,self.keys)['status'],'accepted')
        self.assertEqual(before,[sha(p) for p in self.root.glob('segment-*/*.sqlite3')])
    def test_no_overwrite(self):
        pin=self.seal()
        with self.assertRaises(FileExistsError): self.seal()
        self.assertEqual(sha(self.target),pin)
    def test_dangling_symlink(self):
        self.target.symlink_to(self.root/'missing')
        with self.assertRaises(FileExistsError): self.seal()
        self.assertTrue(self.target.is_symlink())
    def test_failed_validation(self):
        (self.root/'segment-00'/'extra').touch()
        with self.assertRaises(ValueError): self.seal()
        self.assertFalse(self.target.exists())
    def test_race_no_overwrite(self):
        real=os.link
        def race(src,dst,**kwargs):
            Path(dst).write_bytes(b'racer'); real(src,dst,**kwargs)
        with mock.patch('ctxvyr_segmented_mcp.seal_snapshot.os.link',side_effect=race):
            with self.assertRaises(FileExistsError): self.seal()
        self.assertEqual(self.target.read_bytes(),b'racer')
        self.assertEqual(list(self.root.glob('.snapshot-*')),[])
    def test_fsync_error_no_publish(self):
        with mock.patch('ctxvyr_segmented_mcp.seal_snapshot.os.fsync',side_effect=OSError('injected')):
            with self.assertRaises(OSError): self.seal()
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob('.snapshot-*')),[])
    def test_directory_fsync_failure_reports_failure(self):
        with mock.patch('ctxvyr_segmented_mcp.seal_snapshot.os.fsync',side_effect=[None,OSError('injected')]):
            with self.assertRaises(OSError): self.seal()
        self.assertTrue(self.target.exists())  # complete, but durability not confirmed
        self.assertEqual(list(self.root.glob('.snapshot-*')),[])
