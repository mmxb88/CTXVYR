import hmac
import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.claim_quarantine import audit_quarantine, audit_transitive_quarantine
from aco.claim_support import SupportCaps
from aco.journal import Conflict, Journal, canonical
from aco.sdk import CognitiveSession
from aco.source_trust import Attestation, SourceKey, TrustPolicy
from tests.test_claim_support import evidence, claim
from tests.test_journal import T, LATER, event


class TransitiveQuarantineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.keys = tuple(SourceKey(k, k, k.encode()*32, T, '2026-01-03T00:00:00.000000Z') for k in ('a','b'))
        self.policy = TrustPolicy('A','epoch','r1',self.keys)
        self.caps = SupportCaps(100,10000,100000,1000,100000)

    def proof(self, ident, refs=(), source='a', **kw):
        return evidence(ident, evidence=list(refs), source=source, **kw)

    def sign(self, p, issued=T):
        key = next(k for k in self.keys if k.source == p['source'])
        raw = canonical(['aco-source-attestation-v1','A','epoch',key.key_id,issued,p]).encode('ascii')
        return Attestation(p['id'],key.key_id,issued,hmac.digest(key.secret,raw,'sha256').hex())

    def review(self, atts, *, policy=None, at=T, session=None, caps=None, review_at=None):
        before = self.j.recover(as_of=at)
        r = json.loads(audit_transitive_quarantine(session or CognitiveSession(self.j,'epoch',at),
            policy=policy or self.policy, attestations=tuple(atts), review_at=review_at or at, caps=caps or self.caps))
        for k in ('truth_verified','action_authorized','journal_write_authorized','retrieval_filtered','transitive_authentication_verified'):
            self.assertIs(r[k],False)
        self.assertIs(r['closure_authentication_evaluated'],True)
        self.assertEqual(before,self.j.recover(as_of=at))
        return {c['id']:c for c in r['claims']}, {e['id']:e for e in r['evidence']}

    def chain(self):
        q=self.proof('q',source='b'); p=self.proof('p',('q',)); z=self.proof('z',('p',)); u=self.proof('u')
        self.j.commit('base',[q,p,z,u,claim(refs=('z',)),claim('g',refs=('u',))])
        return q,p,z,u

    def test_unsigned_ancestor_and_unaffected_branch(self):
        q,p,z,u=self.chain(); c,e=self.review(map(self.sign,(p,z,u)))
        self.assertEqual(c['f']['disposition'],'quarantined'); self.assertEqual(c['f']['blocked_dependencies'],['z'])
        self.assertEqual(e['p']['blocked_dependencies'],['q']); self.assertEqual(e['z']['blocked_dependencies'],['p'])
        self.assertEqual(c['g']['disposition'],'closure_review_candidate')

    def test_complete_chain_and_direct_api_unchanged(self):
        proofs=self.chain(); atts=tuple(map(self.sign,proofs)); c,e=self.review(atts)
        self.assertTrue(all(v['closure_authenticated'] for v in e.values()))
        self.assertEqual({v['disposition'] for v in c.values()},{'closure_review_candidate'})
        r=json.loads(audit_quarantine(CognitiveSession(self.j,'epoch',T),policy=self.policy,attestations=atts[1:],review_at=T,caps=self.caps))
        self.assertEqual(r['claims'][0]['disposition'],'direct_review_candidate')

    def test_revocation_current_policy_on_historical_snapshot(self):
        proofs=self.chain(); atts=tuple(map(self.sign,proofs))
        policy=replace(self.policy,revision='r2',keys=(self.keys[0],replace(self.keys[1],revoked=True)))
        c,e=self.review(atts,policy=policy,review_at=LATER)
        self.assertEqual(e['q']['source_status'],'revoked_key'); self.assertFalse(e['z']['closure_authenticated'])
        self.assertEqual(c['f']['disposition'],'quarantined'); self.assertEqual(c['g']['disposition'],'closure_review_candidate')
        self.assertEqual(self.review(atts)[0]['f']['disposition'],'closure_review_candidate')

    def test_expired_ancestor(self):
        q=self.proof('q',expires=LATER); p=self.proof('p',('q',)); self.j.commit('base',[q,p,claim()])
        c,e=self.review(map(self.sign,(q,p)),at=LATER)
        self.assertEqual(e['q']['source_status'],'unavailable'); self.assertFalse(e['p']['closure_authenticated']); self.assertEqual(c['f']['disposition'],'quarantined')

    def test_revision_does_not_rebind_old_reference(self):
        q=self.proof('q'); p=self.proof('p',('q',)); self.j.commit('base',[q,p,claim()])
        q2=self.proof('q2',at=LATER,version=2,supersedes='q'); q2['key']=q['key']; self.j.commit('revision',[q2])
        c,e=self.review((self.sign(p),self.sign(q2,LATER)),at=LATER)
        self.assertNotIn('q',e); self.assertTrue(e['q2']['closure_authenticated']); self.assertEqual(e['p']['blocked_dependencies'],['q']); self.assertEqual(c['f']['disposition'],'quarantined')

    def test_shared_ancestor_multiple_branches(self):
        q=self.proof('q'); p=self.proof('p',('q',)); z=self.proof('z',('q',)); u=self.proof('u',('p','z'))
        self.j.commit('base',[q,p,z,u,claim(refs=('u',))]); c,e=self.review(map(self.sign,(p,z,u)))
        self.assertEqual(e['u']['blocked_dependencies'],['p','z']); self.assertEqual(c['f']['disposition'],'quarantined')

    def test_budget_and_stale_fail_closed(self):
        proofs=self.chain(); atts=tuple(map(self.sign,proofs)); s=CognitiveSession(self.j,'epoch',T)
        for caps in (replace(self.caps,rows=1),replace(self.caps,visits=1),replace(self.caps,output_bytes=1)):
            with self.assertRaises(LimitExceeded): self.review(atts,caps=caps)
            self.assertFalse(self.j._db.in_transaction)
        self.j.commit('next',[event('h','h')]);
        with self.assertRaises(Conflict): self.review(atts,session=s)

    def test_propagation_checkpoint_interruption(self):
        proofs=self.chain(); atts=tuple(map(self.sign,proofs))
        # Patch only the new phase by completing the original audit first.
        from aco import claim_quarantine as mod
        original=mod._audit_quarantine
        def admitted(*a,**kw):
            result=original(*a,**kw)
            stop.side_effect=RuntimeError('interrupted')
            return result
        with patch.object(mod,'checkpoint') as stop, patch.object(mod,'_audit_quarantine',side_effect=admitted):
            with self.assertRaisesRegex(RuntimeError,'interrupted'): self.review(atts)
        self.assertFalse(self.j._db.in_transaction)
        self.assertEqual(self.review(atts)[0]['f']['disposition'],'closure_review_candidate')
