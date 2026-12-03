import json
import unittest
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

from aco import claim_quarantine as q, claim_support as s, source_trust as t
from aco.bounded import LimitExceeded
from aco.journal import canonical, Conflict
from aco.model_adapter import validate
from tests import test_exchange_trust as fixtures
from tests.test_claim_support import claim


class TrustReportPipelineTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.ExchangeTrustTests()
        f.setUp(); self.addCleanup(f.doCleanups)
        a = f.proof('a', source='b'); p = f.proof('p', ('a',))
        f.stage([a, p, claim()], mandatory=('p',))
        self.trust = f.trust(a, p)

    def audit(self, trust=None, *, structured=False):
        trust = trust or self.trust
        return q._audit_transitive_quarantine(self.f.s, policy=trust.policy,
            attestations=trust.attestations, review_at=trust.review_at,
            caps=trust.caps, structured=structured)

    def test_no_internal_report_decoding_in_exchange(self):
        original = json.loads
        reports = []
        def observe(raw, *args, **kwargs):
            result = original(raw, *args, **kwargs)
            if type(result) is dict and result.get('schema') in (
                'aco-claim-support-v1', 'aco-source-trust-v1',
                'aco-claim-quarantine-v1', 'aco-transitive-quarantine-v1'):
                reports.append(result['schema'])
            return result
        with patch.object(json, 'loads', side_effect=observe):
            r = self.f.request(self.trust)
            validate(self.f.s, r, self.f.response(r), caps=self.f.caps, trust=self.trust)
        self.assertEqual(reports, [])

    def test_report_bytes_match_round_trip_reference(self):
        def roundtrip(fn, pair=False):
            def call(*args, **kwargs):
                requested = kwargs.get('structured', False)
                kwargs['structured'] = False
                raw = fn(*args, **kwargs)
                if pair:
                    report, trust = raw
                    return (json.loads(report) if requested else report), trust
                return json.loads(raw) if requested else raw
            return call
        for trust in (self.trust, replace(self.trust, attestations=self.trust.attestations[1:]),
                      replace(self.trust, policy=replace(self.trust.policy, keys=(self.f.keys[0], replace(self.f.keys[1], revoked=True))))):
            expected = self.audit(trust)
            with ExitStack() as stack:
                for name in ('_audit_claim_support', '_audit_source_trust', '_audit_quarantine'):
                    stack.enter_context(patch.object(q, name, side_effect=roundtrip(getattr(q, name), name == '_audit_quarantine')))
                self.assertEqual(expected, self.audit(trust))
                self.assertEqual(expected, canonical(self.audit(trust, structured=True)).encode('ascii'))

    def test_exact_output_cap_all_four_stages(self):
        sizes = {}
        def measure(report):
            raw = canonical(report)
            if type(report) is dict and report.get('schema') in (
                'aco-claim-support-v1', 'aco-source-trust-v1',
                'aco-claim-quarantine-v1', 'aco-transitive-quarantine-v1'):
                sizes[report['schema']] = len(raw)
            return raw
        with ExitStack() as stack:
            for module in (q, s, t):
                stack.enter_context(patch.object(module, 'canonical', side_effect=measure))
            raw = self.audit()
        self.assertEqual(len(sizes), 4)
        limit = max(sizes.values())
        self.assertEqual(raw, self.audit(replace(self.trust, caps=replace(self.trust.caps, output_bytes=limit))))
        for structured in (False, True):
            with self.assertRaises(LimitExceeded):
                self.audit(replace(self.trust, caps=replace(self.trust.caps, output_bytes=limit-1)), structured=structured)
        self.assertFalse(self.f.j._db.in_transaction)

    def test_public_reports_remain_canonical_bytes(self):
        f, trust = self.f, self.trust
        kw = dict(policy=trust.policy, attestations=trust.attestations, review_at=trust.review_at, caps=trust.caps)
        for raw in (s.audit_claim_support(f.s, caps=trust.caps), t.audit_source_trust(f.s, **kw),
                    q.audit_quarantine(f.s, **kw), q.audit_transitive_quarantine(f.s, **kw)):
            self.assertIs(type(raw), bytes)
            self.assertEqual(raw, canonical(json.loads(raw)).encode('ascii'))

    def test_no_report_reuse_and_current_revocation(self):
        first = self.audit(structured=True)
        first['claims'].clear(); first['evidence'].clear()
        self.assertTrue(self.audit(structured=True)['claims'])
        r = self.f.request(self.trust)
        revoked = replace(self.trust, policy=replace(self.trust.policy, keys=(self.f.keys[0], replace(self.f.keys[1], revoked=True))))
        with self.assertRaises(Conflict):
            validate(self.f.s, r, self.f.response(r), caps=self.f.caps, trust=revoked)
        validate(self.f.s, r, self.f.response(r), caps=self.f.caps, trust=self.trust)
