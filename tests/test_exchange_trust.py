import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.exchange_trust import ExchangeTrust
from aco.journal import Journal, Conflict, canonical
from aco.model_adapter import ExchangeCaps, prepare, validate
from aco.provider_formats import encode_request, decode_response
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests import test_transitive_quarantine as fixtures
from tests.test_claim_support import claim
from tests.test_journal import T, LATER, event
from tests.test_progress import task


class ExchangeTrustTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name); self.j=Journal(self.root,'A'); self.addCleanup(self.j.close)
        self.keys=tuple(fixtures.SourceKey(k,k,k.encode()*32,T,'2026-01-03T00:00:00.000000Z') for k in ('a','b'))
        self.policy=fixtures.TrustPolicy('A','epoch','r1',self.keys)
        self.audit_caps=fixtures.SupportCaps(100,10000,100000,1000,100000)
        self.u=ChunkedUnified(self.root/'cache',mode='single'); self.addCleanup(self.u.close)
        self.index=self.root/'index.sqlite'
        self.sc=SliceCaps(10,10000,100000,1000,1000000)
        self.opts=dict(job='j',task_key='task:a',query='claim',limit=10,current_caps=self.sc,
            search_caps=SearchCaps(1000,20,1000,100,100000),retrieval_caps=RetrievalCaps(20,100,10000,100000,100000),budget_bytes=100000)
        self.caps=ExchangeCaps(100000,10000,5,1000,5)

    proof=fixtures.TransitiveQuarantineTests.proof
    sign=fixtures.TransitiveQuarantineTests.sign

    def stage(self, entries=(), mandatory=()):
        self.j.commit('base',[*entries,event('o1','goal','objective',evidence=list(mandatory)),task()])
        self.s=CognitiveSession(self.j,'epoch',T)
        while not self.u.current.step(self.j,job='j',source_epoch='epoch',as_of=T,caps=self.sc)['complete']: pass
        advance(self.index,self.j,source_epoch='epoch',as_of=T,caps=IndexCaps(1000,10000,1000000,10000),max_postings=10000)

    def trust(self,*proofs):
        return ExchangeTrust(self.policy,tuple(map(self.sign,proofs)),T,self.audit_caps)

    def request(self, trust=None, **kw):
        return prepare(self.s,self.u,self.index,question='next?',context_options=self.opts,caps=self.caps,trust=trust,**kw)

    def context(self,r):
        return json.loads(json.loads(r.body)['messages'][1]['content'])['context']

    def response(self,r):
        return canonical(dict(request_id=r.request_id,observations=[dict(text='proposal',references=['o1'])])).encode()

    def test_clean_context_preserves_all_entries_and_flags(self):
        p=self.proof('p'); self.stage([p,claim()],mandatory=('p',)); t=self.trust(p)
        before=self.j.recover(as_of=T); legacy=self.request(); r=self.request(t); c=self.context(r)
        self.assertFalse(c.pop('trust_review')['truth_verified']); self.assertEqual(c,self.context(legacy))
        self.assertIn('f',{e['id'] for e in c['retrieved']}); self.assertNotIn(self.keys[0].secret.hex().encode(),r.body)
        out=json.loads(validate(self.s,r,self.response(r),caps=self.caps,trust=t)); self.assertFalse(out['truth_verified'])
        self.assertEqual(before,self.j.recover(as_of=T))

    def test_required_unsigned_evidence_refuses_whole_context(self):
        p=self.proof('p'); self.stage([p],mandatory=('p',)); self.request()
        with self.assertRaisesRegex(Conflict,'immediate'): self.request(self.trust())

    def test_optional_transitive_failure_refuses_whole_context(self):
        q=self.proof('q',source='b'); p=self.proof('p',('q',)); self.stage([q,p,claim()]); self.request()
        with self.assertRaisesRegex(Conflict,'retrieved'): self.request(self.trust(p))
        self.request(self.trust(p,q))

    def test_unstructured_fact_and_hypothesis_refused(self):
        p=self.proof('p'); self.stage([p,event('f','unstructured','fact','claim',evidence=['p']),event('h','guess','hypothesis','claim')]); self.request()
        with self.assertRaisesRegex(Conflict,'retrieved'): self.request(self.trust(p))

    def test_response_requires_strict_mode_and_current_policy(self):
        p=self.proof('p'); self.stage([p,claim()]); t=self.trust(p); r=self.request(t)
        for options in ({}, {'trust':replace(t,policy=replace(self.policy,revision='r2'))},
            {'trust':replace(t,policy=replace(self.policy,keys=(replace(self.keys[0],revoked=True),self.keys[1]))) }):
            with self.assertRaises(Conflict): validate(self.s,r,self.response(r),caps=self.caps,**options)
        with self.assertRaises(Conflict): validate(self.s,self.request(),self.response(self.request()),caps=self.caps,trust=t)
        validate(self.s,r,self.response(r),caps=self.caps,trust=replace(t,review_at=LATER))

    def test_provider_decode_keeps_strict_check(self):
        p=self.proof('p'); self.stage([p,claim()]); t=self.trust(p); r=self.request(t)
        encode_request('chat_completions',r,model='fixture',max_output_tokens=20,caps=self.caps)
        raw=canonical(dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=self.response(r).decode()))])).encode()
        with self.assertRaises(Conflict): decode_response('chat_completions',self.s,r,raw,caps=self.caps)
        self.assertFalse(json.loads(decode_response('chat_completions',self.s,r,raw,caps=self.caps,trust=t))['truth_verified'])

    def test_budgets_and_stale_session(self):
        p=self.proof('p'); self.stage([p,claim()]); t=self.trust(p)
        with self.assertRaises(LimitExceeded): self.request(replace(t,caps=replace(t.caps,rows=1)))
        r=self.request(t); self.opts['budget_bytes']=len(canonical(self.context(r)))-1
        with self.assertRaises(LimitExceeded): self.request(t)
        self.j.commit('advance',[])
        with self.assertRaises(Conflict): validate(self.s,r,self.response(r),caps=self.caps,trust=t)
