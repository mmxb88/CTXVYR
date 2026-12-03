import hmac
import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.claim_quarantine import audit_quarantine
from aco.claim_support import SupportCaps, audit_claim_support
from aco.bounded import LimitExceeded
from aco.journal import Journal, Conflict, canonical
from aco.sdk import CognitiveSession
from aco.source_trust import Attestation, SourceKey, TrustPolicy
from tests.test_claim_support import evidence, claim
from tests.test_journal import T, LATER, event


class QuarantineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.key = SourceKey('k','fixture',b'x'*32,T,'2026-01-03T00:00:00.000000Z')
        self.policy = TrustPolicy('A','epoch','r1',(self.key,))
        self.caps = SupportCaps(100,10000,100000,1000,100000)

    def sign(self, p):
        raw = canonical(['aco-source-attestation-v1','A','epoch','k',T,p]).encode('ascii')
        return Attestation(p['id'],'k',T,hmac.digest(self.key.secret,raw,'sha256').hex())

    def review(self, atts=(), *, policy=None, session=None, caps=None, at=T):
        s = session or CognitiveSession(self.j,'epoch',at)
        before = self.j.recover(as_of=at)
        r = json.loads(audit_quarantine(s,policy=policy or self.policy,
            attestations=atts,review_at=at,caps=caps or self.caps))
        for flag in ('truth_verified','action_authorized','journal_write_authorized',
                     'transitive_authentication_verified','retrieval_filtered'):
            self.assertIs(r[flag],False)
        self.assertEqual(self.j.recover(as_of=at),before)
        return {c['id']:c for c in r['claims']}

    def test_authenticated_match_only_candidate(self):
        p=evidence(); self.j.commit('a',[p,claim()])
        r=self.review((self.sign(p),))['f']
        self.assertEqual(r['disposition'],'direct_review_candidate'); self.assertEqual(r['reasons'],[])
        self.assertFalse(r['truth_verified'])

    def test_unsigned_or_revoked_quarantined(self):
        p=evidence(); self.j.commit('a',[p,claim()])
        self.assertEqual(self.review()['f']['untrusted_direct'],[dict(id='p',status='unsigned')])
        policy=replace(self.policy,keys=(replace(self.key,revoked=True),))
        r=self.review((self.sign(p),),policy=policy)['f']
        self.assertEqual(r['disposition'],'quarantined'); self.assertEqual(r['untrusted_direct'][0]['status'],'revoked_key')

    def test_authenticated_unrelated_and_contrary(self):
        p=evidence(subject='else'); q=evidence('q','red')
        self.j.commit('a',[p,q,claim(refs=('p',)),claim('g',refs=('q',))])
        r=self.review((self.sign(p),self.sign(q)))
        self.assertIn('support:no_exact_declaration',r['f']['reasons'])
        self.assertIn('support:contrary_declaration',r['g']['reasons'])

    def test_hypothesis_not_promoted_and_dispute(self):
        p=evidence(); q=evidence('q','red'); self.j.commit('a',[p,q,claim(kind='hypothesis'),claim('g','red',('q',))])
        r=self.review((self.sign(p),self.sign(q)))
        self.assertIn('not_fact',r['f']['reasons']); self.assertIn('support:disputed_claim',r['g']['reasons'])
        self.assertEqual({v['disposition'] for v in r.values()},{'quarantined'})

    def test_unsigned_extra_direct_reference(self):
        p=evidence(); q=evidence('q',subject='other'); self.j.commit('a',[p,q,claim(refs=('p','q'))])
        r=self.review((self.sign(p),))['f']
        self.assertEqual(r['disposition'],'quarantined'); self.assertEqual(r['untrusted_direct'],[dict(id='q',status='unsigned')])

    def test_transitive_authentication_explicitly_unverified(self):
        q=evidence('q'); p=evidence(evidence=['q']); self.j.commit('a',[q,p,claim()])
        self.assertEqual(self.review((self.sign(p),))['f']['disposition'],'direct_review_candidate')

    def test_expiry_stale_and_budget_refusal(self):
        p=evidence(expires=LATER); self.j.commit('a',[p,claim()]); s=CognitiveSession(self.j,'epoch',T)
        self.assertIn('support:unavailable',self.review((self.sign(p),),at=LATER)['f']['reasons'])
        for caps in (replace(self.caps,rows=1),replace(self.caps,visits=1),replace(self.caps,output_bytes=1)):
            with self.assertRaises(LimitExceeded): self.review(caps=caps)
            self.assertFalse(self.j._db.in_transaction)
        self.j.commit('b',[event('x','x')])
        with self.assertRaises(Conflict): self.review(session=s)

    def test_mixed_pin_refused(self):
        p=evidence(); self.j.commit('a',[p,claim()]); s=CognitiveSession(self.j,'epoch',T)
        r=json.loads(audit_claim_support(s,caps=self.caps)); r['resume_token']='foreign'
        with patch('aco.claim_quarantine.audit_claim_support',return_value=canonical(r).encode('ascii')):
            with self.assertRaises(Conflict): self.review((self.sign(p),),session=s)
        self.assertFalse(self.j._db.in_transaction)
