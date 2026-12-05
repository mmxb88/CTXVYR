import sys, time, unittest
from ctxvyr_adaptive.supervisor import Supervisor, BudgetExceeded

class Tests(unittest.TestCase):
    def test_success(self):
        s=Supervisor(4,5,2); self.assertEqual(s.run([sys.executable,'-c','print(42)'])['stdout'],b'42\n'); self.assertEqual(s.calls,1)
    def test_invalid(self):
        for x in (0,True,float('inf'),float('nan')):
            with self.assertRaises(ValueError): Supervisor(x,5,1)
    def test_call_cap(self):
        s=Supervisor(4,5,1); s.run([sys.executable,'-c','pass'])
        with self.assertRaises(BudgetExceeded): s.run([sys.executable,'-c','pass'])
        self.assertEqual(s.calls,1)
    def test_cpu_refusal_before_launch(self):
        s=Supervisor(.5,5,1)
        with self.assertRaises(BudgetExceeded): s.run([sys.executable,'-c','pass'])
        self.assertEqual(s.calls,0)
    def test_wall_expired_before_launch(self):
        s=Supervisor(4,.01,1); time.sleep(.03)
        with self.assertRaises(BudgetExceeded): s.run([sys.executable,'-c','pass'])
        self.assertEqual(s.calls,0)
    def test_wall_kill(self):
        s=Supervisor(4,.15,2)
        with self.assertRaisesRegex(BudgetExceeded,'wall deadline'): s.run([sys.executable,'-c','import time; time.sleep(5)'])
        self.assertTrue(s.failed); self.assertEqual(s.calls,1)
        with self.assertRaises(BudgetExceeded): s.run([sys.executable,'-c','pass'])
    def test_cpu_kill(self):
        s=Supervisor(1.5,5,1)
        with self.assertRaisesRegex(BudgetExceeded,'child failed'): s.run([sys.executable,'-c','while True: pass'])
        self.assertTrue(s.failed); self.assertEqual(s.calls,1)
    def test_debit(self):
        s=Supervisor(4,5,2); before=s.remaining()[0]; s.run([sys.executable,'-c','sum(range(5000000))']); self.assertLess(s.remaining()[0],before)
    def test_nonzero_exit(self):
        s=Supervisor(4,5,2)
        with self.assertRaises(BudgetExceeded): s.run([sys.executable,'-c','raise SystemExit(2)'])
        self.assertTrue(s.failed)

if __name__=='__main__': unittest.main()
