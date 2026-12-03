import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.compact_diagnostics import assess_compact
from aco.context import BudgetExceeded, build_context
from aco.contradictions import project_contradictions
from aco.incremental import IncrementalProjection
from aco.journal import Conflict, Journal
from aco.progress import project_progress
from aco.reflection import plan_reflection
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task
from tests.test_contradictions import claim
from tests.test_reflection import receipt


class CompactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.c = IncrementalProjection(self.root / 'compact.sqlite')
        self.addCleanup(self.c.close)
        self.opts = dict(source_epoch='fixture', as_of=T, page_size=2,
            max_delta_rows=100, max_row_bytes=10000, max_delta_bytes=100000,
            max_state_bytes=100000, max_entries=100)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof(),
                              task(), claim('a', 1), claim('b', 2)])

    def read(self, at=T, **kw):
        options = dict(self.opts, as_of=at)
        options.update(kw.pop('projection_limits', {}))
        args = dict(projection_limits=options, context_bytes=10000,
                    report_bytes=100000, max_attempts_per_issue=2, max_proposals=3)
        return json.loads(assess_compact(self.c, self.j, **dict(args, **kw)))

    def parity(self, r, at=T):
        self.assertEqual(r['context'], json.loads(build_context(self.j, as_of=at, budget_bytes=10000)))
        self.assertEqual(r['progress'], project_progress(self.j, as_of=at))
        self.assertEqual(r['contradictions'], project_contradictions(self.j, as_of=at))
        self.assertEqual(r['reflection'], plan_reflection(self.j, as_of=at,
                              max_attempts_per_issue=2, max_proposals=3))
        for key in ('loops_evaluated', 'history_verified', 'action_authorized', 'truth_verified'):
            self.assertIs(r[key], False)
        self.assertEqual(r['coverage'], 'current_only')

    def test_initial_parity(self):
        self.parity(self.read())

    def test_delta_no_full_recovery(self):
        self.read()
        self.j.commit('rev', [claim('b2', 3, key='claim:b', version=2, supersedes='b')])
        with patch.object(self.j, 'recover', side_effect=AssertionError('full recovery')), \
             patch.object(self.j, '_decode', wraps=self.j._decode) as decode:
            r = self.read(projection_limits={'max_delta_rows': 1})
            self.assertEqual(decode.call_count, 1)
        self.assertEqual(r['delta_rows'], 1)
        self.parity(r)

    def test_no_delta_future_activation(self):
        self.j.commit('future', [claim('b2', 1, key='claim:b', version=2, supersedes='b', at=LATER)])
        self.parity(self.read())
        with patch.object(self.j, '_decode', side_effect=AssertionError('old decode')):
            r = self.read(LATER)
        self.parity(r, LATER)
        self.assertEqual(r['delta_rows'], 0)
        self.assertEqual(r['contradictions']['disagreements'], [])

    def test_proof_replacement_and_task_invalidation(self):
        self.j.commit('done', [task('a2', status='complete', version=2, supersedes='a1', evidence=['p1'])])
        self.parity(self.read())
        self.j.commit('proof2', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        r = self.read()
        self.parity(r)
        self.assertEqual(r['progress']['tasks'][0]['effective'], 'review_required')

    def test_receipts_and_new_basis(self):
        first = self.read()['reflection']['items'][0]
        self.j.commit('receipt', [receipt(first)])
        r = self.read()
        self.parity(r)
        self.assertEqual(r['reflection']['items'][0]['status'], 'await_new_basis')
        self.j.commit('rev', [claim('b2', 3, key='claim:b', version=2, supersedes='b')])
        r = self.read()
        self.parity(r)
        self.assertEqual(r['reflection']['items'][0]['attempts_recorded'], 1)

    def test_revised_receipt_rejected(self):
        first = self.read()['reflection']['items'][0]
        self.j.commit('receipt', [receipt(first)])
        self.j.commit('bad', [receipt(first, 'r2', version=2, supersedes='r1')])
        with self.assertRaises(Conflict):
            self.read()
        with self.assertRaises(Conflict):
            plan_reflection(self.j, as_of=T, max_attempts_per_issue=2, max_proposals=3)

    def test_expired_latest_critical_rejected(self):
        self.j.commit('rev', [event('o2', 'goal', 'objective', version=2, supersedes='o1', expires=LATER)])
        self.read()
        with self.assertRaises(Conflict):
            self.read(LATER)

    def test_budgets_and_no_partial_report(self):
        self.read()
        with self.assertRaises(BudgetExceeded):
            self.read(context_bytes=0)
        with self.assertRaises(LimitExceeded):
            self.read(report_bytes=1)
        self.assertFalse(self.c.db.in_transaction)
        self.parity(self.read())

    def test_cache_advanced_between_operations(self):
        advance = self.c.advance
        def changed(journal, **kw):
            old = advance(journal, **kw)
            journal.commit('extra', [event('x', 'extra')])
            advance(journal, **kw)
            return old
        with patch.object(self.c, 'advance', side_effect=changed), self.assertRaises(Conflict):
            self.read()
        self.parity(self.read())

    def test_corruption_between_operations(self):
        advance = self.c.advance
        def changed(journal, **kw):
            result = advance(journal, **kw)
            self.c.db.execute("UPDATE projection_v1 SET checksum='bad'")
            return result
        with patch.object(self.c, 'advance', side_effect=changed), self.assertRaises(Conflict):
            self.read()
        self.assertFalse(self.c.db.in_transaction)

    def test_isolation(self):
        a = self.read()
        with Journal(self.root, 'B') as b:
            b.commit('base', [event('o1', 'goal', 'objective', value='B')])
            r = json.loads(assess_compact(self.c, b, projection_limits=self.opts,
                context_bytes=10000, report_bytes=100000, max_attempts_per_issue=2, max_proposals=3))
            self.assertEqual(r['project'], 'B')
            self.assertEqual(r['progress']['tasks'], [])
        r = self.read()
        self.assertEqual(r['context'], a['context'])
        self.parity(r)
