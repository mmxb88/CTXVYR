import json
import sqlite3
import unittest

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal, canonical, digest
from aco.disk_index import advance, find
from tests import test_disk_index as disk
from tests import test_persistent_index as persistent
from tests.test_journal import T, event


class DiskCacheStability(unittest.TestCase):
    setUp = disk.DiskIndexTests.setUp
    advance = disk.DiskIndexTests.advance
    find = disk.DiskIndexTests.find
    oracle = disk.DiskIndexTests.oracle

    def seed(self):
        self.j.commit('base', [event('a','alpha',value='mémoire')])
        self.advance()

    def mutate(self, fn):
        with sqlite3.connect(self.path) as db:
            body = db.execute('SELECT body FROM disk_meta_v1 WHERE project=\'A\'').fetchone()[0]
            value = fn(json.loads(body))
            db.execute('UPDATE disk_meta_v1 SET body=?,sha=? WHERE project=\'A\'', (canonical(value),digest(value)))

    def test_orphan_postings_fail_closed_and_other_project_unchanged(self):
        self.seed()
        with Journal(self.root,'B') as b:
            b.commit('base',[event('b','other',value='mémoire')])
            opts=dict(source_epoch='fixture',as_of=T,caps=self.ic,max_postings=10000)
            advance(self.path,b,**opts)
            with sqlite3.connect(self.path) as db:
                db.execute("DELETE FROM disk_meta_v1 WHERE project='A'")
                before = db.execute('SELECT * FROM disk_post_v1 ORDER BY 1,2,3').fetchall()
            for call in (self.advance,self.find):
                with self.assertRaises(Conflict): call()
            with sqlite3.connect(self.path) as db:
                self.assertEqual(before,db.execute('SELECT * FROM disk_post_v1 ORDER BY 1,2,3').fetchall())
            result=json.loads(find(self.path,b,source_epoch='fixture',as_of=T,query='mémoire',limit=5,caps=self.sc,retrieval_caps=self.rc))
            self.assertEqual(result['matches'],[{'key':'other','score':1}])
        self.assertFalse(self.j._db.in_transaction)

    def test_malformed_metadata_and_pin(self):
        self.seed()
        with sqlite3.connect(self.path) as db:
            original = db.execute('SELECT body,sha FROM disk_meta_v1').fetchone()
        for fn in (lambda d: [],lambda d:dict(d,pin=[True,'base',1,'0'*64]),
                   lambda d:dict(d,pin=[1,'base',0,'0'*64]),
                   lambda d:dict(d,postings=True),lambda d:dict(d,extra=1)):
            self.mutate(fn)
            for call in (self.advance,self.find):
                with self.assertRaises(Conflict): call()
                self.assertFalse(self.j._db.in_transaction)
            with sqlite3.connect(self.path) as db:
                db.execute('UPDATE disk_meta_v1 SET body=?,sha=?',original)
        self.assertEqual(self.find(),self.oracle())

    def test_missing_all_postings_and_zero_count_refused(self):
        self.seed(); self.mutate(lambda d:dict(d,postings=0))
        with self.assertRaises(Conflict): self.advance()
        with self.assertRaises(Conflict): self.find()
        self.mutate(lambda d:dict(d,postings=2))
        with sqlite3.connect(self.path) as db: db.execute('DELETE FROM disk_post_v1')
        with self.assertRaises(Conflict): self.advance()
        with self.assertRaises(Conflict): self.find()

    def test_fractional_weight_refused_on_query(self):
        self.seed()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE disk_post_v1 SET weight=1.5 WHERE term='mémoire'")
        with self.assertRaises(Conflict): self.find()
        self.assertFalse(self.j._db.in_transaction)

    def test_empty_checkpoint_and_delta(self):
        self.j.commit('empty',[]); self.advance()
        self.assertEqual(self.find(),self.oracle())
        self.j.commit('next',[event('a','alpha',value='mémoire')])
        self.assertEqual(self.advance()['decoded_rows'],1)
        self.assertEqual(self.advance()['decoded_rows'],0)
        self.assertEqual(self.find(),self.oracle())


class PersistentCacheStability(unittest.TestCase):
    setUp = persistent.PersistentIndexTests.setUp
    build = persistent.PersistentIndexTests.build
    save = persistent.PersistentIndexTests.save
    load = persistent.PersistentIndexTests.load

    def test_malformed_objects_and_posting_pairs(self):
        self.save()
        with sqlite3.connect(self.path) as db:
            original=db.execute('SELECT body,sha FROM lexical_cache_v1').fetchone()
        for value in ([],dict(json.loads(original[0]),postings=[]),
                      dict(json.loads(original[0]),postings={'memo':[1]}),
                      dict(json.loads(original[0]),pin=[True,'base',2,'0'*64]),
                      dict(json.loads(original[0]),postings={'memo':[['other']]})):
            with sqlite3.connect(self.path) as db:
                db.execute('UPDATE lexical_cache_v1 SET body=?,sha=?',(canonical(value),digest(value)))
            with self.assertRaises(Conflict): self.load()
        with sqlite3.connect(self.path) as db:
            db.execute('UPDATE lexical_cache_v1 SET body=?,sha=?',original)
        self.assertEqual(self.load(),self.build())

    def test_posting_budget_and_reopen(self):
        self.save(); original=self.load()
        n=sum(map(len,original.postings.values()))
        with self.assertRaises(LimitExceeded): self.load(max_postings=n-1)
        self.assertEqual(self.load(max_postings=n),original)

    def test_invalid_json_is_controlled(self):
        self.save()
        with sqlite3.connect(self.path) as db:
            db.execute('UPDATE lexical_cache_v1 SET body=?',('{',))
        with self.assertRaises(Conflict): self.load()
