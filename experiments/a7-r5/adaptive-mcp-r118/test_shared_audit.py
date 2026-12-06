import threading, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from test_gate import Tests as Fixture
from shared_audit import SharedGate
from interruptible_audit import audit, AuditInterrupted
from ctxvyr_segmented_mcp.maintenance import maintenance

class Tests(Fixture):
    def gate(self):return SharedGate(self.conf(),lambda:self.now)
    def test_four_singleflight(self):
        g=self.gate();self.now=2;barrier=threading.Barrier(4);entered=threading.Event();release=threading.Event()
        def slow(*args):
            entered.set();assert release.wait(3);return audit(*args)
        def call():
            owner=threading.get_ident();barrier.wait(timeout=3)
            def check():self.assertEqual(owner,threading.get_ident())
            return g.lookup(self.keys,check)
        with patch('shared_audit.audit',side_effect=slow) as run, ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(call) for _ in range(4)]
            try:self.assertTrue(entered.wait(3))
            finally:release.set()
            self.assertTrue(all(f.result(timeout=3)['status']=='accepted' for f in futures));self.assertEqual(run.call_count,1)
        self.assertEqual(g.audits,2)
    def test_waiter_cancel_does_not_cancel_owner(self):
        g=self.gate();self.now=2;entered=threading.Event();release=threading.Event()
        def slow(*args):entered.set();assert release.wait(3);return audit(*args)
        with patch('shared_audit.audit',side_effect=slow), ThreadPoolExecutor(max_workers=2) as pool:
            owner=pool.submit(g.lookup,self.keys)
            try:
                self.assertTrue(entered.wait(3));calls=[]
                def stop():
                    calls.append(1)
                    if len(calls)>2:raise RuntimeError('cancel waiter')
                self.assertIsNone(pool.submit(g.lookup,self.keys,stop).result(timeout=3)['response']);self.assertFalse(owner.done())
            finally:release.set()
            self.assertEqual(owner.result(timeout=3)['status'],'accepted')
        self.assertEqual(g.audits,2);self.assertFalse(g.failed)
    def test_owner_cancel_hands_off(self):
        g=self.gate();self.now=2;entered=threading.Event();release=threading.Event();calls=[]
        def cancel_once(*args):
            calls.append(1)
            if len(calls)==1:entered.set();assert release.wait(3);raise AuditInterrupted('cancel owner')
            return audit(*args)
        with patch('shared_audit.audit',side_effect=cancel_once), ThreadPoolExecutor(max_workers=2) as pool:
            owner=pool.submit(g.lookup,self.keys)
            try:self.assertTrue(entered.wait(3));waiter=pool.submit(g.lookup,self.keys)
            finally:release.set()
            self.assertIsNone(owner.result(timeout=3)['response']);self.assertEqual(waiter.result(timeout=3)['status'],'accepted')
        self.assertEqual(len(calls),2);self.assertEqual(g.audits,2);self.assertFalse(g.failed)
        with maintenance(self.index),maintenance(self.source):pass
    def test_failure_latches_for_all(self):
        g=self.gate();self.now=2;barrier=threading.Barrier(4)
        def call():barrier.wait(timeout=3);return g.lookup(self.keys)
        with patch('shared_audit.audit',side_effect=OSError('fault')) as run, ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(call) for _ in range(4)]
            self.assertTrue(all(f.result(timeout=3)['response'] is None for f in futures));self.assertEqual(run.call_count,1)
        self.assertTrue(g.failed);self.assertEqual(g.audits,1);self.assertEqual(g.deadline,2)
    def test_next_interval_singleflight_again(self):
        g=self.gate()
        for t in (2,4,6):
            self.now=t
            with patch('shared_audit.audit',wraps=audit) as run, ThreadPoolExecutor(max_workers=4) as pool:
                self.assertTrue(all(r['status']=='accepted' for r in pool.map(g.lookup,[self.keys]*4)));self.assertEqual(run.call_count,1)
        self.assertEqual(g.audits,4)
