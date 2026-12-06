import os,subprocess,sys,tempfile,unittest
from types import SimpleNamespace
from pathlib import Path
from ctxvyr_cognitive.admission import Gate
from ctxvyr_cognitive.dependencies import digest
from supervisor_state import State,identity,dead,approve,wrap,unwrap,DOMAIN,APPROVAL

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name)/'registry';root.mkdir(mode=0o700);(root/'lock').touch(mode=0o600)
        self.g=Gate(root,b'x'*32,'alpha');self.s=State(SimpleNamespace(g=self.g))
    def test_mac(self):
        b={'x':1};self.assertEqual(unwrap(self.g.key,DOMAIN,wrap(self.g.key,DOMAIN,b)),b)
    def test_tamper(self):
        e=wrap(self.g.key,DOMAIN,{'x':1});e['body']['x']=2
        with self.assertRaises(ValueError):unwrap(self.g.key,DOMAIN,e)
    def test_domain(self):
        with self.assertRaises(ValueError):unwrap(self.g.key,APPROVAL,wrap(self.g.key,DOMAIN,{}))
    def test_approval_digest(self):
        with self.assertRaises(ValueError):approve(self.g.key,{},'0'*64)
    def test_owner_lock(self):
        with self.s.own():
            with self.assertRaises(BlockingIOError):
                with State(self.s.cut).own():self.fail('two owners')
        with State(self.s.cut).own():pass
    def test_owner_lock_symlink(self):
        (self.g.root/'supervisor.lock').symlink_to(self.g.root/'lock')
        with self.assertRaises(OSError):
            with self.s.own():self.fail('symlink accepted')
    def test_live_identity(self):self.assertFalse(dead(identity()))
    def test_reused_pid(self):self.assertTrue(dead(identity()|{'start':identity()['start']+1}))
    def test_other_boot(self):
        with self.assertRaises(ValueError):dead(identity()|{'boot':'other'})
    def test_other_uid(self):
        with self.assertRaises(ValueError):dead(identity()|{'uid':os.geteuid()+1})
    def test_ownership_required(self):
        with self.assertRaises(ValueError):self.s.resume({})
    def test_approval(self):
        b={'x':1};self.assertEqual(unwrap(self.g.key,APPROVAL,approve(self.g.key,b,digest(b))),b)
