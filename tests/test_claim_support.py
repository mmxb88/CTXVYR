import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.claim_support import SupportCaps, audit_claim_support
from aco.bounded import LimitExceeded
from aco.journal import Journal, Conflict, digest
from aco.sdk import CognitiveSession
from tests.test_journal import event, T, LATER


def literal(value='blue', subject='sample'):
    return dict(scope='fixture', subject=subject, predicate='color', value=value)


def evidence(ident='p', value='blue', project='A', subject='sample', **kw):
    content = dict(schema='aco-evidence-assertion-v1', project=project, claim=literal(value, subject))
    return event(ident, 'proof:'+ident, 'evidence', dict(content=content, sha256=digest(content)), **kw)


def claim(ident='f', value='blue', refs=('p',), kind='fact', **kw):
    return event(ident, 'claim:'+ident, kind, literal(value), evidence=list(refs), **kw)


class ClaimSupportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.caps = SupportCaps(100,10000,100000,1000,100000)

    def run_review(self, at=T, caps=None):
        before = self.j.recover(as_of=at)
        r = json.loads(audit_claim_support(CognitiveSession(self.j,'support',at),caps=caps or self.caps))
        for k in ('truth_verified','action_authorized','journal_write_authorized'):
            self.assertIs(r[k],False)
        self.assertEqual(before,self.j.recover(as_of=at))
        return {c['id']:c for c in r['claims']}

    def test_exact_is_not_truth_or_promotion(self):
        self.j.commit('a',[evidence(),claim(kind='hypothesis')])
        c=self.run_review()['f']; self.assertEqual(c['status'],'exact_declaration')
        self.assertEqual(c['matching_ids'],['p']); self.assertEqual(c['kind'],'hypothesis')
        self.assertIs(c['truth_verified'],False)

    def test_unrelated_and_unstructured_do_not_match(self):
        raw='blue'; self.j.commit('a',[evidence(subject='other'),event('q','q','evidence',dict(content=raw,sha256=digest(raw))),claim(refs=('p','q'))])
        c=self.run_review()['f']; self.assertEqual(c['status'],'no_exact_declaration'); self.assertEqual(c['other_ids'],['p','q'])

    def test_contrary_and_type_strict(self):
        self.j.commit('a',[evidence(value=True),evidence('q',value=1),claim(value=1,refs=('p','q'))])
        c=self.run_review()['f']; self.assertEqual(c['status'],'contrary_declaration'); self.assertEqual(c['matching_ids'],['q']); self.assertEqual(c['contrary_ids'],['p'])

    def test_disagreement_not_resolved_by_match(self):
        self.j.commit('a',[evidence(),evidence('q','red'),claim(),claim('g','red',('q',),kind='hypothesis')])
        self.assertEqual({x['status'] for x in self.run_review().values()},{'disputed_claim'})

    def test_expired_transitive_evidence(self):
        self.j.commit('a',[evidence('q',expires=LATER),evidence(evidence=['q']),claim()])
        self.assertEqual(self.run_review()['f']['status'],'exact_declaration')
        self.assertEqual(self.run_review(LATER)['f']['status'],'unavailable')

    def test_nested_match_not_direct(self):
        self.j.commit('a',[evidence('q'),evidence(subject='other',evidence=['q']),claim()])
        self.assertEqual(self.run_review()['f']['status'],'no_exact_declaration')

    def test_foreign_declaration_refused(self):
        self.j.commit('a',[evidence(project='B'),claim()])
        with self.assertRaises(Conflict): self.run_review()
        self.assertFalse(self.j._db.in_transaction)

    def test_limits_and_stale_session(self):
        self.j.commit('a',[evidence(),claim()]); s=CognitiveSession(self.j,'support',T)
        for caps in (replace(self.caps,rows=1),replace(self.caps,visits=1),replace(self.caps,output_bytes=1)):
            with self.assertRaises(LimitExceeded): audit_claim_support(s,caps=caps)
            self.assertFalse(self.j._db.in_transaction)
        self.j.commit('b',[event('x','x')])
        with self.assertRaises(Conflict): audit_claim_support(s,caps=self.caps)
        self.assertEqual(self.run_review()['f']['status'],'exact_declaration')
