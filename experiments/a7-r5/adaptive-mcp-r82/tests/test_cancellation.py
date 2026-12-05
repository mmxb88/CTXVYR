import os, sys, time, unittest
from ctxvyr_adaptive_mcp.cancellation import PeerWatch, PeerClosed, CancellableSupervisor
from ctxvyr_adaptive import BudgetExceeded

class Tests(unittest.TestCase):
    def setUp(self):
        self.r,self.w=os.pipe()
        self.s=CancellableSupervisor(5,5,2,PeerWatch(self.w))
    def tearDown(self):
        if self.r is not None: os.close(self.r)
        os.close(self.w)
    def test_success(self):
        self.assertEqual(self.s.run([sys.executable,'-c','print(42)'])['stdout'],b'42\n')
    def test_closed_prelaunch(self):
        os.close(self.r); self.r=None
        with self.assertRaises(PeerClosed): self.s.run([sys.executable,'-c','pass'])
        self.assertEqual(self.s.calls,0)
    def test_no_new_child_after_failure(self):
        os.close(self.r); self.r=None
        with self.assertRaises(PeerClosed): self.s.check()
        with self.assertRaises(BudgetExceeded): self.s.run([sys.executable,'-c','pass'])
    def test_wall_limit_preserved(self):
        self.s.wall_cap=.15
        with self.assertRaises(BudgetExceeded): self.s.run([sys.executable,'-c','import time;time.sleep(5)'])
        self.assertEqual(self.s.interruptions[0]['exit'],-9)
    def test_cpu_limit_preserved(self):
        self.s.cpu_cap=1.5
        with self.assertRaises(BudgetExceeded): self.s.run([sys.executable,'-c','while True: pass'])
    def test_mid_child_peer_close(self):
        # Independent process owns the last reader; close after child begins.
        pid=os.fork()
        if pid==0:
            os.close(self.w); time.sleep(.25); os.close(self.r); os._exit(0)
        os.close(self.r); self.r=None
        try:
            with self.assertRaises(PeerClosed): self.s.run([sys.executable,'-c','import time;time.sleep(5)'])
            event=self.s.interruptions[0];self.assertEqual((event['reason'],event['exit']),('peer',-9))
            with self.assertRaises(ProcessLookupError): os.kill(event['pid'],0)
        finally: os.waitpid(pid,0)
