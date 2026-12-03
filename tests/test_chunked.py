import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.chunked import ChunkedProjection, SliceCaps
from aco.journal import Journal, Conflict
from tests.test_journal import T, LATER, event, proof


class ChunkedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.path = self.root / 'stage.sqlite'
        self.s = ChunkedProjection(self.path)
        self.addCleanup(lambda: self.s.close())
        self.caps = SliceCaps(2, 10000, 20000, 100, 100000)

    def step(self, **kw):
        return self.s.step(self.j, **(dict(job='job', source_epoch='fixture', as_of=T, caps=self.caps) | kw))

    def view(self, job='job', project='A', **kw):
        return self.s.completed_view(project, job, **(dict(max_entries=100, max_state_bytes=100000) | kw))

    def populate(self):
        self.j.commit('base', [proof(), event('f','claim','fact', evidence=['p1']), event('o','goal','objective')])

    def drain(self, **kw):
        for _ in range(20):
            r = self.step(**kw)
            if r['complete']:
                return r
        self.fail('did not finish')

    def test_slice_parity_and_no_partial_view(self):
        self.populate()
        oracle = self.j.recover(as_of=T)
        with patch.object(self.j, '_decode', wraps=self.j._decode) as d:
            r = self.step()
            self.assertEqual((r['rows'],r['cursor'],r['complete']), (2,2,False))
            with self.assertRaises(Conflict): self.view()
            self.assertTrue(self.step()['complete'])
            self.assertEqual(d.call_count, 3)
        v = self.view()
        for k in ('project','checkpoint','cursor','current','unsupported_fact_ids'):
            self.assertEqual(v[k], oracle[k])
        self.assertTrue(v['historical']); self.assertFalse(v['action_authorized'])

    def test_resume_after_reopen(self):
        self.populate(); self.step()
        self.s.close(); self.s = ChunkedProjection(self.path)
        with patch.object(self.j, '_decode', wraps=self.j._decode) as d:
            self.assertTrue(self.step()['complete']); self.assertEqual(d.call_count,1)
        self.assertEqual(self.view()['checkpoint'],'base')

    def test_append_during_job_pinned_target(self):
        self.populate(); self.step()
        self.j.commit('next',[event('n','new')])
        self.assertTrue(self.step()['complete'])
        self.assertEqual(self.view()['checkpoint'],'base')
        self.drain(job='new'); self.assertEqual(self.view('new')['checkpoint'],'next')
        self.assertEqual(self.view()['cursor'],3)

    def test_rollback_after_decoder_exception(self):
        self.populate(); self.step(caps=replace(self.caps,rows=1))
        original = self.j._decode
        def interrupt(row):
            if row[0] == 3: raise KeyboardInterrupt('fixture')
            return original(row)
        with patch.object(self.j,'_decode',side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt): self.step()
        self.assertFalse(self.j._db.in_transaction); self.assertFalse(self.s.db.in_transaction)
        self.assertEqual(self.step()['rows'],2)
        self.assertEqual(self.view()['cursor'],3)

    def test_input_byte_slice_and_oversize(self):
        self.populate()
        sizes = [sum(len(r[i].encode()) for i in (1,2,4,5)) for r in self.j._db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events ORDER BY seq')]
        with patch.object(self.j,'_decode',wraps=self.j._decode) as d:
            with self.assertRaises(LimitExceeded): self.step(caps=replace(self.caps,input_bytes=sizes[0]-1))
            self.assertEqual(d.call_count,0)
        r = self.step(caps=replace(self.caps,input_bytes=sizes[0]))
        self.assertEqual((r['rows'],r['input_bytes']),(1,sizes[0]))
        self.drain()

    def test_state_budget_rollback(self):
        self.populate()
        with self.assertRaises(LimitExceeded): self.step(caps=replace(self.caps,state_entries=1))
        self.assertEqual(self.step()['cursor'],2)
        with self.assertRaises(LimitExceeded): self.step(caps=replace(self.caps,state_bytes=1))
        self.drain()
        with self.assertRaises(LimitExceeded): self.view(max_entries=2)
        self.assertEqual(self.view()['cursor'],3)

    def test_revisions_expiry_future_and_evidence(self):
        self.populate()
        self.j.commit('new',[event('p2','proof','evidence',proof()['value'],version=2,supersedes='p1'),event('fut','future',at=LATER),event('o2','goal','objective',version=2,supersedes='o',expires=LATER)])
        for at, job in ((T,'early'),(LATER,'late')):
            oracle = self.j.recover(as_of=at)
            self.drain(job=job,as_of=at)
            v = self.view(job)
            self.assertEqual(v['current'],oracle['current'])
            self.assertEqual(v['unsupported_fact_ids'],['f'])
        self.assertNotIn('goal',[e['key'] for e in self.view('late')['current']])

    def test_clock_epoch_and_boundary_refusals(self):
        self.populate(); self.step()
        for kw in ({'source_epoch':'changed'},{'as_of':LATER}):
            with self.assertRaises(Conflict): self.step(**kw)
        self.j._db.execute("UPDATE events SET sha256='bad' WHERE seq=2")
        with self.assertRaises(Conflict): self.step()
        with self.assertRaises(Conflict): self.view()

    def test_corrupt_event_refused_and_no_publication(self):
        self.populate(); self.j._db.execute("UPDATE events SET body='{}' WHERE seq=1")
        with self.assertRaises(ValueError): self.step()
        with self.assertRaises(Conflict): self.view()

    def test_corrupt_staging_refused(self):
        self.populate(); self.drain()
        self.s.db.execute("UPDATE slice_latest_v1 SET sha='bad' WHERE key='goal'")
        with self.assertRaises(Conflict): self.view()

    def test_isolation_empty_and_no_delta(self):
        self.assertTrue(self.step()['complete']); self.assertEqual(self.view()['current'],[])
        self.populate(); self.drain(job='next')
        with Journal(self.root,'B') as b:
            b.commit('base',[event('o','goal','objective','B')])
            self.s.step(b,job='next',source_epoch='fixture',as_of=T,caps=self.caps)
        self.assertEqual(self.view('next','B')['current'][0]['value'],'B')
        with patch.object(self.j,'_decode',side_effect=AssertionError('no delta')):
            self.assertEqual(self.step(job='next')['rows'],0)
        self.assertEqual(self.view()['current'],[])

    def test_invalid_caps_and_active_transaction(self):
        with self.assertRaises(ValueError): SliceCaps(True,1,1,1,1)
        self.j._db.execute('BEGIN')
        try:
            with self.assertRaises(Conflict): self.step()
        finally: self.j._db.execute('ROLLBACK')
