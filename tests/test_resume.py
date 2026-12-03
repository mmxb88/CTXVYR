import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from aco.resume import ResumeCache
from aco.journal import Journal, Conflict
from aco.bounded import LimitExceeded
from aco.stability import assess_stability
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(), task()])
        self.path = self.root / 'cache.sqlite'
        self.c = ResumeCache(self.path)
        self.addCleanup(self.c.close)
        self.opts = dict(as_of=T, context_bytes=100000, report_bytes=100000,
            loop_limits=dict(page_size=2, max_rows=100, max_row_bytes=10000,
                max_total_bytes=100000, max_replay_visits=1000, max_projection_entries=1000,
                max_attempts=10, max_stagnant=5, max_cycle_period=3, max_receipts=20),
            max_attempts_per_issue=3, max_proposals=2)

    def read(self, **kw):
        opts = dict(self.opts, **kw)
        return self.c.assess(self.j, cache_bytes=100000, **opts)

    def test_parity_and_hit(self):
        expected = assess_stability(self.j, **self.opts)
        self.assertEqual(self.read(), expected)
        with patch('aco.resume.assess_stability', side_effect=AssertionError('cache miss')):
            self.assertEqual(self.read(), expected)

    def test_reopen(self):
        expected = self.read()
        other = ResumeCache(self.path)
        self.addCleanup(other.close)
        with patch('aco.resume.assess_stability', side_effect=AssertionError('cache miss')):
            self.assertEqual(other.assess(self.j, cache_bytes=100000, **self.opts), expected)

    def test_time_change(self):
        self.read()
        self.assertEqual(self.read(as_of=LATER), assess_stability(self.j, **dict(self.opts, as_of=LATER)))

    def test_checkpoint_change(self):
        self.read()
        self.j.commit('next', [event('h1', 'guess', 'hypothesis')])
        self.assertEqual(self.read(), assess_stability(self.j, **self.opts))

    def test_policy_change(self):
        self.read()
        self.assertEqual(self.read(max_proposals=0), assess_stability(self.j, **dict(self.opts, max_proposals=0)))

    def test_corruption(self):
        self.read()
        self.c.db.execute("UPDATE resume_v1 SET checksum='bad'")
        with self.assertRaises(Conflict):
            self.read()

    def test_budget(self):
        expected = self.read()
        with self.assertRaises(LimitExceeded):
            self.c.assess(self.j, cache_bytes=len(expected)-1, **self.opts)
        self.assertEqual(self.read(), expected)

    def test_isolation(self):
        self.read()
        with Journal(self.root, 'B') as other:
            self.assertEqual(self.c.assess(other, cache_bytes=100000, **self.opts), assess_stability(other, **self.opts))
        self.assertEqual(self.read(), assess_stability(self.j, **self.opts))

    def test_failure_preserves_previous(self):
        expected = self.read()
        with patch('aco.resume.assess_stability', side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):
                self.read(as_of=LATER)
        with patch('aco.resume.assess_stability', side_effect=AssertionError('cache miss')):
            self.assertEqual(self.read(), expected)
