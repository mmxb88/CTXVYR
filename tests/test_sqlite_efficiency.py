"""L15-B3: paired indexed projection checks, no change to source semantics."""
import unittest
from aco.chunked import _SOURCE_REVISION
from aco.journal import Conflict, canonical
from aco.projection_audit import AuditCaps, audit_projection
from tests import test_hierarchy as fixture


class PreviousProbes:
    """Emulate the former two statements on the same source snapshot."""
    def __init__(self, db):
        self.db = db

    def execute(self, sql, args=()):
        if sql != _SOURCE_REVISION:
            return self.db.execute(sql, args)
        version, seq = args
        row = self.db.execute('SELECT id,business_key,version,body,sha256 FROM events WHERE seq=?',(seq,)).fetchone()
        if row is None:
            return Reply(None)
        successor = self.db.execute("SELECT seq,json_extract(body,'$.at') FROM events WHERE business_key=? AND version=?",(row[1],version)).fetchone() if version is not None else None
        return Reply(row+(successor or (None,None)))


class Reply:
    def __init__(self, row): self.row = row
    def fetchone(self): return self.row


class SQLiteEfficiencyTests(unittest.TestCase):
    setUp = fixture.HierarchyTests.setUp
    prepare = fixture.HierarchyTests.prepare
    result = fixture.HierarchyTests.result

    def read(self, previous=False, job='job'):
        db = self.j._db; p = self.u.current
        trace=[]
        db.set_trace_callback(trace.append)
        try:
            db.execute('BEGIN'); p.db.execute('BEGIN')
            state=p._job('A',job)
            result=p._compact(('A',job),state,self.caps.state_entries,self.caps.state_bytes,
                              PreviousProbes(db) if previous else db)
            return result, trace
        finally:
            if p.db.in_transaction: p.db.execute('ROLLBACK')
            if db.in_transaction: db.execute('ROLLBACK')
            db.set_trace_callback(None)

    def test_paired_work_and_parity(self):
        self.j.commit('noise',[fixture.event('e'+str(i),'key:'+str(i),value='note '+str(i)) for i in range(512)])
        self.prepare(); old, before=self.read(True); new, after=self.read()
        self.assertEqual(old,new); self.assertEqual(len(new),518)
        probes=lambda qs: sum(q.startswith(('SELECT id,business_key,version,body,sha256 FROM events WHERE seq=',
            'SELECT seq,json_extract(body,', 'SELECT e.id,e.business_key,e.version,e.body,e.sha256,')) for q in qs)
        self.assertEqual((probes(before),probes(after)),(1036,518))
        print('L15-B3',canonical(dict(projected=len(new),old_probes=probes(before),new_probes=probes(after),
            old_source_statements=len(before),new_source_statements=len(after))),flush=True)

    def test_both_indexed_searches(self):
        plan=self.j._db.execute('EXPLAIN QUERY PLAN '+_SOURCE_REVISION,(2,2)).fetchall()
        details=[p[3] for p in plan]
        self.assertTrue(any('SEARCH e USING INTEGER PRIMARY KEY' in x for x in details),details)
        self.assertTrue(any('SEARCH n USING INDEX' in x and 'business_key=? AND version=?' in x for x in details),details)
        self.assertFalse(any('SCAN ' in x for x in details),details)
        print('L15-B3 plan',details,flush=True)

    def test_future_successor_and_later_checkpoint(self):
        self.j.commit('future',[fixture.event('o2','goal','objective',version=2,supersedes='o1',at=fixture.LATER)])
        self.prepare(); self.assertEqual(self.read(True)[0],self.read()[0])
        self.j.commit('later',[fixture.event('h2','other',version=2,supersedes='h1')])
        self.assertEqual(self.read(True)[0],self.read()[0])
        self.assertIn('o1',{e['id'] for e in self.read()[0]})
        self.assertIn('h1',{e['id'] for e in self.read()[0]})
        r=audit_projection(self.u.current,self.j,job='job',source_epoch='fixture',
            caps=AuditCaps(100,10000,1000000),state_caps=self.caps)
        self.assertTrue(r['complete_projection'])

    def test_visible_expired_successor_rejected(self):
        self.j.commit('expiry',[fixture.event('o2','goal','objective',version=2,supersedes='o1',expires=fixture.LATER)])
        self.prepare(at=fixture.LATER)
        p=self.u.current.db
        body,sha=self.j._db.execute('SELECT body,sha256 FROM events WHERE seq=2').fetchone()
        cost=len('goal')+len(body)+len(sha)
        old=p.execute("SELECT bytes FROM slice_latest_v1 WHERE key='goal'").fetchone()[0]
        p.execute("UPDATE slice_latest_v1 SET seq=2,body=?,sha=?,bytes=? WHERE key='goal'",(body,sha,cost))
        p.execute('UPDATE slice_jobs_v1 SET bytes=bytes+?',(cost-old,))
        for previous in (True,False):
            with self.assertRaisesRegex(Conflict,'superseded visible'): self.read(previous)
        self.assertFalse(p.in_transaction); self.assertFalse(self.j._db.in_transaction)

    def test_missing_source_and_null_successor(self):
        db=self.j._db
        self.assertIsNone(db.execute(_SOURCE_REVISION,(2,99999)).fetchone())
        self.assertEqual(db.execute(_SOURCE_REVISION,(None,2)).fetchone()[-2:],(None,None))
        self.prepare(); self.assertEqual(self.read(True)[0],self.read()[0])
        self.assertEqual(self.result(),self.result())
