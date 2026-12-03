import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, canonical, digest
from tests import test_hierarchy as fixtures


class ProjectionStabilityTests(unittest.TestCase):
    prepare = fixtures.HierarchyTests.prepare
    result = fixtures.HierarchyTests.result

    def setUp(self):
        fixtures.HierarchyTests.setUp(self)
        self.prepare()
        self.db = self.u.current.db

    def view(self):
        return self.u.current.completed_view('A','job',max_entries=1000,max_state_bytes=1000000)

    def assert_refused(self):
        for call in (self.view, self.result):
            with self.assertRaises(Conflict): call()
            self.assertFalse(self.db.in_transaction)
            self.assertFalse(self.j._db.in_transaction)

    def test_orphaned_rows(self):
        self.db.execute('PRAGMA foreign_keys=OFF')
        self.db.execute("DELETE FROM slice_jobs_v1 WHERE project='A'")
        self.assert_refused()
        with self.assertRaises(Conflict): self.prepare()
        self.assertEqual(self.db.execute('SELECT count(*) FROM slice_latest_v1').fetchone()[0],6)

    def test_bad_counters_and_anchor(self):
        for sql in ("entries=1.5", "bytes=-1", "anchor='bad'", "ordinal=0", "source='{}'"):
            with self.subTest(sql=sql):
                self.db.execute('SAVEPOINT mutation')
                self.db.execute('UPDATE slice_jobs_v1 SET '+sql)
                with self.assertRaises(Conflict): self.u.current._job('A','job')
                self.db.execute('ROLLBACK TO mutation'); self.db.execute('RELEASE mutation')
        self.assertEqual(self.view()['checkpoint'],'base')

    def test_malformed_body_controlled_refusal(self):
        self.db.execute("UPDATE slice_latest_v1 SET body='{' WHERE key='goal'")
        self.assert_refused()

    def test_duplicate_sequence(self):
        self.db.execute("UPDATE slice_latest_v1 SET seq=1 WHERE key='goal'")
        self.assert_refused()

    def test_rehashed_row_rejected_against_source(self):
        body = self.db.execute("SELECT body FROM slice_latest_v1 WHERE key='goal'").fetchone()[0]
        e=json.loads(body); e['value']='forged'; altered=canonical(e)
        self.db.execute("UPDATE slice_latest_v1 SET body=?,sha=?,bytes=bytes+? WHERE key='goal'",
                        (altered,digest(e),len(altered)-len(body)))
        self.db.execute('UPDATE slice_jobs_v1 SET bytes=bytes+?',(len(altered)-len(body),))
        self.assertEqual(next(e['value'] for e in self.view()['current'] if e['id']=='o1'),'forged')
        with self.assertRaisesRegex(Conflict,'differs from source'): self.result()
        self.assertFalse(self.j._db.in_transaction); self.assertFalse(self.db.in_transaction)

    def test_missing_all_rows(self):
        self.db.execute('DELETE FROM slice_latest_v1')
        self.assert_refused()
        with self.assertRaises(Conflict): self.prepare()

    def test_indexed_comparison_and_historical_pin(self):
        state=self.u.current._job('A','job')
        self.j.commit('later',[fixtures.event('h2','other',version=2,supersedes='h1')])
        trace=[]; self.j._db.set_trace_callback(trace.append)
        try:
            with patch.object(self.j,'recover',side_effect=AssertionError('history read')):
                v=self.u._snapshot(('A','job'),state,self.caps,journal=self.j)
        finally: self.j._db.set_trace_callback(None)
        self.assertEqual(v['checkpoint'],'base')
        reads=[q for q in trace if q.startswith('SELECT id,business_key,version,body,sha256 FROM events WHERE seq=')]
        self.assertEqual(len(reads),6)
        self.assertEqual({e['id'] for e in v['current']},{'p1','o1','a1','b1','f1','h1'})
        with self.assertRaises(Conflict): self.result()

    def test_budget_and_interruption_release_transactions(self):
        state=self.u.current._job('A','job')
        with self.assertRaises(LimitExceeded):
            self.u._snapshot(('A','job'),state,replace(self.caps,state_entries=1),journal=self.j)
        with patch('aco.chunked._graph_checkpoint',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.result()
        self.assertFalse(self.j._db.in_transaction); self.assertFalse(self.db.in_transaction)
        self.assertEqual(json.loads(self.result())['checkpoint'],'base')
