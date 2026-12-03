import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal
from aco.resources import Caps, Policy, advance_with_resources
from aco.shared_decode import MemoCaps, _SharedJournal, advance_shared
from aco.unified import UnifiedDiagnostics
from tests.test_journal import T, event, proof
from tests.test_progress import task
from tests.test_anti_loop import attempt


class SharedDecodeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.u = UnifiedDiagnostics(self.root / 'shared')
        self.addCleanup(self.u.close)
        self.oracle = UnifiedDiagnostics(self.root / 'oracle')
        self.addCleanup(self.oracle.close)
        self.j.commit('base', [event('o1','goal','objective'), proof(), task()])
        self.p = dict(source_epoch='fixture', as_of=T, page_size=4, max_delta_rows=100,
            max_row_bytes=10000, max_delta_bytes=100000, max_state_bytes=100000, max_entries=1000)
        self.l = dict(max_attempts=10,max_stagnant=5,max_cycle_period=3,max_receipts=50,
                      max_replay_visits=1000,max_projection_entries=1000)
        c = Caps(100,100000,4,100,10000,100000,100000,1000,1000,1000,100000)
        self.policy = Policy(c, replace(c, page_size=1))
        self.args = dict(projection_limits=self.p, loop_limits=self.l, context_bytes=10000,
                    report_bytes=100000,max_attempts_per_issue=3,max_proposals=2,
                    policy=self.policy, pressure='normal')

    def run_shared(self, **kw):
        return advance_shared(self.u,self.j,**(dict(self.args,memo_caps=MemoCaps(100,100000)) | kw))

    def baseline(self, **kw):
        return advance_with_resources(self.oracle,self.j,**(self.args | kw))

    def saved(self):
        return self.u.last_report('A',report_bytes=100000)

    def rows(self):
        return self.j._db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events ORDER BY seq').fetchall()

    def test_bootstrap_parity_and_actual_decoder_calls(self):
        baseline = self.baseline()
        with patch.object(self.j,'_decode',wraps=self.j._decode) as call:
            result = self.run_shared()
        self.assertEqual(result.report,baseline.report)
        self.assertEqual((result.logical_rows,result.unique_decodes,result.memo_hits,call.call_count),(6,3,3,3))
        self.assertEqual(result.logical_bytes,baseline.decoded_bytes)
        self.assertEqual(result.unique_input_bytes*2,result.logical_bytes)

    def test_suffix_parity_and_no_double_decode(self):
        self.baseline(); self.run_shared()
        self.j.commit('next',[attempt(1)])
        baseline = self.baseline()
        with patch.object(self.j,'_decode',wraps=self.j._decode) as call:
            result = self.run_shared()
        self.assertEqual(result.report,baseline.report)
        self.assertEqual((result.logical_rows,result.unique_decodes,result.memo_hits,call.call_count),(2,1,1,1))

    def test_no_delta(self):
        old = self.run_shared()
        with patch.object(self.j,'_decode',side_effect=AssertionError('unexpected decode')):
            result = self.run_shared()
        self.assertEqual(result.report,old.report)
        self.assertEqual((result.logical_rows,result.unique_decodes,result.memo_hits),(0,0,0))

    def test_exact_memo_limits(self):
        size = sum(len(r[i].encode('utf-8')) for r in self.rows() for i in (1,2,4,5))
        result = self.run_shared(memo_caps=MemoCaps(3,size))
        self.assertEqual((result.unique_decodes,result.unique_input_bytes),(3,size))

    def test_one_under_memo_byte_limit(self):
        size = sum(len(r[i].encode('utf-8')) for r in self.rows() for i in (1,2,4,5))
        with self.assertRaisesRegex(LimitExceeded,'memo budget'):
            self.run_shared(memo_caps=MemoCaps(3,size-1))
        self.assertIsNone(self.saved())

    def test_memo_row_rejection_and_recovery(self):
        with self.assertRaisesRegex(LimitExceeded,'memo budget'):
            self.run_shared(memo_caps=MemoCaps(2,100000))
        self.assertIsNone(self.saved())
        self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.run_shared().report,self.baseline().report)

    def test_logical_limit_not_relaxed(self):
        c = replace(self.policy.normal,decoded_rows=5)
        with self.assertRaisesRegex(LimitExceeded,'aggregate decoder'):
            self.run_shared(policy=Policy(c,c))
        self.assertIsNone(self.saved())
        self.assertEqual(self.run_shared().report,self.baseline().report)

    def test_independent_mutable_results(self):
        adapter = _SharedJournal(self.j,MemoCaps(3,100000))
        row = self.rows()[1]
        expected = self.j._decode(row)
        first = adapter._decode(row)
        first[1]['value']['content'] = 'changed'
        second = adapter._decode(row)
        self.assertEqual(second,expected)
        second[1]['evidence'].append('changed')
        self.assertEqual(adapter._decode(row),expected)
        self.assertEqual((adapter.rows,adapter.hits),(1,2))

    def test_same_sequence_changed_row_rejected(self):
        adapter = _SharedJournal(self.j,MemoCaps(3,100000))
        row = self.rows()[0]
        adapter._decode(row)
        for idx, value in ((1,'changed'),(2,'changed'),(3,2),(4,'{}'),(5,'0'*64)):
            altered = list(row); altered[idx] = value
            with self.assertRaisesRegex(Conflict,'row changed'):
                adapter._decode(tuple(altered))
        self.assertEqual((adapter.rows,adapter.hits),(1,0))

    def test_corrupt_source_not_cached(self):
        adapter = _SharedJournal(self.j,MemoCaps(3,100000))
        row = self.rows()[0]
        with self.assertRaises(Conflict):
            adapter._decode(row[:-1]+('0'*64,))
        self.assertEqual(adapter.rows,0)
        self.assertEqual(adapter._decode(row),self.j._decode(row))

    def test_critical_pressure_and_invalid_caps(self):
        for args in ((True,100),(1,0)):
            with self.assertRaises(ValueError): MemoCaps(*args)
        with patch.object(self.j,'_decode',side_effect=AssertionError('unexpected decode')):
            with self.assertRaisesRegex(LimitExceeded,'critical'):
                self.run_shared(pressure='critical')
        self.assertIsNone(self.saved())

    def test_constrained_parity(self):
        result = self.run_shared(pressure='constrained')
        self.assertEqual(result.report,self.baseline(pressure='constrained').report)
        self.assertEqual(result.unique_decodes,3)

    def test_project_isolation(self):
        first = self.run_shared()
        j2 = Journal(self.root,'B'); self.addCleanup(j2.close)
        j2.commit('base',[event('o1','goal','objective'),proof(),task()])
        with patch.object(j2,'_decode',wraps=j2._decode) as call:
            second = advance_shared(self.u,j2,**dict(self.args,memo_caps=MemoCaps(100,100000)))
        self.assertEqual(call.call_count,3)
        self.assertNotEqual(second.report,first.report)
        self.assertEqual(self.saved(),first.report)
