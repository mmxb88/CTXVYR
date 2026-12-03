import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.context import BudgetExceeded
from aco.disk_index import advance
from aco.hierarchy import compose
from aco.journal import Conflict, Journal
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class HierarchyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A'); self.addCleanup(self.j.close)
        self.u = ChunkedUnified(self.root/'cache', mode='single'); self.addCleanup(self.u.close)
        self.path = self.root/'index.sqlite'
        self.caps = SliceCaps(10, 10000, 100000, 1000, 1000000)
        self.j.commit('base', [proof(), event('o1','goal','objective',evidence=['p1']),
            task('a1','task:a',status='complete',evidence=['p1']), task('b1','task:b',deps=['task:a']),
            event('f1','fact','fact',value='memory',evidence=['p1']), event('h1','other',value='noise')])

    def prepare(self, job='job', at=T, index=True):
        while not self.u.current.step(self.j,job=job,source_epoch='fixture',as_of=at,caps=self.caps)['complete']:
            pass
        if index:
            advance(self.path,self.j,source_epoch='fixture',as_of=at,caps=IndexCaps(1000,10000,1000000,10000),max_postings=10000)

    def result(self, **kw):
        opts = dict(job='job',source_epoch='fixture',as_of=T,task_key='task:b',query='memory',limit=10,
            current_caps=self.caps,search_caps=SearchCaps(1000,20,1000,100,100000),
            retrieval_caps=RetrievalCaps(100,1000,10000,1000000,1000000),budget_bytes=100000)
        return compose(self.u,self.path,self.j,**(opts|kw))

    def test_tiers_and_proofs(self):
        self.prepare(); r=json.loads(self.result())
        self.assertEqual({e['id'] for e in r['immediate']},{'o1','p1'})
        self.assertEqual({e['id'] for e in r['working']},{'a1','b1'})
        self.assertEqual([e['id'] for e in r['retrieved']],['f1'])
        self.assertEqual([t['effective'] for t in r['tasks']],['complete','pending'])
        self.assertFalse(r['action_authorized']); self.assertFalse(r['complete_context'])
        self.assertFalse(r['history']['materialized'])

    def test_budget_mandatory_and_optional(self):
        self.prepare(); full=self.result()
        with self.assertRaises(BudgetExceeded) as err: self.result(budget_bytes=1)
        n=err.exception.required; limited=self.result(budget_bytes=n)
        self.assertEqual(len(limited),n); r=json.loads(limited)
        self.assertEqual(r['retrieved'],[]); self.assertEqual(r['omitted_matches'],1)
        self.assertEqual(self.result(budget_bytes=len(full)),full)
        with self.assertRaises(BudgetExceeded): self.result(budget_bytes=n-1)

    def test_no_source_recovery_and_determinism(self):
        self.prepare()
        with patch.object(self.j,'recover',side_effect=AssertionError('full history')):
            self.assertEqual(self.result(),self.result())

    def test_stale_and_incomplete(self):
        with self.assertRaises(Conflict): self.result()
        self.prepare(); self.j.commit('empty',[])
        with self.assertRaises(Conflict): self.result()
        self.prepare(job='new',index=False)
        with self.assertRaises(Conflict): self.result(job='new')
        self.prepare(job='new'); self.assertEqual(json.loads(self.result(job='new'))['checkpoint'],'empty')

    def test_expired_critical(self):
        self.j.commit('next',[event('o2','goal','objective',version=2,supersedes='o1',expires=LATER)])
        self.prepare(at=LATER)
        with self.assertRaisesRegex(Conflict,'critical entry unavailable'): self.result(as_of=LATER)

    def test_missing_dependency(self):
        self.j.commit('next',[task('c1','task:c',deps=['task:missing'])]); self.prepare()
        with self.assertRaisesRegex(Conflict,'required task missing'): self.result(task_key='task:c')

    def test_invalidated_proof(self):
        self.j.commit('next',[dict(proof(),id='p2',version=2,supersedes='p1')]); self.prepare()
        with self.assertRaisesRegex(Conflict,'critical entry unavailable'): self.result()

    def test_epoch_and_changed_during_search(self):
        self.prepare()
        with self.assertRaises(Conflict): self.result(source_epoch='other')
        from aco.disk_index import find
        def changed(*a,**kw):
            r=find(*a,**kw); self.j.commit('late',[]); return r
        with patch('aco.hierarchy.find',side_effect=changed),self.assertRaisesRegex(Conflict,'snapshot changed'):
            self.result()
