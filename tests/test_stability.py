import json
import tempfile
import unittest
from unittest.mock import patch

from aco.bounded import LimitExceeded, diagnose_bounded
from aco.context import BudgetExceeded, build_context
from aco.journal import Conflict, Journal, canonical
from aco.stability import assess_stability
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task
from tests.test_contradictions import claim
from tests.test_anti_loop import attempt


class StabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])
        self.limits = dict(page_size=2, max_rows=100, max_row_bytes=10000,
            max_total_bytes=100000, max_replay_visits=1000, max_projection_entries=1000,
            max_attempts=10, max_stagnant=5, max_cycle_period=3, max_receipts=20)

    def raw(self, **kw):
        opts = dict(as_of=T, context_bytes=100000, report_bytes=100000,
                    loop_limits=self.limits, max_attempts_per_issue=3, max_proposals=2)
        opts.update(kw)
        return assess_stability(self.j, **opts)

    def test_clean_advisory_not_truth_or_permission(self):
        r = json.loads(self.raw())
        self.assertEqual(r['status'], 'no_detected_signal')
        self.assertFalse(r['action_authorized'])
        self.assertFalse(r['truth_verified'])
        self.assertEqual(r['context'], json.loads(build_context(self.j, as_of=T, budget_bytes=100000)))
        self.assertEqual(r['loops'], diagnose_bounded(self.j, as_of=T, **self.limits))

    def test_conflict_survives_context_omission(self):
        self.j.commit('claims', [claim('a', 'up'), claim('b', 'down')])
        # Find a fixture budget admitting critical entries, not both claims.
        for budget in range(100, 2000):
            try:
                context = json.loads(build_context(self.j, as_of=T, budget_bytes=budget))
            except BudgetExceeded:
                continue
            if not any(e['key'].startswith('claim:') for e in context['entries']):
                break
        else:
            self.fail('fixture has no critical-only context')
        r = json.loads(self.raw(context_bytes=budget))
        self.assertIn('unresolved_disagreement', r['reasons'])
        self.assertIn('context_omissions', r['reasons'])
        self.assertEqual(r['reflection']['items'][0]['resolution'], 'unresolved')

    def test_loop_signal(self):
        self.j.commit('attempts', [attempt(i, a) for i, a in enumerate('ABAB', 1)])
        r = json.loads(self.raw())
        self.assertIn('loop_signal', r['reasons'])
        self.assertEqual(r['loops']['items'][0]['cycle_period'], 2)

    def test_invalidated_completion(self):
        self.j.commit('done', [task('a2', status='complete', version=2, supersedes='a1', evidence=['p1'])])
        self.j.commit('new', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        r = json.loads(self.raw())
        self.assertIn('task_blocked_or_review_required', r['reasons'])
        self.assertEqual(r['progress']['tasks'][0]['effective'], 'review_required')

    def test_output_exact_boundary(self):
        raw = self.raw()
        self.assertEqual(self.raw(report_bytes=len(raw)), raw)
        with self.assertRaises(LimitExceeded):
            self.raw(report_bytes=len(raw)-1)

    def test_input_and_critical_limits(self):
        with self.assertRaises(LimitExceeded):
            self.raw(loop_limits=dict(self.limits, max_rows=2))
        with self.assertRaises(BudgetExceeded):
            self.raw(context_bytes=0)
        self.assertFalse(self.j._db.in_transaction)

    def test_changed_snapshot_rejected(self):
        def changed(journal, **kw):
            journal.commit('concurrent', [])
            return diagnose_bounded(journal, **kw)
        with patch('aco.stability.diagnose_bounded', side_effect=changed):
            with self.assertRaisesRegex(Conflict, 'snapshot identity changed'):
                self.raw()

    def test_read_only_deterministic_no_full_recovery(self):
        changes = self.j._db.total_changes
        with patch.object(self.j, 'recover', side_effect=AssertionError('full recovery')):
            first = self.raw()
            self.assertEqual(first, self.raw(loop_limits=dict(self.limits, page_size=1)))
        self.assertEqual(first, canonical(json.loads(first)).encode('ascii'))
        self.assertEqual(self.j._db.total_changes, changes)

    def test_future_claims_not_visible(self):
        self.j.commit('claims', [claim('a', 'up'), claim('b', 'down', at=LATER)])
        self.assertNotIn('unresolved_disagreement', json.loads(self.raw())['reasons'])
        self.assertIn('unresolved_disagreement', json.loads(self.raw(as_of=LATER))['reasons'])

    def test_project_isolation_and_empty(self):
        with Journal(self.root, 'B') as other:
            r = json.loads(assess_stability(other, as_of=T, context_bytes=100000,
                report_bytes=100000, loop_limits=self.limits, max_attempts_per_issue=3, max_proposals=2))
        self.assertEqual(r['project'], 'B')
        self.assertIn('no_active_objective', r['reasons'])
        self.assertIn('no_tasks', r['reasons'])
        self.assertEqual(r['context']['entries'], [])

    def test_bad_parameters(self):
        for opts in (dict(report_bytes=True), dict(context_bytes=-1),
                     dict(loop_limits=dict(self.limits, extra=1)), dict(max_proposals=-1)):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.raw(**opts)
