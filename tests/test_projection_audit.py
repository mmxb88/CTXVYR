import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict
from aco.projection_audit import AuditCaps, audit_projection
from tests import test_hierarchy as fixtures


class ProjectionAuditTests(unittest.TestCase):
    prepare = fixtures.HierarchyTests.prepare
    result = fixtures.HierarchyTests.result

    def setUp(self):
        fixtures.HierarchyTests.setUp(self)
        self.db = self.u.current.db
        self.ac = AuditCaps(100, 10000, 1000000)

    def audit(self, job='job', **kw):
        return audit_projection(self.u.current, self.j, **(dict(job=job,
            source_epoch='fixture', caps=self.ac, state_caps=self.caps)|kw))

    def omit(self, key):
        cost = self.db.execute('SELECT bytes FROM slice_latest_v1 WHERE key=?',(key,)).fetchone()[0]
        self.db.execute('DELETE FROM slice_latest_v1 WHERE key=?',(key,))
        self.db.execute('UPDATE slice_jobs_v1 SET entries=entries-1,bytes=bytes-?',(cost,))

    def substitute(self, key, seq):
        body, sha = self.j._db.execute('SELECT body,sha256 FROM events WHERE seq=?',(seq,)).fetchone()
        old = self.db.execute('SELECT bytes FROM slice_latest_v1 WHERE key=?',(key,)).fetchone()[0]
        cost = len(key.encode())+len(body.encode())+len(sha.encode())
        self.db.execute('UPDATE slice_latest_v1 SET seq=?,body=?,sha=?,bytes=? WHERE key=?',
                        (seq,body,sha,cost,key))
        self.db.execute('UPDATE slice_jobs_v1 SET bytes=bytes+?',(cost-old,))

    def test_latest_reintroduced(self):
        self.j.commit('revision',[fixtures.event('o2','goal','objective',version=2,supersedes='o1')])
        self.prepare(); self.substitute('goal',2)
        with self.assertRaisesRegex(Conflict,'superseded visible'): self.result()
        with self.assertRaises(Conflict): self.audit()

    def test_omitted_critical_and_optional(self):
        self.prepare()
        for key in ('goal','other'):
            with self.subTest(key=key):
                self.db.execute('SAVEPOINT mutation'); self.omit(key)
                # Audit needs independent transaction, so end savepoint with
                # commit and recreate fixture projection after the check.
                self.db.execute('RELEASE mutation')
                with self.assertRaisesRegex(Conflict,'omits visible'): self.audit()
                self.db.execute('DELETE FROM slice_jobs_v1')
                self.prepare()

    def test_future_revision_and_historical_pin(self):
        self.j.commit('future',[fixtures.event('o2','goal','objective',version=2,supersedes='o1',at=fixtures.LATER)])
        self.prepare(); self.assertEqual(self.audit()['visible_rows'],6)
        self.j.commit('later',[fixtures.event('h2','other',version=2,supersedes='h1')])
        self.assertEqual(self.audit()['cursor'],7)

    def test_expired_latest_not_replaced(self):
        self.j.commit('expiry',[fixtures.event('o2','goal','objective',version=2,supersedes='o1',expires=fixtures.LATER)])
        self.prepare(at=fixtures.LATER); self.assertTrue(self.audit()['complete_projection'])
        self.substitute('goal',2)
        with self.assertRaisesRegex(Conflict,'superseded visible'): self.audit()

    def test_exact_caps_and_no_mutation(self):
        self.prepare(); before=self.j.recover(as_of=fixtures.T)
        with patch.object(self.j,'recover',side_effect=AssertionError('full materialization')):
            r=self.audit(); self.assertEqual(r['decoded_rows'],6)
            self.assertEqual(r,self.audit(caps=replace(self.ac,rows=6,input_bytes=r['input_bytes'])))
            for cap in (replace(self.ac,rows=5),replace(self.ac,input_bytes=r['input_bytes']-1),replace(self.ac,row_bytes=1)):
                with self.assertRaises(LimitExceeded): self.audit(caps=cap)
        self.assertEqual(self.j.recover(as_of=fixtures.T),before)
        self.assertFalse(self.db.in_transaction); self.assertFalse(self.j._db.in_transaction)

    def test_interrupt_and_epoch(self):
        self.prepare()
        with self.assertRaises(Conflict): self.audit(source_epoch='other')
        with patch('aco.projection_audit.checkpoint',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.audit()
        self.assertFalse(self.db.in_transaction); self.assertFalse(self.j._db.in_transaction)
        self.assertTrue(self.audit()['complete_projection'])

    def test_indexed_successor_cost(self):
        self.prepare(); trace=[]; self.j._db.set_trace_callback(trace.append)
        try: self.result()
        finally: self.j._db.set_trace_callback(None)
        self.assertEqual(sum('WHERE business_key=' in q and 'json_extract' in q for q in trace),6)
        plan=self.j._db.execute("EXPLAIN QUERY PLAN SELECT seq,json_extract(body,'$.at') FROM events WHERE business_key=? AND version=?",('goal',2)).fetchall()
        self.assertTrue(any('INDEX' in row[3] and 'SEARCH' in row[3] for row in plan))
