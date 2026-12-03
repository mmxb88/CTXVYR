import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal
from aco.persistent_index import load_index, save_index
from aco.relevance import IndexCaps, SearchCaps, build_index, search
from aco.retrieval import RetrievalCaps
from tests.test_journal import T, LATER, event


class PersistentIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root, 'A'); self.addCleanup(lambda: self.j.close())
        self.path = self.root / 'index.sqlite'
        self.opts = dict(source_epoch='fixture', max_bytes=100000, max_postings=1000)
        self.j.commit('base', [event('a','old',value='mémoire'), event('b','other',value='memo')])

    def build(self, at=T):
        return build_index(self.j, source_epoch='fixture', as_of=at, caps=IndexCaps(100,10000,100000,1000))

    def save(self, index=None, **kw):
        save_index(self.path,self.j,index or self.build(),**(self.opts|kw))

    def load(self, **kw):
        return load_index(self.path,self.j,as_of=T,**(self.opts|kw))

    def search(self, i):
        return search(self.j,i,source_epoch='fixture',as_of=T,query='mémoire',limit=5,
            caps=SearchCaps(100,10,100,100,100000), retrieval_caps=RetrievalCaps(100,100,10000,100000,100000))

    def test_restart_parity_without_source_decode(self):
        i=self.build(); expected=self.search(i); self.save(i)
        self.j.close(); self.j=Journal(self.root,'A')
        with patch.object(self.j,'_decode',side_effect=AssertionError('source decode')):
            restored=self.load()
        self.assertEqual(i,restored); self.assertEqual(expected,self.search(restored))

    def test_stale_empty_commit_and_replace(self):
        i=self.build(); self.save(i); self.j.commit('empty',[])
        with self.assertRaises(Conflict): self.load()
        with self.assertRaises(Conflict): self.save(i)
        self.save(); self.assertEqual(self.load(),self.build())

    def test_clock_epoch_and_missing_project(self):
        self.save()
        with self.assertRaises(Conflict): load_index(self.path,self.j,as_of=LATER,**self.opts)
        with self.assertRaises(Conflict): self.load(source_epoch='new')
        with Journal(self.root,'B') as b:
            with self.assertRaises(Conflict): load_index(self.path,b,as_of=T,**self.opts)
            idx=build_index(b,source_epoch='fixture',as_of=T,caps=IndexCaps(100,10000,100000,1000))
            save_index(self.path,b,idx,**self.opts)
            self.assertEqual(load_index(self.path,b,as_of=T,**self.opts),idx)
        self.assertEqual(self.load(),self.build())

    def test_exact_budgets(self):
        self.save(); i=self.load()
        with sqlite3.connect(self.path) as db:
            size=db.execute('SELECT length(body) FROM lexical_cache_v1').fetchone()[0]
        count=sum(map(len,i.postings.values()))
        self.assertEqual(self.load(max_bytes=size,max_postings=count),i)
        for caps in (dict(max_bytes=size-1),dict(max_postings=count-1)):
            with self.assertRaises(LimitExceeded): self.load(**caps)
            with self.assertRaises(LimitExceeded): self.save(i,**caps)
        self.assertEqual(self.load(),i)

    def test_corruption(self):
        self.save()
        with sqlite3.connect(self.path) as db: db.execute("UPDATE lexical_cache_v1 SET sha=?",('0'*64,))
        with self.assertRaises(Conflict): self.load()

    def test_interruption_rolls_back_replacement(self):
        self.save(); original=self.load(); self.j.commit('next',[]); new=self.build()
        def stop(): raise KeyboardInterrupt
        # Encoding checks execute first; stop at the final precommit checkpoint.
        calls=1+len(new.postings)+sum(map(len,new.postings.values()))
        with patch('aco.persistent_index.checkpoint',side_effect=[None]*(calls-1)+[KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt): self.save(new)
        with self.assertRaises(Conflict): self.load()
        with sqlite3.connect(self.path) as db:
            from aco.journal import canonical
            import json
            body=db.execute('SELECT body FROM lexical_cache_v1').fetchone()[0]
            self.assertEqual(json.loads(body)['pin'],list(original.pin))
        self.save(new); self.assertEqual(self.load(),new)

    def test_source_changes_before_commit(self):
        i=self.build(); self.save(i)
        calls=len(i.postings)+sum(map(len,i.postings.values()))
        def change(): self.j.commit('empty',[])
        with patch('aco.persistent_index.checkpoint',side_effect=[None]*calls+[None]) as check:
            check.side_effect=lambda: change() if check.call_count==calls+1 else None
            with self.assertRaises(Conflict): self.save(i)
        with self.assertRaises(Conflict): self.load()

    def test_reject_source_as_cache(self):
        src=self.j._db.execute('PRAGMA database_list').fetchone()[2]
        with self.assertRaises(Conflict): save_index(src,self.j,self.build(),**self.opts)
        self.assertIsNone(self.j._db.execute("SELECT name FROM sqlite_master WHERE name='lexical_cache_v1'").fetchone())
