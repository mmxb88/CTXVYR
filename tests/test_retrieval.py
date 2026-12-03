import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal
from aco.retrieval import RetrievalCaps, retrieve
from tests.test_journal import T, LATER, event, proof


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A'); self.addCleanup(self.j.close)
        self.caps = RetrievalCaps(10, 100, 10000, 100000, 100000)

    def get(self, keys=('claim',), at=T, caps=None, journal=None):
        return json.loads(retrieve(journal or self.j, keys=keys, as_of=at, caps=caps or self.caps))

    def test_selective_old_key(self):
        self.j.commit('old', [event()])
        self.j.commit('noise', [event('n'+str(i), 'noise'+str(i)) for i in range(300)])
        with patch.object(self.j, 'recover', side_effect=AssertionError('full scan')):
            r = self.get()
        self.assertEqual(r['decoded_rows'], 1)
        self.assertEqual([e['id'] for e in r['entries']], ['h1'])
        self.assertFalse(r['complete_context']); self.assertFalse(r['action_authorized'])

    def test_transitive_proof_and_provenance(self):
        p = proof(); q = dict(p, id='p2', key='second', evidence=['p1'])
        self.j.commit('c', [p, q, event(kind='fact', evidence=['p2'])])
        r = self.get()
        self.assertEqual({e['id'] for e in r['entries']}, {'h1','p1','p2'})
        self.assertTrue(all(e['source']=='fixture' for e in r['entries']))

    def test_future_and_expiry_no_fallback(self):
        self.j.commit('c', [event(), event('h2', version=2, supersedes='h1', at=LATER)])
        self.assertEqual(self.get()['entries'][0]['id'], 'h1')
        self.assertEqual(self.get(at=LATER)['entries'][0]['id'], 'h2')
        self.j.commit('d', [event('e1','other',expires=LATER)])
        self.assertEqual(self.get(['other'],LATER)['statuses'][0]['status'],'expired')

    def test_superseded_transitive_proof(self):
        p=proof(); q=dict(p,id='p2',key='second',evidence=['p1'])
        self.j.commit('c',[p,q,event(kind='fact',evidence=['p2'])])
        self.j.commit('d',[dict(p,id='p3',version=2,supersedes='p1')])
        r=self.get(); self.assertEqual(r['entries'],[])
        self.assertEqual(r['statuses'][0]['status'],'unsupported')

    def test_exact_budgets_and_rollback(self):
        self.j.commit('c',[proof(),event(kind='fact',evidence=['p1'])])
        r=self.get(); exact=replace(self.caps,rows=r['decoded_rows'],input_bytes=r['input_bytes'])
        self.assertEqual(self.get(caps=exact),r)
        for cap in (replace(exact,rows=exact.rows-1),replace(exact,input_bytes=exact.input_bytes-1),replace(exact,row_bytes=10),replace(exact,output_bytes=1)):
            with self.assertRaises(LimitExceeded): self.get(caps=cap)
            self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.get(),r)

    def test_isolation_determinism_and_missing(self):
        self.j.commit('c',[event()])
        with Journal(self.root,'B') as b:
            self.assertEqual(self.get(journal=b)['statuses'][0]['status'],'missing')
        self.assertEqual(self.get(['z','claim','claim']),self.get(['claim','z']))

    def test_corruption_and_active_transaction(self):
        self.j.commit('c',[event()])
        self.j._db.execute('UPDATE events SET sha256=?',('bad',))
        with self.assertRaises(Conflict): self.get()
        self.assertFalse(self.j._db.in_transaction)
        self.j._db.execute('BEGIN')
        try:
            with self.assertRaises(Conflict): self.get()
            self.assertTrue(self.j._db.in_transaction)
        finally: self.j._db.execute('ROLLBACK')

    def test_invalid_caps_and_empty(self):
        with self.assertRaises(ValueError): RetrievalCaps(True,1,1,1,1)
        with self.assertRaises(LimitExceeded): self.get(['a','b'],caps=replace(self.caps,keys=1))
        self.assertEqual(self.get([])['entries'],[])
        self.assertIsNone(self.get([])['checkpoint'])
