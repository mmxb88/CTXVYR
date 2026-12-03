import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.context import BudgetExceeded
from aco.incremental_loops import ReplayRequired
from aco.journal import Conflict, Journal
from aco.stability import assess_stability
from aco.unified import UnifiedDiagnostics
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task
from tests.test_contradictions import claim
from tests.test_anti_loop import attempt


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.u = UnifiedDiagnostics(self.root / 'cache')
        self.addCleanup(self.u.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])
        self.p = dict(source_epoch='fixture', as_of=T, page_size=2, max_delta_rows=100,
            max_row_bytes=10000, max_delta_bytes=100000, max_state_bytes=100000, max_entries=1000)
        self.l = dict(max_attempts=10, max_stagnant=5, max_cycle_period=3,
            max_receipts=50, max_replay_visits=1000, max_projection_entries=1000)

    def raw(self, **kw):
        args = dict(projection_limits=self.p, loop_limits=self.l, context_bytes=10000,
                    report_bytes=100000, max_attempts_per_issue=3, max_proposals=2)
        return self.u.advance(self.j, **dict(args, **kw))

    def saved(self, project='A'):
        return self.u.last_report(project, report_bytes=100000)

    def parity(self, raw, at=T, context_bytes=10000):
        ref = json.loads(assess_stability(self.j, as_of=at, context_bytes=context_bytes,
            report_bytes=100000, max_attempts_per_issue=3, max_proposals=2,
            loop_limits=dict(self.l, page_size=2, max_rows=100,
                             max_row_bytes=10000, max_total_bytes=100000)))
        actual = json.loads(raw)
        self.assertFalse(actual.pop('history_verified'))
        self.assertEqual(actual.pop('schema'), 'aco-unified-v1')
        ref.pop('schema'); ref.pop('history_digest')
        self.assertEqual(actual, ref)
        return actual

    def test_initial_parity_and_publish(self):
        self.assertIsNone(self.saved())
        raw = self.raw()
        self.parity(raw)
        self.assertEqual(self.saved(), raw)
        self.assertEqual(self.raw(), raw)

    def test_suffix_no_full_read_and_loop_context_parity(self):
        self.raw()
        self.j.commit('tries', [attempt(i, a) for i, a in enumerate('ABAB', 1)])
        with patch.object(self.j, 'recover', side_effect=AssertionError('full history')), \
             patch.object(self.j, '_decode', wraps=self.j._decode) as decode:
            raw = self.raw(projection_limits=dict(self.p, max_delta_rows=4))
            self.assertEqual(decode.call_count, 8)
        self.assertIn('loop_signal', self.parity(raw)['reasons'])
        with patch.object(self.j, '_decode', side_effect=AssertionError('old decode')):
            self.assertEqual(self.raw(), raw)

    def test_conflicts_even_with_context_omissions(self):
        self.j.commit('claims', [claim('a', 1), claim('b', 2)])
        # Choose a small but sufficient context on this new fixture.
        for n in range(200, 2500):
            try:
                raw = self.raw(context_bytes=n)
                break
            except BudgetExceeded:
                continue
        else:
            self.fail('no adequate budget')
        r = self.parity(raw, context_bytes=n)
        self.assertIn('unresolved_disagreement', r['reasons'])
        self.assertIn('context_omissions', r['reasons'])

    def test_proof_replacement(self):
        self.j.commit('done', [task('a2', status='complete', evidence=['p1'], version=2, supersedes='a1')])
        self.parity(self.raw())
        self.j.commit('replacement', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        r = self.parity(self.raw())
        self.assertIn('task_blocked_or_review_required', r['reasons'])

    def test_cross_diagnostic_snapshot_mismatch(self):
        before = self.raw()
        orig = self.u.loops.advance
        def changed(j, **kw):
            j.commit('extra', [])
            return orig(j, **kw)
        with patch.object(self.u.loops, 'advance', side_effect=changed), self.assertRaisesRegex(Conflict, 'snapshot mismatch'):
            self.raw()
        self.assertEqual(self.saved(), before)
        self.parity(self.raw())

    def test_source_changes_after_both_diagnostics(self):
        before = self.raw()
        orig = self.u.loops.advance
        def changed(j, **kw):
            result = orig(j, **kw)
            j.commit('extra', [])
            return result
        with patch.object(self.u.loops, 'advance', side_effect=changed), self.assertRaisesRegex(Conflict, 'source changed'):
            self.raw()
        self.assertEqual(self.saved(), before)
        self.parity(self.raw())

    def test_task_projection_mismatch(self):
        before = self.raw()
        orig = self.u.loops.advance
        def changed(j, **kw):
            r = orig(j, **kw)
            r['report']['items'][0]['effective'] = 'complete'
            return r
        with patch.object(self.u.loops, 'advance', side_effect=changed), self.assertRaisesRegex(Conflict, 'task projection mismatch'):
            self.raw()
        self.assertEqual(self.saved(), before)

    def test_replay_required_no_publication(self):
        before = self.raw(projection_limits=dict(self.p, as_of=LATER))
        self.j.commit('late', [attempt(1, at=T)])
        with self.assertRaises(ReplayRequired):
            self.raw(projection_limits=dict(self.p, as_of=LATER))
        self.assertEqual(self.saved(), before)
        self.assertFalse(self.u.db.in_transaction)

    def test_budget_exact_and_partial_cache(self):
        before = self.raw()
        self.assertEqual(self.raw(report_bytes=len(before)), before)
        with self.assertRaises(LimitExceeded):
            self.raw(report_bytes=len(before)-1)
        self.j.commit('next', [attempt(1)])
        with self.assertRaises(LimitExceeded):
            self.raw(loop_limits=dict(self.l, max_projection_entries=1))
        self.assertEqual(self.saved(), before)
        self.parity(self.raw())
        with self.assertRaises(LimitExceeded):
            self.u.last_report('A', report_bytes=1)

    def test_failed_publication_and_recovery(self):
        before = self.raw()
        self.j.commit('next', [attempt(1)])
        self.u.db.execute("CREATE TRIGGER deny_publish BEFORE UPDATE ON unified_v1 BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw()
        self.assertEqual(self.saved(), before)
        self.assertFalse(self.j._db.in_transaction)
        self.assertFalse(self.u.db.in_transaction)
        self.u.db.execute('DROP TRIGGER deny_publish')
        with patch.object(self.j, '_decode', side_effect=AssertionError('old decode')):
            raw = self.raw()
        self.parity(raw)

    def test_reopen_and_isolation(self):
        first = self.raw()
        second = UnifiedDiagnostics(self.root / 'cache')
        self.addCleanup(second.close)
        self.assertEqual(second.last_report('A', report_bytes=100000), first)
        with Journal(self.root, 'B') as b:
            r = json.loads(second.advance(b, projection_limits=self.p, loop_limits=self.l,
                context_bytes=10000, report_bytes=100000, max_attempts_per_issue=3, max_proposals=2))
            self.assertEqual(r['project'], 'B')
            self.assertIn('no_tasks', r['reasons'])
        self.assertEqual(self.saved(), first)

    def test_corrupt_saved_report_and_generation(self):
        self.raw()
        with self.assertRaises(Conflict):
            self.raw(projection_limits=dict(self.p, source_epoch='different'))
        self.u.db.execute("UPDATE unified_v1 SET checksum='bad'")
        with self.assertRaisesRegex(Conflict, 'integrity'):
            self.saved()
        self.assertFalse(self.u.db.in_transaction)

    def test_future_knowledge_and_clock(self):
        self.j.commit('future', [claim('a', 1), claim('b', 2, at=LATER)])
        self.parity(self.raw())
        raw = self.raw(projection_limits=dict(self.p, as_of=LATER))
        self.assertIn('unresolved_disagreement', self.parity(raw, at=LATER)['reasons'])
        with self.assertRaises(Conflict):
            self.raw()
        self.assertEqual(self.saved(), raw)
