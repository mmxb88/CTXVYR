import tempfile
import unittest
from unittest.mock import patch

from aco.anti_loop import diagnose_loops
from aco.bounded import LimitExceeded, diagnose_bounded
from aco.journal import Conflict, Journal
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task
from tests.test_anti_loop import attempt


class BoundedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])

    def report(self, at=T, **kw):
        options = dict(page_size=2, max_rows=100, max_row_bytes=10000,
                       max_total_bytes=100000, max_replay_visits=1000,
                       max_projection_entries=1000)
        options.update(kw)
        return diagnose_bounded(self.j, as_of=at, max_attempts=10,
                                max_stagnant=5, max_cycle_period=3,
                                max_receipts=20, **options)

    def parity(self, at=T, **kw):
        expected = diagnose_loops(self.j, as_of=at, max_attempts=10,
                                  max_stagnant=5, max_cycle_period=3, max_receipts=20)
        self.assertEqual(self.report(at, **kw), expected)
        self.assertFalse(expected['action_authorized'])
        return expected

    def test_pages_and_cycles(self):
        self.j.commit('a', [attempt(i, x) for i, x in enumerate('ABAB', 1)])
        for page in (1, 2, 7, 100):
            self.parity(page_size=page)
        self.assertEqual(self.parity()['items'][0]['cycle_period'], 2)

    def test_progress_no_recredit(self):
        self.j.commit('a', [task('b1', 'task:b'), task('a2', deps=['task:b'], version=2,
                                                supersedes='a1'), attempt(1)])
        self.j.commit('b', [task('b2', 'task:b', 'complete', evidence=['p1'], version=2,
                                supersedes='b1'), attempt(2)])
        self.j.commit('c', [task('b3', 'task:b', version=3, supersedes='b2'), attempt(3)])
        self.j.commit('d', [task('b4', 'task:b', 'complete', evidence=['p1'], version=4,
                                supersedes='b3'), attempt(4)])
        result = self.parity()['items'][0]
        self.assertEqual((result['structural_progress_credits'], result['stagnant_attempts']), (1, 2))

    def test_future_activation_and_expiry(self):
        end = '2026-01-03T00:00:00.000000Z'
        self.j.commit('a', [task('a2', version=2, supersedes='a1', at=LATER, expires=end),
                            attempt(1), attempt(2, at=LATER)])
        self.parity(T)
        self.parity(LATER)
        self.parity(end)
        self.j.commit('b', [event('p2', 'proof', 'evidence', proof()['value'], version=2,
                                  supersedes='p1', at=LATER)])
        self.parity(LATER)

    def test_cross_task_time_regression(self):
        self.j.commit('a', [task('b1', 'task:b'), task('a2', status='complete', version=2,
                            supersedes='a1', evidence=['p1'], at=LATER), attempt(1, at=LATER),
                            attempt(1, key='task:b'), attempt(2, at=LATER)])
        self.parity(LATER)
        self.parity(T)

    def test_row_boundary_and_no_decode_sentinel(self):
        self.parity(max_rows=3)
        with patch.object(self.j, '_decode', wraps=self.j._decode) as decode:
            with self.assertRaises(LimitExceeded):
                self.report(max_rows=2)
            self.assertEqual(decode.call_count, 2)
        self.assertFalse(self.j._db.in_transaction)
        self.parity()

    def test_byte_boundaries(self):
        db = self.j._db
        sizes = [r[0] for r in db.execute('SELECT length(CAST(id AS BLOB))+'
                    'length(CAST(business_key AS BLOB))+length(CAST(body AS BLOB))+'
                    'length(CAST(sha256 AS BLOB)) FROM events')]
        size = len('base') + sum(sizes)
        self.parity(max_row_bytes=max(sizes), max_total_bytes=size)
        with self.assertRaises(LimitExceeded):
            self.report(max_total_bytes=size-1)
        with self.assertRaises(LimitExceeded):
            self.report(max_row_bytes=max(sizes)-1)

    def test_oversized_event_not_decoded(self):
        self.j.commit('large', [event(value='x'*15000)])
        with patch.object(self.j, '_decode', wraps=self.j._decode) as decode:
            with self.assertRaises(LimitExceeded):
                self.report()
            self.assertEqual(decode.call_count, 3)
        self.assertFalse(self.j._db.in_transaction)

    def test_replay_and_projection_boundaries(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        # Current: five events, five latest keys. Receipt prefixes: 3, 4.
        # Incremental replay visits: 5 + 4, not 5 + 3 + 4.
        self.parity(max_replay_visits=9, max_projection_entries=12)
        with self.assertRaises(LimitExceeded):
            self.report(max_replay_visits=8)
        with self.assertRaises(LimitExceeded):
            self.report(max_projection_entries=11)

    def test_future_heap_meter(self):
        self.j.commit('a', [task('a2', version=2, supersedes='a1', at=LATER),
                            attempt(1), attempt(2, at=LATER)])
        # Six current events, five prefix visits, one heap activation.
        self.parity(LATER, max_replay_visits=12)
        with self.assertRaises(LimitExceeded):
            self.report(LATER, max_replay_visits=11)

    def test_conflict_parity(self):
        self.j.commit('bad', [attempt(2)])
        with self.assertRaises(Conflict) as old:
            diagnose_loops(self.j, as_of=T, max_attempts=10, max_stagnant=5,
                           max_cycle_period=3, max_receipts=20)
        with self.assertRaises(Conflict) as new:
            self.report()
        self.assertNotIsInstance(new.exception, LimitExceeded)
        self.assertEqual(str(old.exception), str(new.exception))

    def test_corrupt_event_refused(self):
        self.j._db.execute("UPDATE events SET sha256='bad' WHERE seq=1")
        with self.assertRaises(Conflict):
            self.report()
        self.assertFalse(self.j._db.in_transaction)

    def test_no_full_recover_and_read_only(self):
        self.j.commit('a', [attempt(1)])
        before = self.j.recover(as_of=T)
        changes = self.j._db.total_changes
        with patch.object(self.j, 'recover', side_effect=AssertionError('full recover')):
            first = self.report()
            self.assertEqual(first, self.report())
        self.assertEqual(self.j._db.total_changes, changes)
        self.assertEqual(self.j.recover(as_of=T), before)

    def test_empty_and_project_isolation(self):
        with Journal(self.root, 'B') as other:
            self.j = other
            self.parity()
            other.commit('empty', [])
            self.parity()
            other.commit('base', [event('o1', 'goal', 'objective'), task()])
            self.assertEqual(self.parity()['items'][0]['attempts_recorded'], 0)

    def test_invalid_limits(self):
        for name in ('page_size', 'max_rows', 'max_row_bytes', 'max_total_bytes',
                     'max_replay_visits', 'max_projection_entries'):
            for value in (0, -1, True, 1.0, 2**63):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.report(**{name: value})
