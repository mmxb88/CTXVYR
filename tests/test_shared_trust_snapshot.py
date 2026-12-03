import unittest
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

from aco import claim_quarantine as q, claim_support as s, source_trust as t
from aco.bounded import LimitExceeded
from aco.journal import Conflict
from aco.model_adapter import validate
from tests import test_exchange_trust as fixtures
from tests.test_claim_support import claim


class SharedSnapshotTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.ExchangeTrustTests()
        f.setUp(); self.addCleanup(f.doCleanups)
        a = f.proof('a', source='b'); p = f.proof('p', ('a',))
        f.stage([a, p, claim()], mandatory=('p',))
        self.trust = f.trust(a, p)

    def audit(self, trust=None):
        trust = trust or self.trust
        return q.audit_transitive_quarantine(self.f.s, policy=trust.policy,
            attestations=trust.attestations, review_at=trust.review_at, caps=trust.caps)

    def test_one_read_and_projection_per_phase(self):
        f = self.f
        with ExitStack() as stack:
            reads = [stack.enter_context(patch.object(m, '_read', wraps=m._read)) for m in (q,s,t)]
            prefixes = [stack.enter_context(patch.object(m, '_prefix', wraps=m._prefix)) for m in (q,s,t)]
            r = f.request(self.trust)
            self.assertEqual([x.call_count for x in reads], [1,0,0])
            validate(f.s,r,f.response(r),caps=f.caps,trust=self.trust)
            self.assertEqual([x.call_count for x in reads], [2,0,0])
            self.assertEqual([x.call_count for x in prefixes], [2,0,0])

    def test_report_parity_with_separate_child_reads(self):
        old = q._audit_quarantine
        def separate(*args, **kwargs):
            kwargs.pop('snapshot'); return old(*args, **kwargs)
        for trust in (self.trust, replace(self.trust, attestations=self.trust.attestations[1:]),
                      replace(self.trust, policy=replace(self.trust.policy, keys=(self.f.keys[0],replace(self.f.keys[1],revoked=True))))):
            shared = self.audit(trust)
            with patch.object(q,'_audit_quarantine',side_effect=separate):
                self.assertEqual(shared, self.audit(trust))

    def test_fresh_policy_at_response(self):
        f = self.f; r = f.request(self.trust)
        revoked = replace(self.trust,policy=replace(self.trust.policy,keys=(f.keys[0],replace(f.keys[1],revoked=True))))
        with self.assertRaises(Conflict): validate(f.s,r,f.response(r),caps=f.caps,trust=revoked)
        validate(f.s,r,f.response(r),caps=f.caps,trust=self.trust)

    def test_stale_after_snapshot_refuses(self):
        original = q._prefix
        def advance(*args):
            state = original(*args); self.f.j.commit('advance',[]); return state
        with patch.object(q,'_prefix',side_effect=advance):
            with self.assertRaises(Conflict): self.audit()
        self.assertFalse(self.f.j._db.in_transaction)

    def test_limits_and_no_partial_report(self):
        for field in ('rows','row_bytes','input_bytes','visits','output_bytes'):
            with self.subTest(field=field):
                with self.assertRaises(LimitExceeded): self.audit(replace(self.trust,caps=replace(self.trust.caps,**{field:1})))
                self.assertFalse(self.f.j._db.in_transaction)
        self.audit()
