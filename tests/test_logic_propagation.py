import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Journal
from aco.logic import LogicCaps, audit_logic
from tests.test_journal import T, event, proof
from tests.test_logic import lit, fact, rule, derive


class LogicPropagationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.caps = LogicCaps(100, 10000, 100000, 2000, 50000)
        self.j.commit('base', [proof(), fact('a', 'ready'),
            rule('r', lit('ready'), lit('go','task')),
            rule('s', lit('go','task'), lit('done','result')),
            rule('u', lit('ready'), lit('yes','independent')),
            derive('d','r',['a'],lit('go','task')),
            derive('e','s',['d'],lit('done','result')),
            derive('f','u',['a'],lit('yes','independent'))])

    def audit(self, **kw):
        return json.loads(audit_logic(self.j, **(dict(as_of=T,caps=self.caps,propagate=True)|kw)))

    def conflict(self):
        self.j.commit('conflict',[fact('b','stop','task')])

    def test_transitive_quarantine_preserves_independent(self):
        self.conflict(); r = self.audit()
        self.assertEqual(r['syntactic_matches'], ['d','e','f'])
        self.assertEqual(r['matched_rules'], ['f'])
        self.assertEqual(r['quarantined'], ['d','e'])
        self.assertEqual(r['conflict_reviews'][0]['affected'], ['d','e'])
        self.assertFalse(r['truth_verified']); self.assertFalse(r['action_authorized'])

    def test_two_derived_alternatives(self):
        self.j.commit('alternative',[rule('v',lit('ready'),lit('stop','task')),
            derive('g','v',['a'],lit('stop','task'))])
        self.assertEqual(self.audit()['quarantined'], ['d','e','g'])

    def test_overlapping_conflicts(self):
        self.conflict(); self.j.commit('other',[fact('c','failed','result')])
        r = self.audit(); self.assertEqual(r['quarantined'], ['d','e'])
        self.assertEqual(sorted(x['affected'] for x in r['conflict_reviews']), [['d','e'],['e']])
        self.assertEqual(len({x['review_id'] for x in r['conflict_reviews']}),2)

    def test_stable_review_id_unrelated_append(self):
        self.conflict(); r = self.audit()
        self.j.commit('unrelated',[event('z','note:z','hypothesis')])
        s = self.audit(); self.assertNotEqual(r['checkpoint'],s['checkpoint'])
        self.assertEqual(r['conflict_reviews'],s['conflict_reviews'])
        self.assertFalse(s['review_receipts_persisted'])

    def test_revision_removes_conflict(self):
        self.conflict(); self.j.commit('correct',[event('b2','claim:b','fact',lit('go','task'),
            evidence=['p1'],version=2,supersedes='b')])
        r=self.audit(); self.assertEqual(r['quarantined'],[])
        self.assertEqual(r['matched_rules'],['d','e','f'])

    def test_legacy_and_no_conflict(self):
        self.assertEqual(self.audit()['matched_rules'],['d','e','f'])
        self.conflict(); old=self.audit(propagate=False)
        self.assertEqual(old['schema'],'aco-logic-audit-v1')
        self.assertEqual(old['matched_rules'],['d','e','f'])
        self.assertNotIn('quarantined',old)
        with self.assertRaises(ValueError): self.audit(propagate=1)

    def test_base_conflict_already_rejected(self):
        self.j.commit('base-conflict',[fact('b','stopped')]); r=self.audit()
        self.assertEqual(r['matched_rules'],[]); self.assertEqual(r['syntactic_matches'],[])
        self.assertEqual(r['conflict_reviews'][0]['affected'],[])
        self.assertEqual(r['status'],'review_required')

    def test_shared_budget_and_interruption(self):
        self.conflict()
        # Find the exact L12-A threshold, then show that L12-B cannot bypass it.
        for n in range(1,self.caps.visits):
            try: self.audit(propagate=False,caps=replace(self.caps,visits=n))
            except LimitExceeded: continue
            break
        else: self.fail('legacy threshold not found')
        with self.assertRaises(LimitExceeded): self.audit(caps=replace(self.caps,visits=n))
        with self.assertRaises(LimitExceeded): self.audit(caps=replace(self.caps,output_bytes=1))
        from aco.logic import _propagate
        def interrupted(*args):
            with patch('aco.logic.checkpoint',side_effect=KeyboardInterrupt): return _propagate(*args)
        with patch('aco.logic._propagate',side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt): self.audit()
        self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.audit()['matched_rules'],['f'])
