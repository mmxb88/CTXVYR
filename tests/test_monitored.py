import json
import unittest
from unittest.mock import patch

from aco.journal import Conflict
from aco.monitored import MonitoredUnified
from aco.pressure import PressureGate, PressurePolicy, Sample
from tests import test_chunked_unified as fixtures
from tests.test_anti_loop import attempt


class MonitoredTests(unittest.TestCase):
    def setUp(self):
        self.f = f = fixtures.ChunkedUnifiedTests()
        f.setUp(); self.addCleanup(f.doCleanups)
        f.u.close()
        f.u = MonitoredUnified(f.root/'monitored', mode='single')
        self.g = PressureGate(PressurePolicy(100, 300, 800, 2, 20, 5))
        self.t, self.value, self.invalid = 0, 0, False
        for _ in range(4):
            self.g.observe(self.read(), self.clock())
        self.assertEqual(self.g.level, 'normal')

    def read(self):
        self.t += 2
        if self.invalid:
            return Sample(self.t-100,self.t-100,0,0)
        return Sample(self.t,self.t,self.value,0)

    def clock(self): return self.t

    def step(self, **kw):
        return self.f.u.step(self.f.j, gate=self.g, reader=self.read, clock=self.clock,
            constrained_rows=1, constrained_bytes=10000, **(self.f.opts|kw))

    def assert_suspended(self, r):
        self.assertTrue(r['suspended']); self.assertIsNone(r['result'])
        for db in (self.f.j._db,self.f.u.current.db,self.f.u.loops.db):
            self.assertFalse(db.in_transaction)

    def drain(self):
        self.value, self.invalid = 0, False
        for _ in range(100):
            r = self.step()
            if not r['suspended'] and r['result']['complete']:
                self.assertFalse(r['result']['action_authorized'])
                return json.loads(r['result']['report'])
        self.fail('did not finish')

    def test_mid_current_rollback_prior_slice_survives(self):
        self.f.j.commit('more',[attempt(1),attempt(2)])
        self.assertFalse(self.step()['suspended'])
        prior = self.f.u.current._job('A','job')
        self.assertGreater(prior[6],0)
        orig = self.f.j._decode
        def spike(row):
            value = orig(row); self.value = 800; return value
        with patch.object(self.f.j,'_decode',side_effect=spike):
            self.assert_suspended(self.step())
        self.assertEqual(self.f.u.current._job('A','job'),prior)
        self.assertEqual(self.drain(),self.f.oracle())

    def test_mid_loop_rollback_current_commit_survives(self):
        orig = self.f.j._decode
        def spike(row):
            value = orig(row)
            if self.f.u.loops.db.in_transaction: self.value = 800
            return value
        with patch.object(self.f.j,'_decode',side_effect=spike):
            self.assert_suspended(self.step())
        self.assertGreater(self.f.u.current._job('A','job')[6],0)
        self.assertIsNone(self.f.u.loops._load(('A','job'),self.f.opts['loop_caps']))
        self.assertEqual(self.drain(),self.f.oracle())

    def test_between_children_suspend(self):
        child = self.f.u.current.child
        orig = child.step
        def spike(*args,**kw):
            value = orig(*args,**kw); self.value = 800; return value
        with patch.object(child,'step',side_effect=spike), patch.object(self.f.u.loops.child,'step') as other:
            self.assert_suspended(self.step()); other.assert_not_called()
        self.assertGreater(self.f.u.current._job('A','job')[6],0)
        self.assertEqual(self.drain(),self.f.oracle())

    def test_final_check_hides_completed_report(self):
        expected = self.drain()
        orig = self.f.u._snapshot
        def spike(*args,**kw):
            result = orig(*args,**kw); self.value = 800; return result
        with patch.object(self.f.u,'_snapshot',side_effect=spike):
            self.assert_suspended(self.step())
        self.assertEqual(self.drain(),expected)

    def test_moderate_deterioration_retries_with_lower_caps(self):
        orig = self.f.j._decode
        def moderate(row):
            value = orig(row); self.value = 300; return value
        with patch.object(self.f.j,'_decode',side_effect=moderate):
            self.assert_suspended(self.step())
        self.assertEqual(self.g.level,'constrained')
        r = self.step()
        self.assertFalse(r['suspended']); self.assertLessEqual(r['result']['rows'],2)
        self.assertEqual(self.drain(),self.f.oracle())

    def test_stale_mid_slice_and_general_mode(self):
        self.f.u.close()
        self.f.u = MonitoredUnified(self.f.root/'monitored',mode='general')
        self.f.j.commit('more',[attempt(1),attempt(2)])
        orig = self.f.j._decode
        def stale(row):
            value = orig(row); self.invalid = True; return value
        with patch.object(self.f.j,'_decode',side_effect=stale):
            self.assert_suspended(self.step())
        self.assertEqual(self.g.level,'critical')
        self.assertEqual(self.drain(),self.f.oracle())

    def test_initial_critical_and_reentrant_call(self):
        self.value = 800
        with patch.object(self.f.u.current.child,'step') as child:
            self.assert_suspended(self.step()); child.assert_not_called()
        self.assertTrue(self.f.u._lock.acquire(False))
        try:
            with self.assertRaisesRegex(Conflict,'already active'): self.step()
        finally:
            self.f.u._lock.release()
        self.assertEqual(self.drain(),self.f.oracle())

    def test_unexpected_error_propagates_and_releases_guard(self):
        with patch.object(self.f.j,'_decode',side_effect=RuntimeError('fixture error')):
            with self.assertRaisesRegex(RuntimeError,'fixture error'): self.step()
        self.assertIsNone(self.f.u._monitor)
        self.assertFalse(self.f.j._db.in_transaction)
        self.assertEqual(self.drain(),self.f.oracle())
