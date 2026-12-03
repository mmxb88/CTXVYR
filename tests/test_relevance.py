import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal
from aco.relevance import IndexCaps, SearchCaps, build_index, search
from aco.retrieval import RetrievalCaps
from tests.test_journal import T, LATER, event, proof


class RelevanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root,'A'); self.addCleanup(self.j.close)
        self.ic = IndexCaps(1000,10000,1000000,10000)
        self.sc = SearchCaps(1000,20,1000,100,100000)
        self.rc = RetrievalCaps(100,1000,10000,1000000,1000000)

    def build(self, at=T, caps=None):
        return build_index(self.j,source_epoch='fixture',as_of=at,caps=caps or self.ic)

    def find(self, idx, query='mémoire', **kw):
        opts=dict(source_epoch='fixture',as_of=idx.as_of,query=query,limit=10,caps=self.sc,retrieval_caps=self.rc)
        return json.loads(search(self.j,idx,**(opts|kw)))

    def test_ranking_unicode_and_ties(self):
        self.j.commit('c',[event('a','mémoire-a',value='Mémoire'),event('b','b',value='Mémoire'),event('c','c',value='mémoire')])
        i=self.build()
        r=self.find(i,'ME\u0301MOIRE',limit=2)
        self.assertEqual(r['matches'],[{'key':'mémoire-a','score':3},{'key':'b','score':1}])
        self.assertTrue(r['truncated']); self.assertFalse(r['complete_context']); self.assertFalse(r['action_authorized'])
        self.assertEqual(r,self.find(i,'mémoire',limit=2))

    def test_selective_repeated_search(self):
        self.j.commit('c',[event('a','old',value='mémoire')]+[event(str(i),'noise:'+str(i),value='irrelevant') for i in range(300)])
        i=self.build(); self.assertEqual(i.decoded_rows,301)
        with patch.object(self.j,'recover',side_effect=AssertionError('full recover')), patch.object(self.j,'_decode',wraps=self.j._decode) as d:
            self.assertEqual(self.find(i)['matches'],[{'key':'old','score':1}]); self.assertEqual(d.call_count,1)
            self.assertEqual(self.find(i)['decoded_rows'],1); self.assertEqual(d.call_count,2)

    def test_proofs_and_backfill(self):
        p=proof(); q=dict(p,id='p2',key='q')
        self.j.commit('c',[p,q,event('a','mémoire',kind='fact',value='mémoire',evidence=['p1']),event('b','other',kind='fact',value='mémoire',evidence=['p2'])])
        self.j.commit('next',[dict(p,id='p3',version=2,supersedes='p1')])
        r=self.find(self.build(),limit=1)
        self.assertEqual(r['matches'],[{'key':'other','score':1}]); self.assertEqual(r['unavailable'],1)
        self.assertEqual({e['id'] for e in r['entries']},{'b','p2'})

    def test_future_expiry_and_revisions(self):
        self.j.commit('c',[event('a','old',value='mémoire'),event('b','old',value='new',version=2,supersedes='a',at=LATER),event('e','expiry',value='mémoire',expires=LATER)])
        self.assertEqual(len(self.find(self.build())['matches']),2)
        self.assertEqual(self.find(self.build(LATER))['matches'],[])
        self.assertEqual(self.find(self.build(LATER),'new')['matches'],[{'key':'old','score':1}])

    def test_stale_empty_commit_and_time(self):
        self.j.commit('c',[event(value='mémoire')]); i=self.build()
        with self.assertRaises(Conflict): self.find(i,as_of=LATER)
        self.j.commit('empty',[])
        with self.assertRaises(Conflict): self.find(i)
        self.assertEqual(len(self.find(self.build())['matches']),1)

    def test_foreign_and_epoch(self):
        i=self.build()
        with self.assertRaises(Conflict): self.find(i,source_epoch='other')
        with Journal(self.root,'B') as b:
            with self.assertRaises(Conflict): search(b,i,source_epoch='fixture',as_of=T,query='x',limit=1,caps=self.sc,retrieval_caps=self.rc)

    def test_caps_and_rollback(self):
        self.j.commit('c',[event('a','a',value='mémoire'),event('b','b',value='mémoire')]); i=self.build()
        for cap in (replace(self.ic,rows=1),replace(self.ic,input_bytes=i.input_bytes-1),replace(self.ic,row_bytes=1),replace(self.ic,postings=1)):
            with self.assertRaises(LimitExceeded): self.build(caps=cap)
            self.assertFalse(self.j._db.in_transaction)
        for cap in (replace(self.sc,posting_visits=1),replace(self.sc,candidates=1),replace(self.sc,query_bytes=1),replace(self.sc,output_bytes=1)):
            with self.assertRaises(LimitExceeded): self.find(i,caps=cap)
        r=self.find(i); self.assertEqual(r,self.find(i,caps=replace(self.sc,posting_visits=2,candidates=2)))

    def test_corruption_and_empty(self):
        self.assertEqual(self.find(self.build())['matches'],[])
        with self.assertRaises(ValueError): self.find(self.build(),'!!!')
        self.j.commit('c',[event(value='mémoire')]); i=self.build()
        self.j._db.execute('UPDATE events SET body=?',('{}',))
        with self.assertRaises(ValueError): self.find(i)
        with self.assertRaises(ValueError): self.build()
        self.assertFalse(self.j._db.in_transaction)

    def test_change_during_verification(self):
        self.j.commit('c',[event(value='mémoire')]); i=self.build()
        from aco.retrieval import retrieve
        def changed(j,**kw):
            result=retrieve(j,**kw); j.commit('new',[]); return result
        with patch('aco.relevance.retrieve',side_effect=changed), self.assertRaises(Conflict): self.find(i)

    def test_dependency_only_for_selected_roots(self):
        p=proof(); q=dict(p,id='p2',key='q',evidence=['p1']); r=dict(p,id='p3',key='r')
        self.j.commit('c',[p,q,r,event('a','mémoire',kind='fact',value='mémoire',evidence=['p2']),event('b','other',kind='fact',value='mémoire',evidence=['p3'])])
        self.assertEqual({e['id'] for e in self.find(self.build(),limit=1)['entries']},{'a','p1','p2'})
