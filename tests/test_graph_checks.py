import json
import unittest
from unittest.mock import patch

from aco import context, contradictions, progress, reflection, anti_loop
from aco.graph_checks import checkpoint, graph_scope
from aco.monitored import MonitoredUnified
from aco.pressure import PressureGate, PressurePolicy, Sample
from tests import test_chunked_unified as fixtures
from tests.test_anti_loop import attempt
from tests.test_contradictions import claim


class GraphChecksTests(unittest.TestCase):
    def setUp(self):
        self.f = f = fixtures.ChunkedUnifiedTests()
        f.setUp(); self.addCleanup(f.doCleanups)
        f.u.close()
        f.u = MonitoredUnified(f.root/'graph', mode='single')
        self.g = PressureGate(PressurePolicy(100,300,800,2,20,5))
        self.t = self.value = 0
        for _ in range(4): self.g.observe(self.read(), self.t)

    def read(self):
        self.t += 2
        return Sample(self.t,self.t,self.value,0)

    def step(self, **kw):
        opts = self.f.opts | dict(graph_interval=1) | kw
        return self.f.u.step(self.f.j,gate=self.g,reader=self.read,clock=lambda:self.t,
            constrained_rows=1,constrained_bytes=10000,**opts)

    def drain(self, **kw):
        self.value = 0
        for _ in range(100):
            r = self.step(**kw)
            if not r['suspended'] and r['result']['complete']:
                return json.loads(r['result']['report'])
        self.fail('did not finish')

    def suspended(self,r):
        self.assertTrue(r['suspended']); self.assertIsNone(r['result'])
        for db in (self.f.j._db,self.f.u.current.db,self.f.u.loops.db):
            self.assertFalse(db.in_transaction)

    def spike(self,module,value=800):
        original = module._graph_checkpoint
        def hit():
            self.value = value
            original()
        return patch.object(module,'_graph_checkpoint',side_effect=hit)

    def test_parity_and_default_disabled(self):
        self.f.j.commit('more',[claim('a',1),claim('b',2),attempt(1),attempt(2)])
        expected=self.f.oracle()
        self.assertEqual(self.drain(graph_interval=None),expected)
        self.assertEqual(self.drain(graph_interval=1),expected)
        self.assertEqual(self.drain(graph_interval=7),expected)

    def test_progress_inside_historical_transaction_rolls_back(self):
        self.f.j.commit('tries',[attempt(1),attempt(2)])
        for _ in range(2): self.step()
        prior=self.f.u.loops._load(('A','job'),self.f.opts['loop_caps'])
        original=progress._graph_checkpoint
        def hit():
            if self.f.u.loops.db.in_transaction: self.value=800
            original()
        with patch.object(progress,'_graph_checkpoint',side_effect=hit):
            self.suspended(self.step())
        self.assertEqual(self.f.u.loops._load(('A','job'),self.f.opts['loop_caps']),prior)
        self.assertEqual(self.drain(),self.f.oracle())

    def test_context_and_contradiction_final_graph_interruptions(self):
        self.f.j.commit('claims',[claim('a',1),claim('b',2)])
        expected=self.drain()
        for module in (context,contradictions,reflection):
            with self.subTest(module=module.__name__),self.spike(module):
                self.suspended(self.step())
            self.assertEqual(self.drain(),expected)

    def test_general_replay_parity(self):
        self.f.u.close(); self.f.u=MonitoredUnified(self.f.root/'graph',mode='general')
        self.f.j.commit('tries',[attempt(1),attempt(2)])
        self.assertEqual(self.drain(),self.f.oracle())

    def test_interval_scope_and_nested_restoration(self):
        seen=[]
        with graph_scope(lambda:seen.append('outer'),2):
            checkpoint()
            with graph_scope(lambda:seen.append('inner'),1): checkpoint()
            checkpoint()
            with graph_scope(lambda:seen.append('disabled'),None): checkpoint()
            checkpoint(); checkpoint()
        checkpoint()
        self.assertEqual(seen,['inner','outer','outer'])

    def test_callback_recursion_and_exception_cleanup(self):
        seen=[]
        def callback():
            seen.append(1); checkpoint(); raise RuntimeError('fixture')
        with self.assertRaisesRegex(RuntimeError,'fixture'):
            with graph_scope(callback,1): checkpoint()
        checkpoint(); self.assertEqual(seen,[1])

    def test_invalid_intervals_and_recovery(self):
        for v in (True,0,-1,1.5):
            with self.subTest(v=v),self.assertRaises(ValueError): self.step(graph_interval=v)
        self.assertEqual(self.drain(),self.f.oracle())

    def test_moderate_during_final_graph(self):
        expected=self.drain()
        with self.spike(context,300): self.suspended(self.step())
        self.assertEqual(self.g.level,'constrained')
        self.assertEqual(self.drain(),expected)
