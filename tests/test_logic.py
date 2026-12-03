import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.journal import Conflict, Journal
from aco.logic import LogicCaps, audit_logic
from tests.test_journal import T, LATER, event, proof


def lit(value, subject='service'):
    return dict(scope='fixture', subject=subject, predicate='state', value=value)


def fact(i, value, subject='service', **kw):
    return event(i, 'claim:'+i, 'fact', lit(value, subject), evidence=['p1'], **kw)


def rule(i, before, after, **kw):
    return event(i, 'logic:rule:'+i, 'constraint', {'if': [before], 'then': after}, **kw)


def derive(i, r, premises, conclusion, **kw):
    return event(i, 'logic:derive:'+i, 'decision', dict(rule=r, premises=premises, conclusion=conclusion), **kw)


class LogicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.root = tmp.name
        self.caps = LogicCaps(100, 10000, 100000, 1000, 10000)
        self.j.commit('base', [proof(), fact('a', 'ready')])

    def audit(self, at=T, caps=None):
        return json.loads(audit_logic(self.j, as_of=at, caps=caps or self.caps))

    def chain(self):
        self.j.commit('chain', [rule('r',lit('ready'),lit('go','task')),
            rule('s',lit('go','task'),lit('done','result')),
            derive('d','r',['a'],lit('go','task')),
            derive('e','s',['d'],lit('done','result'))])

    def test_chain_advisory_and_deterministic(self):
        self.chain(); before=self.j.recover(as_of=T)
        r=self.audit(); self.assertEqual(r['matched_rules'], ['d','e'])
        self.assertEqual(r['status'],'no_detected_issue')
        self.assertFalse(r['truth_verified']); self.assertFalse(r['action_authorized'])
        self.assertEqual(r,self.audit()); self.assertEqual(before,self.j.recover(as_of=T))

    def test_mismatch_and_downstream(self):
        self.j.commit('x',[rule('r',lit('ready'),lit('go','task')),
            derive('d','r',['a'],lit('done','task')),derive('e','r',['d'],lit('go','task'))])
        self.assertEqual(self.audit()['issues'],[dict(id='d',reason='rule_mismatch'),
            dict(id='e',reason='premise_unavailable_or_disputed')])

    def test_cycles_and_downstream(self):
        self.j.commit('x',[rule('r',lit('go','task'),lit('go','task')),
            derive('d','r',['e'],lit('go','task')),derive('e','r',['d'],lit('go','task')),
            derive('f','r',['d'],lit('go','task'))])
        self.assertEqual(self.audit()['issues'],[dict(id=i,reason='cycle_or_cycle_dependency') for i in 'def'])

    def test_contradictory_facts_cannot_support(self):
        self.chain(); self.j.commit('x',[fact('b','stopped')]); r=self.audit()
        self.assertEqual(r['matched_rules'],[]); self.assertEqual(len(r['disagreements']),1)
        self.assertEqual(r['issues'][0]['reason'],'premise_unavailable_or_disputed')

    def test_derived_conflict_is_reported(self):
        self.chain(); self.j.commit('x',[fact('b','stop','task')]); r=self.audit()
        self.assertEqual(r['status'],'review_required'); self.assertEqual(len(r['disagreements']),1)
        self.assertFalse(r['truth_verified'])

    def test_proof_revision_and_expired_rule(self):
        self.j.commit('x',[rule('r',lit('ready'),lit('go','task'),expires=LATER),
            derive('d','r',['a'],lit('go','task'))]); self.assertEqual(self.audit()['matched_rules'],['d'])
        p=proof()|dict(id='p2',version=2,supersedes='p1',at=LATER)
        self.j.commit('y',[p]); r=self.audit(LATER)
        self.assertEqual(r['matched_rules'],[]); self.assertEqual(r['issues'],[
            dict(id='d',reason='rule_unavailable'),dict(id='r',reason='critical_unavailable')])

    def test_hypothesis_and_cross_project_reference(self):
        self.j.commit('x',[event('h','claim:h','hypothesis',lit('ready')),
            rule('r',lit('ready'),lit('go','task')),derive('d','r',['h'],lit('go','task')),
            derive('e','r',['foreign'],lit('go','task'))])
        with Journal(self.root,'B') as b: b.commit('b',[proof(),fact('foreign','ready')])
        self.assertEqual(self.audit()['matched_rules'],[]); self.assertEqual(len(self.audit()['issues']),2)

    def test_limits_interruption_and_malformed(self):
        self.chain()
        for cap in (replace(self.caps,rows=1),replace(self.caps,visits=1),replace(self.caps,output_bytes=1)):
            with self.assertRaises(LimitExceeded): self.audit(caps=cap)
        with patch('aco.logic.checkpoint',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.audit()
        self.assertFalse(self.j._db.in_transaction); self.assertEqual(self.audit()['matched_rules'],['d','e'])
        self.j.commit('bad',[event('bad','logic:rule:bad','constraint',{})])
        with self.assertRaises(Conflict): self.audit()
