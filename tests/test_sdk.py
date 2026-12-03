import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.journal import Conflict, Journal, canonical
from aco.logic import LogicCaps
from aco.logic_reviews import ReviewPolicy
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests.test_journal import T, LATER, event, proof
from tests.test_logic import lit, fact, rule, derive
from tests.test_progress import task


class SDKTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.j = Journal(self.root,'A'); self.addCleanup(lambda: self.j.close())
        self.j.commit('base',[proof(), event('o1','goal','objective'), task(),
            fact('a','ready'), rule('r',lit('ready'),lit('go','task')),
            derive('d','r',['a'],lit('go','task')),fact('b','stop','task')])
        self.s = CognitiveSession(self.j,'fixture',T)
        self.retrieval = RetrievalCaps(20,100,10000,100000,100000)
        self.logic = LogicCaps(100,10000,100000,3000,50000)
        self.opts = dict(context_bytes=100000,report_bytes=100000,
            loop_limits=dict(page_size=2,max_rows=100,max_row_bytes=10000,max_total_bytes=100000,
                max_replay_visits=10000,max_projection_entries=10000,max_attempts=10,
                max_stagnant=3,max_cycle_period=3,max_receipts=20),
            max_attempts_per_issue=3,max_proposals=2)

    def inspect(self, **kw):
        return self.s.inspect(**(dict(stability_options=self.opts,logic_caps=self.logic,
            review_policy=ReviewPolicy(2,1),output_bytes=200000)|kw))

    def test_combined_diagnostics_read_only(self):
        before=self.j.recover(as_of=T); raw=self.inspect(); r=json.loads(raw)
        self.assertEqual(r['logic']['quarantined'],['d'])
        self.assertEqual(r['logic']['review_items'][0]['status'],'review_proposed')
        self.assertEqual(r['status'],'review_required')
        self.assertFalse(r['action_authorized']); self.assertFalse(r['truth_verified'])
        self.assertEqual(raw,self.inspect()); self.assertEqual(before,self.j.recover(as_of=T))

    def test_lookup_and_resume(self):
        raw=self.s.lookup(keys=['goal'],caps=self.retrieval); token=self.s.describe()['resume_token']
        self.j.close(); self.j=Journal(self.root,'A')
        resumed=CognitiveSession(self.j,'fixture',T,expected_token=token)
        self.assertEqual(raw,resumed.lookup(keys=['goal'],caps=self.retrieval))
        with self.assertRaises(Conflict): CognitiveSession(self.j,'fixture',LATER,expected_token=token)
        with self.assertRaises(Conflict): CognitiveSession(self.j,'other',T,expected_token=token)
        with Journal(self.root,'B') as other:
            with self.assertRaises(Conflict): CognitiveSession(other,'fixture',T,expected_token=token)

    def test_empty_checkpoint_invalidates(self):
        self.j.commit('empty',[])
        with self.assertRaises(Conflict): self.s.describe()
        with self.assertRaises(Conflict): self.s.lookup(keys=['goal'],caps=self.retrieval)
        with self.assertRaises(Conflict): CognitiveSession(self.j,'fixture',T,expected_token=self.s.token)
        self.assertEqual(CognitiveSession(self.j,'fixture',T).describe()['checkpoint'],'empty')

    def test_change_between_children(self):
        original=CognitiveSession.assess
        def changed(session,**kw):
            raw=original(session,**kw); self.j.commit('late',[]); return raw
        with patch.object(CognitiveSession,'assess',changed),self.assertRaises(Conflict): self.inspect()
        self.assertFalse(self.j._db.in_transaction)

    def test_child_flags_and_identity(self):
        good=json.loads(self.s.lookup(keys=['goal'],caps=self.retrieval))
        for change in ({'project':'B'},{'action_authorized':True},{'truth_verified':True},
                       {'schema':'other'},{'cursor':999}):
            with patch('aco.sdk.retrieve',return_value=canonical(good|change).encode('ascii')):
                with self.assertRaises(Conflict): self.s.lookup(keys=['goal'],caps=self.retrieval)

    def test_output_limits(self):
        raw=self.inspect(); self.assertEqual(raw,self.inspect(output_bytes=len(raw)))
        with self.assertRaises(LimitExceeded): self.inspect(output_bytes=len(raw)-1)
        with self.assertRaises(ValueError): self.inspect(output_bytes=True)

    def test_context_uses_matching_staging(self):
        u=ChunkedUnified(self.root/'cache',mode='single'); self.addCleanup(u.close)
        path=self.root/'index.sqlite'; caps=SliceCaps(10,10000,100000,1000,1000000)
        while not u.current.step(self.j,job='j',source_epoch='fixture',as_of=T,caps=caps)['complete']: pass
        advance(path,self.j,source_epoch='fixture',as_of=T,caps=IndexCaps(1000,10000,1000000,10000),max_postings=10000)
        opts=dict(job='j',task_key='task:a',query='ready',limit=10,current_caps=caps,
            search_caps=SearchCaps(1000,20,1000,100,100000),retrieval_caps=self.retrieval,budget_bytes=100000)
        r=json.loads(self.s.context(u,path,**opts))
        self.assertIn('o1',[e['id'] for e in r['immediate']]); self.assertFalse(r['action_authorized'])
        with self.assertRaises(Conflict): self.s.context(u,path,**(opts|dict(job='missing')))

    def test_interrupt_and_active_transaction(self):
        with patch('aco.sdk.audit_logic',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.inspect()
        self.assertFalse(self.j._db.in_transaction)
        self.j._db.execute('BEGIN')
        try:
            with self.assertRaises(Conflict): self.s.describe()
        finally: self.j._db.execute('ROLLBACK')
        self.assertEqual(json.loads(self.inspect())['checkpoint'],'base')
