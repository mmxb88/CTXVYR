import fcntl,os,signal,subprocess,sys,tempfile,unittest
from pathlib import Path
from ctxvyr_cognitive.admission import Gate
from generation_lease import Leases

class Cut:
    def __init__(self,g):self.g=g

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name)/'registry';root.mkdir(mode=0o700);(root/'lock').touch(mode=0o600)
        self.l=Leases(Cut(Gate(root,b'x'*32,'alpha')));self.r={'config':'/a'};self.p=(None,self.r)
    def try_exclusive(self):
        with self.l.g._lock():fd=self.l._open(self.r)
        try:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return True
            except BlockingIOError:return False
        finally:os.close(fd)
    def test_shared(self):
        with self.l.hold(lambda:self.p):
            with self.l.hold(lambda:self.p):self.assertFalse(self.try_exclusive())
            self.assertFalse(self.try_exclusive())
        self.assertTrue(self.try_exclusive())
    def test_exception_release(self):
        with self.assertRaises(RuntimeError):
            with self.l.hold(lambda:self.p):raise RuntimeError('injected')
        self.assertTrue(self.try_exclusive())
    def test_plan_failure(self):
        def fail():raise ValueError('invalid plan')
        with self.assertRaises(ValueError):
            with self.l.hold(fail):self.fail('accepted')
        self.assertTrue(self.try_exclusive())
    def test_child_kill_releases_lease(self):
        import hashlib
        path=self.l.g.root/('lease-'+hashlib.sha256(b'/a').hexdigest())
        code='import os,fcntl,sys,time; f=os.open(sys.argv[1],os.O_RDWR|os.O_CREAT,0o600);fcntl.flock(f,fcntl.LOCK_SH);print("ready",flush=True);time.sleep(20)'
        p=subprocess.Popen([sys.executable,'-B','-c',code,str(path)],stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(),'ready');self.assertFalse(self.try_exclusive());p.kill();self.assertEqual(p.wait(timeout=5),-signal.SIGKILL);self.assertTrue(self.try_exclusive())
        finally:
            if p.poll() is None:p.kill();p.wait(timeout=5)
            p.stdout.close()
    def test_bad_mode(self):
        fd=self.l._open(self.r);os.fchmod(fd,0o666);os.close(fd)
        with self.assertRaises(ValueError):
            with self.l.hold(lambda:self.p):self.fail('accepted')
    def test_symlink(self):
        import hashlib
        path=self.l.g.root/('lease-'+hashlib.sha256(b'/a').hexdigest());path.symlink_to(self.l.g.root/'lock')
        with self.assertRaises(OSError):
            with self.l.hold(lambda:self.p):self.fail('accepted')
    def test_hardlink(self):
        fd=self.l._open(self.r);os.close(fd)
        path=next(self.l.g.root.glob('lease-*'));os.link(path,path.with_suffix('.alias'))
        with self.assertRaises(ValueError):
            with self.l.hold(lambda:self.p):self.fail('accepted')
    def test_exclusive_refusal(self):
        fd=self.l._open(self.r);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            with self.assertRaises(BlockingIOError):
                with self.l.hold(lambda:self.p):self.fail('accepted')
        finally:os.close(fd)
        self.assertTrue(self.try_exclusive())
if __name__=='__main__':unittest.main(verbosity=2)
