import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.anti_loop import diagnose_loops
from aco.bounded import LimitExceeded
from aco.incremental_loops import IncrementalLoops, ReplayRequired
from aco.journal import Conflict, Journal
from tests.test_anti_loop import attempt
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class IncrementalLoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.path = self.root / 'loops.sqlite'
        self.c = IncrementalLoops(self.path)
        self.addCleanup(self.c.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])
        self.opts = dict(source_epoch='fixture', as_of=T, max_attempts=6,
                         max_stagnant=3, max_cycle_period=3, max_receipts=50,
                         page_size=2, max_delta_rows=100, max_row_bytes=10000,
                         max_delta_bytes=100000, max_state_bytes=100000,
                         max_entries=1000, max_replay_visits=1000,
                         max_projection_entries=1000)

    def read(self, **kw):
        return self.c.advance(self.j, **dict(self.opts, **kw))

    def oracle(self, **kw):
        opt = dict(self.opts, **kw)
        return diagnose_loops(self.j, **{k: opt[k] for k in ('as_of', 'max_attempts', 'max_stagnant', 'max_cycle_period', 'max_receipts')})

    def parity(self, result, **kw):
        self.assertEqual(result['report'], self.oracle(**kw))
        self.assertFalse(result['report']['action_authorized'])
        return result['report']['items'][0]

    def saved(self):
        return self.c.db.execute('SELECT payload,checksum FROM loops_v1 WHERE project=?', ('A',)).fetchone()

    def test_suffix_and_cycle_tail(self):
        self.parity(self.read())
        for n, action in enumerate('ABCABCABCABC', 1):
            self.j.commit('cp'+str(n), [attempt(n, action)])
            with patch.object(self.j, '_decode', wraps=self.j._decode) as decoder:
                result = self.read(max_delta_rows=1)
                self.assertEqual(decoder.call_count, 1)
            self.assertEqual(result['delta_rows'], 1)
            row = self.parity(result)
        self.assertEqual(row['cycle_period'], 3)
        self.assertEqual(row['attempts_recorded'], 12)
        import json
        state = json.loads(self.saved()[0])
        self.assertEqual(len(state['tracks']['task:a']['actions']), 6)
        self.assertFalse(any(k.startswith('attempt:') for k in state['latest']))

    def test_reopen_and_empty_checkpoint(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        self.parity(self.read())
        self.j.commit('empty', [])
        c = IncrementalLoops(self.path)
        self.addCleanup(c.close)
        with patch.object(self.j, '_decode', side_effect=AssertionError('decoded old row')):
            result = c.advance(self.j, **self.opts)
        self.assertEqual(result['delta_rows'], 0)
        self.parity(result)

    def test_progress_no_recredit(self):
        self.j.commit('a', [task('b1', 'task:b'), task('a2', deps=['task:b'], version=2, supersedes='a1'), attempt(1)])
        self.parity(self.read())
        self.j.commit('b', [task('b2', 'task:b', 'complete', evidence=['p1'], version=2, supersedes='b1'), attempt(2)])
        self.assertEqual(self.parity(self.read())['structural_progress_credits'], 1)
        self.j.commit('c', [task('b3', 'task:b', 'pending', version=3, supersedes='b2'), attempt(3)])
        self.parity(self.read())
        self.j.commit('d', [task('b4', 'task:b', 'complete', evidence=['p1'], version=4, supersedes='b3'), attempt(4)])
        row = self.parity(self.read())
        self.assertEqual((row['structural_progress_credits'], row['stagnant_attempts']), (1, 2))

    def test_future_nonreceipt_and_expiry(self):
        self.j.commit('a', [task('a2', status='complete', evidence=['p1'], version=2, supersedes='a1', at=LATER), attempt(1)])
        self.parity(self.read())
        self.j.commit('b', [attempt(2, at=LATER)])
        self.assertEqual(self.parity(self.read(as_of=LATER), as_of=LATER)['status'], 'task_complete')
        self.j.commit('c', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1', at=LATER)])
        self.assertEqual(self.parity(self.read(as_of=LATER), as_of=LATER)['status'], 'task_unavailable')

    def test_future_receipt_requires_replay(self):
        self.j.commit('a', [attempt(1, at=LATER)])
        self.parity(self.read())
        before = self.saved()
        with self.assertRaises(ReplayRequired):
            self.read(as_of=LATER)
        self.assertEqual(before, self.saved())
        fresh = IncrementalLoops(self.root/'fresh.sqlite')
        self.addCleanup(fresh.close)
        self.parity(fresh.advance(self.j, **dict(self.opts, as_of=LATER)), as_of=LATER)

    def test_backdated_receipt_requires_replay(self):
        self.parity(self.read(as_of=LATER), as_of=LATER)
        self.j.commit('a', [attempt(1, at=T)])
        before = self.saved()
        with self.assertRaises(ReplayRequired):
            self.read(as_of=LATER)
        self.assertEqual(before, self.saved())

    def test_bootstrap_cross_task_time_regression(self):
        self.j.commit('a', [task('b1', 'task:b'), attempt(1, at=LATER), attempt(1, key='task:b', at=T)])
        self.parity(self.read(as_of=LATER), as_of=LATER)

    def test_limits_and_rollback(self):
        self.parity(self.read())
        before = self.saved()
        self.j.commit('a', [attempt(1), attempt(2)])
        for kw in (dict(max_delta_rows=1), dict(max_row_bytes=1), dict(max_delta_bytes=1), dict(max_entries=1), dict(max_state_bytes=1), dict(max_replay_visits=1), dict(max_projection_entries=1)):
            with self.subTest(kw=kw), self.assertRaises(LimitExceeded):
                self.read(**kw)
            self.assertEqual(before, self.saved())
            self.assertFalse(self.c.db.in_transaction)
            self.assertFalse(self.j._db.in_transaction)
        with self.assertRaises(Conflict):
            self.read(max_receipts=1)
        self.assertEqual(before, self.saved())
        self.parity(self.read())
        with self.assertRaises(Conflict):
            self.read(max_receipts=1)

    def test_malformed_and_gap(self):
        self.parity(self.read())
        before = self.saved()
        self.j.commit('bad', [attempt(2)])
        with self.assertRaises(Conflict):
            self.read()
        with self.assertRaises(Conflict):
            self.oracle()
        self.assertEqual(before, self.saved())

    def test_identity_period_and_corruption(self):
        self.parity(self.read(as_of=LATER), as_of=LATER)
        before = self.saved()
        for kw in (dict(as_of=LATER, max_cycle_period=2), dict(as_of=T)):
            with self.assertRaises(ReplayRequired):
                self.read(**kw)
        with self.assertRaises(Conflict):
            self.read(as_of=LATER, source_epoch='new')
        self.assertEqual(before, self.saved())
        self.c.db.execute("UPDATE loops_v1 SET checksum='bad'")
        with self.assertRaises(Conflict):
            self.read(as_of=LATER)

    def test_project_isolation_and_parameter_change(self):
        self.j.commit('a', [attempt(1), attempt(2)])
        self.parity(self.read())
        self.parity(self.read(max_stagnant=2, max_attempts=2), max_stagnant=2, max_attempts=2)
        with Journal(self.root, 'B') as other:
            other.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])
            result = self.c.advance(other, **self.opts)
            self.assertEqual(result['report']['items'][0]['attempts_recorded'], 0)
        self.parity(self.read())

    def test_publish_failure_preserves_cache(self):
        self.parity(self.read())
        before = self.saved()
        self.j.commit('a', [attempt(1)])
        self.c.db.execute("CREATE TRIGGER reject_update BEFORE UPDATE ON loops_v1 BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.read()
        self.assertEqual(before, self.saved())
        self.c.db.execute('DROP TRIGGER reject_update')
        self.parity(self.read())
