import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.anti_loop import diagnose_loops
from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_loops import ChunkedLoops
from aco.incremental_loops import ReplayRequired
from aco.journal import Conflict, Journal
from aco.single_scan import SingleScanLoops
from tests.test_anti_loop import attempt
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class SingleScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root,'A'); self.addCleanup(self.j.close)
        self.path = self.root/'scan.sqlite'
        self.c = SingleScanLoops(self.path); self.addCleanup(lambda: self.c.close())
        self.j.commit('base',[event('o1','goal','objective'),proof(),task()])
        self.opts = dict(job='job',source_epoch='fixture',as_of=T,
                         caps=SliceCaps(2,10000,20000,1000,200000),
                         max_attempts=10,max_stagnant=3,max_cycle_period=3,max_receipts=20)

    def step(self, **kw): return self.c.step(self.j,**(self.opts|kw))

    def drain(self, **kw):
        for _ in range(100):
            r = self.step(**kw)
            self.assertLessEqual(r['rows'],kw.get('caps',self.opts['caps']).rows)
            self.assertFalse(r['action_authorized'])
            if r['complete']: return r['report']
            self.assertIsNone(r['report'])
        self.fail('did not finish')

    def oracle(self, at=T):
        return diagnose_loops(self.j,as_of=at,**{k:v for k,v in self.opts.items() if k.startswith('max_')})

    def saved(self):
        return self.c.db.execute('SELECT payload,checksum FROM loop_jobs_v2 WHERE project=? AND job=?',('A','job')).fetchone()

    def test_single_scan_and_parity(self):
        self.j.commit('a',[attempt(i,x) for i,x in enumerate('ABAB',1)])
        expected=self.oracle()
        with patch.object(self.j,'_decode',wraps=self.j._decode) as d, patch.object(self.j,'recover',side_effect=AssertionError('full recovery')):
            self.assertEqual(self.drain(),expected)
            self.assertEqual(d.call_count,expected['cursor'])
            self.assertEqual(self.step()['report'],expected)
            self.assertEqual(d.call_count,expected['cursor'])

    def test_reopen_and_pin(self):
        self.j.commit('a',[attempt(1)])
        expected=self.oracle(); self.step(); self.c.close(); self.c=SingleScanLoops(self.path)
        self.j.commit('b',[attempt(2)])
        self.assertEqual(self.drain(),expected)
        self.assertEqual(self.drain(job='new'),self.oracle())

    def test_future_revision_and_receipts(self):
        self.j.commit('a',[attempt(1),event('p2','proof','evidence',proof()['value'],version=2,supersedes='p1',at=LATER),attempt(2,at=LATER)])
        self.assertEqual(self.drain(),self.oracle())
        self.assertEqual(self.drain(job='later',as_of=LATER),self.oracle(LATER))

    def test_regression_requires_general_replay(self):
        self.j.commit('a',[task('b1','task:b'),attempt(1,at=LATER),attempt(1,key='task:b',at=T)])
        while self.step(as_of=LATER,caps=replace(self.opts['caps'],rows=1))['scan']<5: pass
        before=self.saved()
        with self.assertRaises(ReplayRequired): self.step(as_of=LATER)
        self.assertEqual(self.saved(),before)
        other=ChunkedLoops(self.root/'general.sqlite'); self.addCleanup(other.close)
        for _ in range(100):
            r=other.step(self.j,**(self.opts|dict(as_of=LATER)))
            if r['complete']: break
        self.assertEqual(r['report'],self.oracle(LATER))

    def test_rollback_and_budgets(self):
        self.step(); before=self.saved()
        with self.assertRaises(LimitExceeded): self.step(caps=replace(self.opts['caps'],row_bytes=1))
        self.assertEqual(before,self.saved())
        with patch.object(self.j,'_decode',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.step()
        self.assertEqual(before,self.saved()); self.assertEqual(self.drain(),self.oracle())

    def test_corruption_and_identity(self):
        self.step(); before=self.saved()
        with self.assertRaises(Conflict): self.step(source_epoch='other')
        self.assertEqual(before,self.saved())
        self.c.db.execute("UPDATE loop_jobs_v2 SET checksum='bad'")
        with self.assertRaises(Conflict): self.step()
