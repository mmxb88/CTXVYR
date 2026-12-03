import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.context import BudgetExceeded
from aco.incremental_loops import ReplayRequired
from aco.journal import Conflict, Journal
from aco.stability import assess_stability
from tests.test_anti_loop import attempt
from tests.test_contradictions import claim
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class ChunkedUnifiedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A'); self.addCleanup(self.j.close)
        self.u = ChunkedUnified(self.root/'cache', mode='single')
        self.addCleanup(lambda: self.u.close())
        self.j.commit('base', [event('o1','goal','objective'), proof(), task()])
        caps = SliceCaps(2, 10000, 20000, 1000, 200000)
        self.opts = dict(job='job', source_epoch='fixture', as_of=T, current_caps=caps,
            loop_caps=caps, loop_limits=dict(max_attempts=10,max_stagnant=3,max_cycle_period=3,max_receipts=20),
            context_bytes=10000, report_bytes=100000, max_attempts_per_issue=3,max_proposals=2)

    def step(self, **kw): return self.u.step(self.j, **(self.opts|kw))

    def drain(self, **kw):
        for _ in range(100):
            r = self.step(**kw)
            self.assertLessEqual(r['rows'], 4)
            self.assertFalse(r['action_authorized'])
            if r['complete']: return json.loads(r['report'])
            self.assertIsNone(r['report'])
        self.fail('did not finish')

    def oracle(self, at=T):
        ref = json.loads(assess_stability(self.j,as_of=at,context_bytes=10000,report_bytes=100000,
            max_attempts_per_issue=3,max_proposals=2,loop_limits=dict(self.opts['loop_limits'],
                page_size=2,max_rows=100,max_row_bytes=10000,max_total_bytes=100000,
                max_replay_visits=10000,max_projection_entries=10000)))
        ref.pop('history_digest'); ref.update(schema='aco-chunked-unified-v1',history_verified=False,historical=True)
        return ref

    def test_parity_and_no_partial_report(self):
        self.j.commit('more',[claim('a',1),claim('b',2),attempt(1),attempt(2)])
        expected=self.oracle()
        with patch.object(self.j,'recover',side_effect=AssertionError('full recovery')):
            self.assertEqual(self.drain(),expected)
        self.assertIn('unresolved_disagreement',expected['reasons'])

    def test_reopen_and_historical_pin(self):
        expected=self.oracle(); self.assertFalse(self.step()['complete'])
        self.u.close(); self.u=ChunkedUnified(self.root/'cache',mode='single')
        self.j.commit('next',[attempt(1)])
        self.assertEqual(self.drain(),expected)
        self.assertEqual(self.drain(job='new'),self.oracle())

    def test_different_checkpoint_even_same_cursor(self):
        orig=self.u.loops.step
        def changed(j,**kw):
            j.commit('empty',[]); return orig(j,**kw)
        with patch.object(self.u.loops,'step',side_effect=changed), self.assertRaisesRegex(Conflict,'pins differ'):
            self.step()
        with self.assertRaisesRegex(Conflict,'pins differ'): self.step()
        self.assertEqual(self.drain(job='new'),self.oracle())

    def test_general_fallback_explicit(self):
        self.j.commit('tries',[task('b1','task:b'),attempt(1,at=LATER),attempt(1,key='task:b',at=T)])
        with self.assertRaises(ReplayRequired): self.drain(as_of=LATER)
        self.u.close(); self.u=ChunkedUnified(self.root/'cache',mode='general')
        self.assertEqual(self.drain(as_of=LATER),self.oracle(LATER))

    def test_budget_and_retry(self):
        self.drain()
        with self.assertRaises(LimitExceeded): self.step(report_bytes=1)
        with self.assertRaises(BudgetExceeded): self.step(context_bytes=0)
        self.assertEqual(self.drain(),self.oracle())

    def test_invalid_historical_review_is_not_hidden(self):
        self.j.commit('review',[event('r1','review:bad','decision'),
            event('r2','review:bad','decision',version=2,supersedes='r1')])
        with self.assertRaisesRegex(Conflict,'malformed review'): self.drain()

    def test_expired_critical(self):
        self.j.commit('expiry',[event('o2','goal','objective',version=2,supersedes='o1',expires=LATER)])
        with self.assertRaisesRegex(Conflict,'critical entry unavailable'): self.drain(as_of=LATER)

    def test_interrupt_resume(self):
        self.step()
        with patch.object(self.u.loops,'step',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.step()
        self.assertEqual(self.drain(),self.oracle())
