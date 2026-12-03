import io
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from aco.exchange_trust import ExchangeTrust
from aco.logic import LogicCaps
from aco.mcp_stdio import StdioServer, WireCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests import test_transitive_quarantine as fixtures
from tests.test_claim_support import claim
from tests.test_journal import T, LATER, event
from tests.test_mcp_stdio import INIT, READY, request


class MCPTrustTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.TransitiveQuarantineTests()
        f.setUp(); self.addCleanup(f.doCleanups)
        self.f = f
        self.q, self.p = f.proof('q',source='b'), f.proof('p',('q',))
        f.j.commit('base',[self.q,self.p,claim(),event('o','goal','objective'),event('h','guess','hypothesis')])
        self.session = CognitiveSession(f.j,'epoch',T)
        self.trust = ExchangeTrust(f.policy,tuple(map(f.sign,(self.q,self.p))),T,f.caps)
        self.retrieval = RetrievalCaps(10,100,10000,100000,100000)

    def server(self, provider=None, caps=None):
        return StdioServer(self.session,wire=WireCaps(4096,200000,100),
            retrieval=caps or self.retrieval,logic=LogicCaps(100,10000,100000,3000,50000),
            stability_options={},inspection_bytes=100000,trust_provider=provider)

    def call(self, server, name='lookup', keys=('claim:f',), **extra):
        args = dict(keys=list(keys),**extra) if name=='lookup' else extra
        return server.handle(request('tools/call',dict(name=name,arguments=args)))

    def ready(self, provider=None, caps=None):
        s=self.server(provider,caps); s.handle(INIT); s.handle(READY); return s

    def value(self, response, error=False):
        r=response['result']; self.assertIs(r['isError'],error)
        return json.loads(r['content'][0]['text'])

    def test_strict_lookup_parity_and_no_secret(self):
        before=self.f.j.recover(as_of=T)
        legacy=self.value(self.call(self.ready()))
        strict=self.value(self.call(self.ready(lambda:self.trust)))
        marker=strict.pop('trust_review'); self.assertIs(marker['truth_verified'],False)
        self.assertEqual(strict,legacy); self.assertEqual({e['id'] for e in strict['entries']},{'p','q','f'})
        self.assertNotIn(self.f.keys[0].secret.hex(),json.dumps(strict))
        self.assertEqual(before,self.f.j.recover(as_of=T))

    def test_strict_discovery_and_no_raw_diagnostic_bypass(self):
        s=self.ready(lambda:self.trust)
        self.assertEqual([t['name'] for t in s.handle(request('tools/list'))['result']['tools']],['describe','lookup'])
        for name in ('audit','inspect'):
            self.assertEqual(self.call(s,name)['error']['code'],-32602)
        self.assertEqual(self.call(s,trust=False)['error']['code'],-32602)
        self.assertEqual(self.call(s,policy={})['error']['code'],-32602)
        self.assertEqual(len(self.ready().handle(request('tools/list'))['result']['tools']),4)

    def test_transitive_refusal_and_no_partial_entries(self):
        s=self.ready(lambda:replace(self.trust,attestations=(self.trust.attestations[1],)))
        self.assertEqual(self.value(self.call(s,keys=('goal','claim:f')),True),{'error':'cognitive_read_refused'})

    def test_fresh_policy_on_each_lookup(self):
        s=self.ready(lambda:self.trust); self.value(self.call(s))
        self.trust=replace(self.trust,policy=replace(self.trust.policy,keys=(self.f.keys[0],replace(self.f.keys[1],revoked=True))))
        self.assertEqual(self.value(self.call(s),True),{'error':'cognitive_read_refused'})

    def test_provider_failure_or_none_never_falls_back(self):
        def fail(): raise RuntimeError('secret should not escape')
        for provider in (fail,lambda:None):
            self.assertEqual(self.value(self.call(self.ready(provider)),True),{'error':'cognitive_read_refused'})

    def test_missing_and_hypothesis_refuse_whole_lookup(self):
        s=self.ready(lambda:self.trust)
        for key in ('missing','guess'):
            self.assertEqual(self.value(self.call(s,keys=('goal',key)),True),{'error':'cognitive_read_refused'})
        self.value(self.call(s,keys=('goal',)))

    def test_exact_output_budget_and_time_regression(self):
        from aco.journal import canonical
        value=self.value(self.call(self.ready(lambda:self.trust)))
        size=len(canonical(value).encode('ascii'))
        self.value(self.call(self.ready(lambda:self.trust,replace(self.retrieval,output_bytes=size))))
        self.assertEqual(self.value(self.call(self.ready(lambda:self.trust,replace(self.retrieval,output_bytes=size-1))),True),{'error':'budget_exceeded'})
        self.trust=replace(self.trust,review_at=LATER); s=self.ready(lambda:self.trust); self.value(self.call(s))
        self.trust=replace(self.trust,review_at=T)
        self.assertEqual(self.value(self.call(s),True),{'error':'cognitive_read_refused'})

    def test_stale_and_interrupt_no_wire_leak(self):
        s=self.server(lambda:self.trust); out=io.BytesIO()
        with patch('aco.mcp_stdio.admit',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                s.serve(io.BytesIO(INIT+READY+request('tools/call',dict(name='lookup',arguments=dict(keys=['claim:f'])))),out)
        self.assertEqual(len(out.getvalue().splitlines()),1); self.assertEqual(s.phase,'closed')
        self.f.j.commit('next',[])
        self.assertEqual(self.value(self.call(self.ready(lambda:self.trust)),True),{'error':'cognitive_read_refused'})
