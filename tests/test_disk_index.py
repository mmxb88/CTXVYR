import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.disk_index import advance, find
from aco.journal import Conflict, Journal
from aco.relevance import IndexCaps, SearchCaps, build_index, search
from aco.retrieval import RetrievalCaps
from tests.test_journal import T, LATER, event, proof


class DiskIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'index.sqlite'
        self.j = Journal(self.root,'A'); self.addCleanup(self.j.close)
        self.ic = IndexCaps(1000,10000,1000000,10000)
        self.sc = SearchCaps(1000,20,1000,100,100000)
        self.rc = RetrievalCaps(100,1000,10000,1000000,1000000)

    def advance(self, **kw):
        opts = dict(source_epoch='fixture',as_of=T,caps=self.ic,max_postings=10000)
        return advance(self.path,self.j,**(opts|kw))

    def find(self,query='mémoire',**kw):
        opts = dict(source_epoch='fixture',as_of=T,query=query,limit=10,caps=self.sc,retrieval_caps=self.rc)
        return json.loads(find(self.path,self.j,**(opts|kw)))

    def oracle(self,query='mémoire',at=T):
        index = build_index(self.j,source_epoch='fixture',as_of=at,caps=self.ic)
        return json.loads(search(self.j,index,source_epoch='fixture',as_of=at,query=query,limit=10,caps=self.sc,retrieval_caps=self.rc))

    def test_delta_only_and_parity(self):
        self.j.commit('base',[event('a','old',value='mémoire')]+[event(str(i),'noise:'+str(i),value='irrelevant') for i in range(300)])
        self.assertEqual(self.advance()['decoded_rows'],301)
        self.j.commit('next',[event('b','old',value='new',version=2,supersedes='a')])
        with patch.object(self.j,'_decode',wraps=self.j._decode) as dec:
            self.assertEqual(self.advance()['decoded_rows'],1)
            self.assertEqual(dec.call_count,1)
            self.assertEqual(self.advance()['decoded_rows'],0)
        for q in ('mémoire','new'):
            self.assertEqual(self.find(q),self.oracle(q))
        self.assertEqual(self.find('new')['matches'],[{'key':'old','score':1}])

    def test_fixed_time_future_expiry(self):
        self.j.commit('c',[event('a','old',value='mémoire'),event('b','old',value='new',version=2,supersedes='a',at=LATER),event('e','expiry',value='mémoire',expires=LATER)])
        self.advance(); self.assertEqual(self.find(),self.oracle())
        with self.assertRaises(Conflict): self.advance(as_of=LATER)
        with self.assertRaises(Conflict): self.find(as_of=LATER)
        self.path=self.root/'later.sqlite'; self.advance(as_of=LATER)
        self.assertEqual(self.find(as_of=LATER),self.oracle(at=LATER))

    def test_stale_empty_commit_and_reopen(self):
        self.j.commit('c',[event(value='mémoire')]); self.advance()
        self.j.commit('empty',[])
        with self.assertRaises(Conflict): self.find()
        self.assertEqual(self.advance()['decoded_rows'],0)
        self.assertEqual(self.find(),self.oracle())

    def test_invalidated_proof(self):
        p=proof(); self.j.commit('c',[p,event('a','claim',kind='fact',value='mémoire',evidence=['p1'])]); self.advance()
        self.j.commit('next',[dict(p,id='p2',version=2,supersedes='p1')]); self.advance()
        self.assertEqual(self.find(),self.oracle()); self.assertEqual(self.find()['matches'],[])

    def test_rollback_and_retry(self):
        self.j.commit('c',[event('a','a',value='mémoire')]); self.advance()
        self.j.commit('next',[event('b','a',value='new',version=2,supersedes='a'),event('c','c',value='new')])
        for kwargs in (dict(caps=replace(self.ic,rows=1)),dict(caps=replace(self.ic,postings=1)),dict(max_postings=2)):
            with self.assertRaises(LimitExceeded): self.advance(**kwargs)
            with self.assertRaises(Conflict): self.find()
            self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.advance()['decoded_rows'],2); self.assertEqual(self.find('new'),self.oracle('new'))

    def test_interruption_after_delete(self):
        self.j.commit('c',[event('a','a',value='mémoire')]); self.advance()
        self.j.commit('next',[event('b','a',value='new',version=2,supersedes='a')])
        with patch('aco.disk_index._terms',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt): self.advance()
        self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.advance()['decoded_rows'],1); self.assertEqual(self.find('new'),self.oracle('new'))

    def test_isolation_epoch_and_samefile(self):
        self.j.commit('c',[event(value='mémoire')]); self.advance()
        with self.assertRaises(Conflict): self.advance(source_epoch='other')
        with Journal(self.root,'B') as b:
            opts=dict(source_epoch='fixture',as_of=T,caps=self.ic,max_postings=10000)
            b.commit('c',[event(value='other')]); advance(self.path,b,**opts)
            self.assertEqual(self.find(),self.oracle())
        self.path=Path(self.j._db.execute('PRAGMA database_list').fetchone()[2])
        with self.assertRaises(Conflict): self.advance()

    def test_search_budget_and_source_corruption(self):
        self.j.commit('c',[event('a','a',value='mémoire'),event('b','b',value='mémoire')]); self.advance()
        with self.assertRaises(LimitExceeded): self.find(caps=replace(self.sc,posting_visits=1))
        self.j._db.execute('UPDATE events SET body=? WHERE seq=1',('{}',))
        with self.assertRaises(ValueError): self.find()
        self.assertFalse(self.j._db.in_transaction)
