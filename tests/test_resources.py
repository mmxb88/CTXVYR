import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Journal
from aco.resources import Caps, Policy, advance_with_resources
from aco.unified import UnifiedDiagnostics
from tests.test_journal import T, event, proof
from tests.test_progress import task
from tests.test_anti_loop import attempt


class ResourcesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.u = UnifiedDiagnostics(self.root / 'cache')
        self.addCleanup(self.u.close)
        self.j.commit('base', [event('o1','goal','objective'), proof(), task()])
        self.p = dict(source_epoch='fixture', as_of=T, page_size=4, max_delta_rows=100,
            max_row_bytes=10000, max_delta_bytes=100000, max_state_bytes=100000, max_entries=1000)
        self.l = dict(max_attempts=10,max_stagnant=5,max_cycle_period=3,max_receipts=50,
                      max_replay_visits=1000,max_projection_entries=1000)
        self.c = Caps(100,100000,4,100,10000,100000,100000,1000,1000,1000,100000)
        self.policy = Policy(self.c, replace(self.c, page_size=1, decoded_rows=10))

    def args(self):
        return dict(projection_limits=self.p, loop_limits=self.l, context_bytes=10000,
                    report_bytes=100000,max_attempts_per_issue=3,max_proposals=2)

    def run_budget(self, **kw):
        return advance_with_resources(self.u,self.j,**(dict(self.args(),policy=self.policy,
                                    pressure='normal') | kw))

    def with_caps(self, **kw):
        c = replace(self.c, **kw)
        return Policy(c,c)

    def saved(self):
        return self.u.last_report('A',report_bytes=100000)

    def test_parity_and_combined_accounting(self):
        actual = self.run_budget()
        self.assertEqual(actual.decoded_rows,6)
        self.assertGreater(actual.decoded_bytes,0)
        with patch.object(self.j,'_decode',side_effect=AssertionError('old decode')):
            self.assertEqual(actual.report,self.u.advance(self.j,**self.args()))
            cached = self.run_budget()
        self.assertEqual((cached.decoded_rows,cached.decoded_bytes),(0,0))
        self.assertEqual(cached.report,actual.report)

    def test_exact_row_cap(self):
        self.assertEqual(self.run_budget(policy=self.with_caps(decoded_rows=6)).decoded_rows,6)

    def test_one_under_row_cap_and_recovery(self):
        with self.assertRaisesRegex(LimitExceeded,'aggregate decoder'):
            self.run_budget(policy=self.with_caps(decoded_rows=5))
        self.assertIsNone(self.saved())
        self.assertFalse(self.j._db.in_transaction)
        self.assertFalse(self.u.db.in_transaction)
        self.assertEqual(self.run_budget().decoded_rows,3)

    def test_exact_byte_cap(self):
        rows = self.j._db.execute('SELECT id,business_key,body,sha256 FROM events').fetchall()
        size = 2*sum(len(x.encode('utf-8')) for row in rows for x in row)
        self.assertEqual(self.run_budget(policy=self.with_caps(decoded_bytes=size)).decoded_bytes,size)

    def test_one_under_byte_cap(self):
        rows = self.j._db.execute('SELECT id,business_key,body,sha256 FROM events').fetchall()
        size = 2*sum(len(x.encode('utf-8')) for row in rows for x in row)
        with self.assertRaisesRegex(LimitExceeded,'aggregate decoder'):
            self.run_budget(policy=self.with_caps(decoded_bytes=size-1))
        self.assertIsNone(self.saved())

    def test_critical_no_engine_call(self):
        old = self.run_budget().report
        with patch.object(self.u,'advance',side_effect=AssertionError('called')):
            with self.assertRaisesRegex(LimitExceeded,'critical'):
                self.run_budget(pressure='critical')
        self.assertEqual(self.saved(),old)

    def test_constrained_preserves_report_and_logical_params(self):
        expected = self.run_budget().report
        with patch.object(self.u,'advance',wraps=self.u.advance) as call:
            result = self.run_budget(pressure='constrained')
        self.assertEqual(result.report,expected)
        args = call.call_args.kwargs
        self.assertEqual(args['projection_limits']['page_size'],1)
        self.assertEqual(args['context_bytes'],10000)
        self.assertEqual(args['loop_limits']['max_attempts'],10)
        self.assertEqual(self.p['page_size'],4)

    def test_failed_suffix_keeps_previous_publication(self):
        old = self.run_budget().report
        self.j.commit('next',[attempt(1)])
        with self.assertRaises(LimitExceeded):
            self.run_budget(policy=self.with_caps(decoded_rows=1))
        self.assertEqual(self.saved(),old)
        result = self.run_budget()
        self.assertEqual(result.decoded_rows,1)
        self.assertNotEqual(result.report,old)
        self.assertEqual(self.saved(),result.report)

    def test_report_cap_no_publication(self):
        with self.assertRaises(LimitExceeded):
            self.run_budget(policy=self.with_caps(report_bytes=1))
        self.assertIsNone(self.saved())

    def test_invalid_policy_and_parameters(self):
        with self.assertRaises(ValueError):
            Policy(self.c,replace(self.c,decoded_rows=101))
        with self.assertRaises(ValueError):
            replace(self.c,decoded_rows=True)
        with self.assertRaises(ValueError):
            self.run_budget(pressure='unknown')
        with self.assertRaises(ValueError):
            self.run_budget(projection_limits=dict(self.p,page_size=0))
        self.assertIsNone(self.saved())
