import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.anti_loop import diagnose_loops
from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_loops import ChunkedLoops
from aco.journal import Conflict, Journal
from tests.test_anti_loop import attempt
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class ChunkedLoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.path = self.root/'stage.sqlite'
        self.c = ChunkedLoops(self.path)
        self.addCleanup(lambda: self.c.close())
        self.j.commit('base',[event('o1','goal','objective'),proof(),task()])
        self.caps = SliceCaps(2,10000,20000,1000,200000)
        self.limits = dict(max_attempts=10,max_stagnant=3,max_cycle_period=3,max_receipts=20)

    def step(self, **kw):
        return self.c.step(self.j, **(dict(job='job',source_epoch='fixture',as_of=T,caps=self.caps,**self.limits)|kw))

    def drain(self, **kw):
        for _ in range(500):
            r = self.step(**kw)
            self.assertLessEqual(r['rows'],kw.get('caps',self.caps).rows)
            self.assertFalse(r['action_authorized'])
            if r['complete']:
                self.assertTrue(r['historical'])
                return r['report']
            self.assertIsNone(r['report'])
        self.fail('did not finish')

    def oracle(self, at=T, **kw):
        return diagnose_loops(self.j,as_of=at,**(self.limits|kw))

    def saved(self):
        return self.c.db.execute('SELECT payload,checksum FROM loop_jobs_v1 WHERE project=? AND job=?',('A','job')).fetchone()

    def test_cycles_and_bounded_reads(self):
        self.j.commit('a',[attempt(i,x) for i,x in enumerate('ABAB',1)])
        expected = self.oracle()
        with patch.object(self.j,'recover',side_effect=AssertionError('full recovery')), patch.object(self.j,'_decode',wraps=self.j._decode) as d:
            r = self.step(); self.assertEqual(d.call_count,r['rows']); self.assertIsNone(r['report'])
            self.assertEqual(self.drain(),expected)
            before = d.call_count
            self.assertEqual(self.step()['report'],expected)
            self.assertEqual(d.call_count,before)
        self.assertEqual(expected['items'][0]['cycle_period'],2)

    def test_reopen_mid_prefix(self):
        self.j.commit('a',[attempt(1),attempt(2)])
        while self.step()['phase'] != 'replay': pass
        self.step(caps=replace(self.caps,rows=1))
        before=self.saved(); self.c.close(); self.c=ChunkedLoops(self.path)
        self.assertEqual(before,self.saved())
        self.assertEqual(self.drain(),self.oracle())

    def test_progress_no_double_credit(self):
        self.j.commit('a',[task('b1','task:b'),task('a2',deps=['task:b'],version=2,supersedes='a1'),attempt(1)])
        for i,status in enumerate(('complete','pending','complete'),2):
            self.j.commit(str(i),[task('b'+str(i),'task:b',status,evidence=['p1'] if status=='complete' else [],version=i,supersedes='b'+str(i-1)),attempt(i)])
        r=self.drain(); self.assertEqual(r,self.oracle()); self.assertEqual(r['items'][0]['structural_progress_credits'],1)

    def test_cross_task_retroactive_receipt(self):
        self.j.commit('a',[task('b1','task:b'),attempt(1,at=LATER),attempt(1,key='task:b',at=T),attempt(2,at=LATER)])
        self.assertEqual(self.drain(as_of=LATER),self.oracle(LATER))

    def test_future_receipt_and_expiry(self):
        self.j.commit('a',[attempt(1,at=LATER),event('p2','proof','evidence',proof()['value'],version=2,supersedes='p1',at=LATER)])
        self.assertEqual(self.drain(),self.oracle())
        self.assertEqual(self.drain(job='later',as_of=LATER),self.oracle(LATER))

    def test_pin_while_appending(self):
        self.j.commit('a',[attempt(1)])
        expected=self.oracle(); self.step(); self.j.commit('b',[attempt(2)])
        self.assertEqual(self.drain(),expected)
        self.assertEqual(self.drain(job='new'),self.oracle())

    def test_rollback_mid_slice(self):
        self.step(caps=replace(self.caps,rows=1)); before=self.saved()
        original=self.j._decode
        def interrupt(row):
            if row[0]==3: raise KeyboardInterrupt('fixture')
            return original(row)
        with patch.object(self.j,'_decode',side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt): self.step()
        self.assertEqual(before,self.saved())
        self.assertFalse(self.j._db.in_transaction); self.assertFalse(self.c.db.in_transaction)
        self.assertEqual(self.drain(),self.oracle())

    def test_budgets_and_receipt_limit(self):
        self.step(); before=self.saved()
        for caps in (replace(self.caps,state_bytes=1),replace(self.caps,row_bytes=1)):
            with self.assertRaises(LimitExceeded): self.step(caps=caps)
            self.assertEqual(before,self.saved())
        self.j.commit('a',[attempt(1),attempt(2)])
        with self.assertRaises(Conflict): self.drain(job='limited',max_receipts=1)
        self.assertEqual(self.drain(job='ok'),self.oracle())

    def test_identity_and_corruption(self):
        self.step(); before=self.saved()
        for kw in (dict(source_epoch='new'),dict(as_of=LATER),dict(max_cycle_period=2)):
            with self.assertRaises(Conflict): self.step(**kw)
            self.assertEqual(before,self.saved())
        self.c.db.execute("UPDATE loop_jobs_v1 SET checksum='bad'")
        with self.assertRaises(Conflict): self.step()

    def test_isolation_and_empty(self):
        self.j.commit('a',[attempt(1)])
        with Journal(self.root,'B') as other:
            for _ in range(5):
                r=self.c.step(other,job='job',source_epoch='fixture',as_of=T,caps=self.caps,**self.limits)
                if r['complete']: break
            self.assertTrue(r['complete']); self.assertEqual(r['report']['items'],[])
        self.assertEqual(self.drain(),self.oracle())
