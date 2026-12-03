import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.incremental import IncrementalProjection
from aco.journal import Conflict, Journal
from tests.test_journal import T, LATER, event, proof


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.path = self.root / 'projection.sqlite'
        self.c = IncrementalProjection(self.path)
        self.addCleanup(self.c.close)
        self.opts = dict(source_epoch='fixture-1', as_of=T, page_size=2,
                         max_delta_rows=100, max_row_bytes=10000,
                         max_delta_bytes=100000, max_state_bytes=100000,
                         max_entries=100)

    def read(self, **kw):
        return self.c.advance(self.j, **dict(self.opts, **kw))

    def parity(self, result, at=T):
        expected = self.j.recover(as_of=at)
        for key in ('project', 'checkpoint', 'cursor', 'current', 'unsupported_fact_ids'):
            self.assertEqual(result[key], expected[key], key)
        self.assertFalse(result['action_authorized'])
        self.assertFalse(result['truth_verified'])

    def test_suffix_only(self):
        self.j.commit('base', [event(), proof()])
        self.parity(self.read())
        self.j.commit('new', [event('x', 'other')])
        with patch.object(self.j, '_decode', wraps=self.j._decode) as decode:
            r = self.read(max_delta_rows=1)
            self.assertEqual(decode.call_count, 1)
        self.assertEqual(r['delta_rows'], 1)
        self.parity(r)

    def test_reopen_no_decode(self):
        self.j.commit('base', [event()])
        self.read()
        other = IncrementalProjection(self.path)
        self.addCleanup(other.close)
        with patch.object(self.j, '_decode', side_effect=AssertionError('old row decoded')):
            r = other.advance(self.j, **self.opts)
        self.assertEqual(r['delta_rows'], 0)
        self.parity(r)

    def test_revision_and_expiry(self):
        self.j.commit('base', [event(), proof()])
        self.read()
        self.j.commit('revision', [event('f2', kind='fact', evidence=['p1'], version=2, supersedes='h1', expires=LATER)])
        self.parity(self.read())
        r = self.read(as_of=LATER)
        self.parity(r, LATER)
        self.assertNotIn('h1', [e['id'] for e in r['current']])

    def test_future_activation(self):
        self.j.commit('base', [event(), event('h2', version=2, supersedes='h1', at=LATER)])
        self.parity(self.read())
        r = self.read(as_of=LATER)
        self.parity(r, LATER)
        self.assertEqual(r['delta_rows'], 0)

    def test_proof_revision(self):
        self.j.commit('base', [proof(), event(kind='fact', evidence=['p1'])])
        self.read()
        self.j.commit('revision', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        r = self.read()
        self.parity(r)
        self.assertEqual(r['unsupported_fact_ids'], ['h1'])

    def test_budget_rollback(self):
        self.j.commit('base', [event()])
        self.read()
        self.j.commit('next', [event('x', 'x'), event('y', 'y')])
        for kw in (dict(max_delta_rows=1), dict(max_row_bytes=1), dict(max_entries=1), dict(max_state_bytes=1), dict(max_delta_bytes=1)):
            with self.subTest(kw=kw), self.assertRaises(LimitExceeded):
                self.read(**kw)
            self.assertFalse(self.c.db.in_transaction)
            self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.read()['delta_rows'], 2)

    def test_clock_and_epoch(self):
        self.read(as_of=LATER)
        with self.assertRaises(Conflict):
            self.read()
        with self.assertRaises(Conflict):
            self.read(as_of=LATER, source_epoch='new')
        self.parity(self.read(as_of=LATER), LATER)

    def test_corruption(self):
        self.read()
        self.c.db.execute("UPDATE projection_v1 SET checksum='bad'")
        with self.assertRaises(Conflict):
            self.read()

    def test_project_isolation(self):
        self.j.commit('base', [event()])
        self.read()
        with Journal(self.root, 'B') as other:
            other.commit('base', [event(value='B')])
            result = self.c.advance(other, **self.opts)
            self.assertEqual(result['current'][0]['value'], 'B')
        self.parity(self.read())

    def test_checkpoint_and_boundary(self):
        self.j.commit('base', [event()])
        self.read()
        self.j.commit('empty', [])
        r = self.read()
        self.parity(r)
        self.assertEqual(r['delta_rows'], 0)
        self.j._db.execute("UPDATE events SET sha256='bad' WHERE seq=1")
        with self.assertRaises(Conflict):
            self.read()

    def test_interrupted_delta(self):
        self.j.commit('base', [event()])
        self.read()
        self.j.commit('next', [event('x', 'x')])
        with patch.object(self.j, '_decode', side_effect=RuntimeError('synthetic interruption')):
            with self.assertRaises(RuntimeError):
                self.read()
        self.assertEqual(self.read()['delta_rows'], 1)
