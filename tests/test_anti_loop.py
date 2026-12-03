import tempfile
import unittest

from aco.anti_loop import diagnose_loops
from aco.journal import Conflict, Journal, digest
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


def attempt(n, action='A', key='task:a', **kw):
    return event('attempt-' + key + '-' + str(n),
                 'attempt:' + digest(key) + ':' + str(n), 'decision',
                 {'task': key, 'ordinal': n, 'action': action}, **kw)


class AntiLoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])

    def report(self, at=T, **kw):
        options = dict(max_attempts=10, max_stagnant=5, max_cycle_period=3, max_receipts=20)
        options.update(kw)
        return diagnose_loops(self.j, as_of=at, **options)

    def row(self, key='task:a', **kw):
        return next(r for r in self.report(**kw)['items'] if r['task'] == key)

    def test_empty_and_advisory(self):
        self.assertEqual(self.row()['status'], 'no_loop_signal')
        self.assertFalse(self.report()['action_authorized'])

    def test_repeated_action(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        self.assertEqual(self.row()['cycle_period'], 1)
        self.assertIn('repeated_action', self.row()['signals'])

    def test_two_and_three_step_cycles(self):
        self.j.commit('a', [attempt(i, x) for i, x in enumerate('ABAB', 1)])
        self.assertEqual(self.row()['cycle_period'], 2)
        self.j.commit('b', [attempt(i, x) for i, x in enumerate('XYZXYZ', 5)])
        self.assertEqual(self.row()['cycle_period'], 3)
        self.assertIsNone(self.row(max_cycle_period=2)['cycle_period'])

    def test_distinct_actions_can_stagnate(self):
        self.j.commit('a', [attempt(i, x) for i, x in enumerate('ABC', 1)])
        r = self.row(max_stagnant=3)
        self.assertIsNone(r['cycle_period'])
        self.assertIn('stagnation_limit_reached', r['signals'])

    def test_idempotent_and_empty_checkpoint(self):
        self.j.commit('a', [attempt(1)])
        self.j.commit('a', [attempt(1)])
        self.j.commit('b', [attempt(1)])
        self.j.commit('c', [])
        self.assertEqual(self.row()['attempts_recorded'], 1)

    def test_revision_does_not_reset_lifetime(self):
        self.j.commit('a', [attempt(1), task('a2', status='pending', version=2, supersedes='a1'), attempt(2, 'B')])
        self.assertIn('attempt_limit_reached', self.row(max_attempts=2)['signals'])

    def test_structural_progress_and_no_recredit(self):
        self.j.commit('a', [task('b1', 'task:b'), task('a2', deps=['task:b'], version=2, supersedes='a1'), attempt(1)])
        self.j.commit('b', [task('b2', 'task:b', 'complete', evidence=['p1'], version=2, supersedes='b1'), attempt(2)])
        r = self.row()
        self.assertEqual((r['structural_progress_credits'], r['stagnant_attempts']), (1, 0))
        self.j.commit('c', [task('b3', 'task:b', 'pending', version=3, supersedes='b2'), attempt(3)])
        self.j.commit('d', [task('b4', 'task:b', 'complete', evidence=['p1'], version=4, supersedes='b3'), attempt(4)])
        r = self.row()
        self.assertEqual((r['structural_progress_credits'], r['stagnant_attempts'], r['attempts_recorded']), (1, 2, 4))

    def test_new_dependency_not_credited(self):
        self.j.commit('a', [attempt(1), task('b1', 'task:b', 'complete', evidence=['p1']),
                            task('a2', deps=['task:b'], version=2, supersedes='a1'), attempt(2)])
        self.assertEqual(self.row()['structural_progress_credits'], 0)

    def test_complete_and_invalidated(self):
        self.j.commit('a', [attempt(1), task('a2', status='complete', evidence=['p1'], version=2, supersedes='a1'), attempt(2)])
        self.assertEqual(self.row()['status'], 'task_complete')
        self.j.commit('b', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        self.assertEqual(self.row()['status'], 'task_unavailable')

    def test_gap_and_missing_task(self):
        self.j.commit('a', [attempt(2)])
        with self.assertRaises(Conflict):
            self.report()
        with Journal(self.root, 'B') as j:
            j.commit('a', [attempt(1)])
            with self.assertRaises(Conflict):
                diagnose_loops(j, as_of=T, max_attempts=2, max_stagnant=2, max_cycle_period=2, max_receipts=2)

    def test_malformed_receipt_and_future_visibility(self):
        self.j.commit('a', [attempt(1), event('bad', 'attempt:bad', 'decision', {}, at=LATER)])
        self.assertEqual(self.row()['attempts_recorded'], 1)
        with self.assertRaises(Conflict):
            self.report(at=LATER)

    def test_clock_regression(self):
        self.j.commit('a', [attempt(1, at=LATER), attempt(2, at=T)])
        with self.assertRaises(Conflict):
            self.report(at=LATER)

    def test_receipt_budget_and_invalid_parameters(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        with self.assertRaises(Conflict):
            self.report(max_receipts=1)
        for name in ('max_attempts', 'max_stagnant', 'max_cycle_period', 'max_receipts'):
            for v in (0, -1, True, 1.5):
                with self.subTest(name=name, value=v), self.assertRaises(ValueError):
                    self.report(**{name: v})

    def test_snapshot_determinism_isolation(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        before = self.j.recover(as_of=T)
        class Once:
            calls = 0
            def recover(inner, *, as_of):
                inner.calls += 1
                if inner.calls != 1:
                    raise AssertionError('multiple snapshots')
                return before
        snap = Once()
        result = diagnose_loops(snap, as_of=T, max_attempts=10, max_stagnant=5, max_cycle_period=3, max_receipts=20)
        self.assertEqual(result, self.report())
        self.assertEqual(snap.calls, 1)
        self.assertEqual(before, self.j.recover(as_of=T))
        with Journal(self.root, 'B') as j:
            j.commit('base', [event('o1', 'goal', 'objective'), task()])
            result = diagnose_loops(j, as_of=T, max_attempts=10, max_stagnant=5, max_cycle_period=3, max_receipts=20)
            self.assertEqual(result['items'][0]['attempts_recorded'], 0)
