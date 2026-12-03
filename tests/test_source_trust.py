import hmac
import json
import tempfile
import unittest
from dataclasses import replace

from aco.claim_support import SupportCaps
from aco.journal import Journal, Conflict, canonical
from aco.bounded import LimitExceeded
from aco.sdk import CognitiveSession
from aco.source_trust import Attestation, SourceKey, TrustPolicy, audit_source_trust
from tests.test_journal import T, LATER, event
from tests.test_claim_support import evidence

START = '2025-12-31T00:00:00.000000Z'
END = '2026-01-03T00:00:00.000000Z'
SECRET = b'\x42' * 32  # synthetic only


class SourceTrustTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j = Journal(tmp.name, 'A'); self.addCleanup(self.j.close)
        self.proof = evidence(); self.j.commit('base', [self.proof])
        self.s = CognitiveSession(self.j, 'epoch', T)
        self.key = SourceKey('k1', 'fixture', SECRET, START, END)
        self.policy = TrustPolicy('A', 'epoch', 'policy-1', (self.key,))
        self.caps = SupportCaps(100,10000,100000,1000,100000)

    def signed(self, proof=None, *, project='A', epoch='epoch', issued=T, key_id='k1'):
        proof = self.proof if proof is None else proof
        raw = canonical(['aco-source-attestation-v1',project,epoch,key_id,issued,proof]).encode('ascii')
        return Attestation(proof['id'],key_id,issued,hmac.digest(SECRET,raw,'sha256').hex())

    def review(self, atts=(), *, policy=None, session=None, review_at=T, caps=None):
        r = json.loads(audit_source_trust(session or self.s, policy=policy or self.policy,
            attestations=atts, review_at=review_at, caps=caps or self.caps))
        for k in ('truth_verified','action_authorized','journal_write_authorized'):
            self.assertIs(r[k],False)
        return r

    def status(self, atts=(), **kw):
        return self.review(atts,**kw)['evidence'][0]['status']

    def test_authenticated_not_truth_or_write(self):
        before = self.j.recover(as_of=T)
        r = self.review((self.signed(),)); self.assertEqual(r['evidence'][0]['status'],'authenticated')
        self.assertIs(r['evidence'][0]['truth_verified'],False)
        self.assertNotIn(SECRET.hex(),canonical(r)); self.assertNotIn(self.signed().mac,canonical(r))
        self.assertEqual(self.j.recover(as_of=T),before)

    def test_unsigned_unknown_and_source_mismatch(self):
        self.assertEqual(self.status(),'unsigned')
        self.assertEqual(self.status((self.signed(key_id='unknown'),)),'unknown_key')
        p = replace(self.policy,keys=(replace(self.key,source='foreign'),))
        self.assertEqual(self.status((self.signed(),),policy=p),'source_mismatch')

    def test_tamper_content_and_epoch_project_replay(self):
        for att in (self.signed(evidence(value='red')),self.signed(project='B'),self.signed(epoch='old')):
            self.assertEqual(self.status((att,)),'invalid_mac')
        for p in (replace(self.policy,project='B'),replace(self.policy,source_epoch='old')):
            with self.assertRaises(Conflict): self.status((self.signed(),),policy=p)

    def test_revocation_and_key_expiry_apply_at_review(self):
        p = replace(self.policy,keys=(replace(self.key,revoked=True),))
        self.assertEqual(self.status((self.signed(),),policy=p),'revoked_key')
        self.assertEqual(self.status((self.signed(),),review_at=END),'outside_validity')
        self.assertEqual(self.status((self.signed(issued=LATER),),review_at=LATER),'outside_validity')
        with self.assertRaises(ValueError): self.status((self.signed(),),review_at=START)

    def test_time_and_exact_revision_binding(self):
        new = evidence('p2',value='red',at=LATER,version=2,supersedes='p')
        new['key'] = self.proof['key']; self.j.commit('next',[new])
        s = CognitiveSession(self.j,'epoch',LATER)
        with self.assertRaises(Conflict): self.status((self.signed(),),session=s,review_at=LATER)
        self.assertEqual(self.status((self.signed(new,issued=LATER),),session=s,review_at=LATER),'authenticated')
        with self.assertRaises(Conflict): self.status((self.signed(),))

    def test_expired_evidence_not_authenticated(self):
        q = evidence('q',expires=LATER); self.j.commit('next',[q])
        s = CognitiveSession(self.j,'epoch',LATER)
        r = self.review((self.signed(),self.signed(q)),session=s,review_at=LATER)
        self.assertEqual({e['id']:e['status'] for e in r['evidence']},{'p':'authenticated','q':'unavailable'})

    def test_duplicate_records_and_limits(self):
        with self.assertRaises(ValueError): replace(self.policy,keys=(self.key,self.key))
        with self.assertRaises(Conflict): self.status((self.signed(),self.signed()))
        for caps in (replace(self.caps,visits=1),replace(self.caps,output_bytes=1),replace(self.caps,rows=1)):
            p=replace(self.policy,keys=(self.key,replace(self.key,key_id='k2')))
            with self.assertRaises(LimitExceeded): self.status((self.signed(),),policy=p,caps=caps)
            self.assertFalse(self.j._db.in_transaction)

    def test_malformed_records_and_key_redaction(self):
        with self.assertRaises(ValueError): replace(self.key,secret=b'short')
        with self.assertRaises(ValueError): replace(self.signed(),mac='X'*64)
        self.assertNotIn(repr(SECRET),repr(self.key)); self.assertNotIn(self.signed().mac,repr(self.signed()))
