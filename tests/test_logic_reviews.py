import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal, digest
from aco.logic import LogicCaps, audit_logic
from aco.logic_reviews import ReviewPolicy, make_receipt
from tests.test_journal import T, LATER, event, proof
from tests.test_logic import lit, fact, rule, derive


class LogicReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = tmp.name; self.j = Journal(self.root, 'A')
        self.addCleanup(lambda: self.j.close())
        self.caps = LogicCaps(100, 10000, 100000, 3000, 50000)
        self.policy = ReviewPolicy(2, 1)
        self.j.commit('base',[proof(), fact('a','ready'),
            rule('r',lit('ready'),lit('go','task')),
            derive('d','r',['a'],lit('go','task')),fact('b','stop','task')])

    def audit(self, **kw):
        return json.loads(audit_logic(self.j, **(dict(as_of=T,caps=self.caps,propagate=True,review_policy=self.policy)|kw)))

    def receipt(self, item=None, **kw):
        return make_receipt('A', item or self.audit()['review_items'][0],
                            **(dict(at=T,source='fixture host',outcome='inconclusive')|kw))

    def linked_revision(self, i='b2', version=2, prior='b'):
        p=event('p'+i,'proof:'+i,'evidence',dict(content=i,sha256=digest(i)))
        self.j.commit('change:'+i,[p,event(i,'claim:b','fact',lit('stop','task'),
            evidence=[p['id']],version=version,supersedes=prior)])

    def test_persisted_receipt_no_resolution(self):
        r=self.audit(); item=r['review_items'][0]; self.assertEqual(item['status'],'review_proposed')
        self.assertEqual(item['dependency_ids'],['a','b','d','p1','r'])
        rec=self.receipt(item); self.j.commit('receipt',[rec]); self.j.commit('receipt',[rec])
        self.j.close(); self.j=Journal(self.root,'A'); r=self.audit()
        self.assertEqual(r['review_items'][0]['status'],'await_new_basis')
        self.assertEqual(r['review_items'][0]['attempts_recorded'],1)
        self.assertEqual(r['quarantined'],['d']); self.assertEqual(r['status'],'review_required')
        self.assertFalse(r['action_authorized']); self.assertEqual(r['review_receipts_written'],0)

    def test_unlinked_proof_does_not_reopen(self):
        item=self.audit()['review_items'][0]; self.j.commit('receipt',[self.receipt(item)])
        self.j.commit('unrelated',[event('p2','proof:other','evidence',dict(content='new',sha256=digest('new')))])
        now=self.audit()['review_items'][0]; self.assertEqual(now['basis'],item['basis'])
        self.assertEqual(now['status'],'await_new_basis')

    def test_linked_proof_reopens_until_cap(self):
        self.j.commit('receipt1',[self.receipt()]); self.linked_revision()
        item=self.audit()['review_items'][0]; self.assertEqual(item['status'],'review_proposed')
        self.assertIn('pb2',item['dependency_ids']); self.j.commit('receipt2',[self.receipt(item)])
        self.linked_revision('b3',3,'b2'); self.assertEqual(self.audit()['review_items'][0]['status'],'attempt_limit_reached')

    def test_future_receipt_not_visible(self):
        self.j.commit('future',[self.receipt(at=LATER)])
        self.assertEqual(self.audit()['review_items'][0]['status'],'review_proposed')
        self.assertEqual(self.audit(as_of=LATER)['review_items'][0]['status'],'await_new_basis')

    def test_bad_historical_receipt_not_hidden(self):
        rec=self.receipt(); self.j.commit('receipt',[rec])
        self.j.commit('bad',[rec|dict(id='bad',version=2,supersedes=rec['id'])])
        with self.assertRaises(Conflict): self.audit()

    def test_project_and_receipt_validation(self):
        item=self.audit()['review_items'][0]
        with self.assertRaises(Conflict): make_receipt('B',item,at=T,source='fixture',outcome='reviewed')
        with self.assertRaises(Conflict): self.receipt(item|dict(status='deferred'))
        with Journal(self.root,'B') as b:
            b.commit('foreign',[self.receipt(item)])
            with self.assertRaises(Conflict): audit_logic(b,as_of=T,caps=self.caps,propagate=True,review_policy=self.policy)

    def test_limits_and_no_write(self):
        before=self.j.recover(as_of=T)
        self.assertEqual(self.audit(review_policy=ReviewPolicy(2,0))['review_items'][0]['status'],'deferred')
        with self.assertRaises(ValueError): self.audit(propagate=False)
        with self.assertRaises(LimitExceeded): self.audit(caps=replace(self.caps,output_bytes=1))
        from aco.logic_reviews import plan_reviews
        def interrupted(*args):
            with patch('aco.logic.checkpoint',side_effect=KeyboardInterrupt): return plan_reviews(*args)
        with patch('aco.logic.plan_reviews',side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt): self.audit()
        self.assertEqual(before,self.j.recover(as_of=T)); self.assertFalse(self.j._db.in_transaction)

    def test_legacy_unchanged_and_resolved_conflict(self):
        self.assertEqual(self.audit(review_policy=None)['schema'],'aco-logic-audit-v2')
        self.j.commit('receipt',[self.receipt()]); self.j.commit('fix',[event('b2','claim:b','fact',lit('go','task'),evidence=['p1'],version=2,supersedes='b')])
        self.assertEqual(self.audit()['review_items'],[])
        self.assertEqual(self.audit()['matched_rules'],['d'])
