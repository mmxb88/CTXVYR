"""L14-B: diverse live keys, serial task switches and fail-closed load limits."""
import json
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

from aco.bounded import LimitExceeded
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.context import BudgetExceeded
from aco.disk_index import advance
from aco.journal import Conflict, Journal, canonical
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests.test_journal import T, event, proof
from tests.test_progress import task


class DiverseContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.u = ChunkedUnified(self.root/'cache', mode='single'); self.addCleanup(self.u.close)
        self.path = self.root/'index.sqlite'
        self.caps = SliceCaps(64, 10000, 1000000, 5000, 5000000)
        self.ic = IndexCaps(5000, 10000, 10000000, 100000)
        self.sc = SearchCaps(1000, 20, 10000, 5000, 1000000)
        self.rc = RetrievalCaps(100, 1000, 10000, 1000000, 1000000)

    def make(self, project, count):
        j = Journal(self.root, project); self.addCleanup(j.close)
        j.commit('base', [proof(), event('o1','goal','objective',value=project,evidence=['p1']),
            event('c1','rule','constraint',value='retain evidence',evidence=['p1']),
            task(critical=['o1','c1']), task('b1','task:b',deps=['task:a'],critical=['o1','c1']),
            event('fa','alpha','fact',value=project+' quartz',evidence=['p1']),
            event('fb','beta','fact',value=project+' cobalt',evidence=['p1'])])
        for start in range(0,count,64):
            j.commit('batch:'+str(start),[event('n'+str(i),'record:'+str(i),
                value=dict(topic='common',number=i,detail='unique-'+str(i)))
                for i in range(start,min(start+64,count))])
        return j

    def prepare(self,j,job='job'):
        for _ in range(100):
            if self.u.current.step(j,job=job,source_epoch='fixture',as_of=T,caps=self.caps)['complete']:
                break
        else: self.fail('staging did not complete')
        return advance(self.path,j,source_epoch='fixture',as_of=T,caps=self.ic,max_postings=100000)

    def read(self,s,job='job',**kw):
        opts=dict(job=job,task_key='task:b',query='quartz',limit=5,current_caps=self.caps,
            search_caps=self.sc,retrieval_caps=self.rc,budget_bytes=100000)
        return s.context(self.u,self.path,**(opts|kw))

    def test_distinct_live_keys_and_task_switches(self):
        for n in (128,1024):
            j=self.make('A'+str(n),n); self.prepare(j); s=CognitiveSession(j,'fixture',T)
            state=j.recover(as_of=T); self.assertEqual(len(state['current']),n+7)
            sizes=[]
            with patch.object(j,'recover',side_effect=AssertionError('full recovery during query')):
                for key,query,expected in [('task:b','quartz','fa'),('task:a','cobalt','fb')]*4:
                    raw=self.read(s,task_key=key,query=query); r=json.loads(raw)
                    self.assertEqual({e['id'] for e in r['immediate']},{'o1','c1','p1'})
                    self.assertEqual({e['id'] for e in r['working']},{'a1','b1'} if key=='task:b' else {'a1'})
                    self.assertEqual([e['id'] for e in r['retrieved']],[expected]); sizes.append(len(raw))
            print('L14-B',canonical(dict(live_keys=n+7,queries=len(sizes),history_bytes=len(canonical(state['history']).encode('ascii')),context_min=min(sizes),context_max=max(sizes))),flush=True)

    def test_interleaved_projects_shared_cache(self):
        a=self.make('A',128); b=self.make('B',128)
        self.prepare(a); self.prepare(b)
        sa,sb=CognitiveSession(a,'fixture',T),CognitiveSession(b,'fixture',T)
        for s,project in [(sa,'A'),(sb,'B')]*4:
            r=json.loads(self.read(s)); self.assertEqual(r['project'],project)
            self.assertEqual(r['retrieved'][0]['value'],project+' quartz')
            self.assertEqual(next(e['value'] for e in r['immediate'] if e['id']=='o1'),project)

    def test_load_caps_and_mandatory_budget(self):
        j=self.make('A',512); self.prepare(j); s=CognitiveSession(j,'fixture',T)
        before=j.recover(as_of=T)
        with self.assertRaises(LimitExceeded): self.read(s,query='common',search_caps=replace(self.sc,posting_visits=16))
        with self.assertRaises(BudgetExceeded) as err: self.read(s,budget_bytes=1)
        minimum=err.exception.required; raw=self.read(s,budget_bytes=minimum)
        r=json.loads(raw); self.assertEqual(len(raw),minimum)
        self.assertEqual({e['id'] for e in r['immediate']+r['working']},{'o1','c1','p1','a1','b1'})
        self.assertEqual(r['retrieved'],[]); self.assertEqual(r['omitted_matches'],1)
        with self.assertRaises(BudgetExceeded): self.read(s,budget_bytes=minimum-1)
        self.assertEqual(j.recover(as_of=T),before)
        print('L14-B',canonical(dict(common_keys=512,posting_cap=16,mandatory_bytes=minimum,mandatory_entries=5)),flush=True)

    def test_delta_and_stale_snapshots(self):
        j=self.make('A',512); self.prepare(j); old=CognitiveSession(j,'fixture',T)
        j.commit('revision',[event('fa2','alpha','fact',value='A sapphire',evidence=['p1'],version=2,supersedes='fa')])
        with self.assertRaises(Conflict): self.read(old)
        new=CognitiveSession(j,'fixture',T)
        with self.assertRaises(Conflict): self.read(new)
        delta=self.prepare(j,'next'); self.assertEqual(delta['decoded_rows'],1)
        self.assertEqual(json.loads(self.read(new,'next'))['retrieved'],[])
        self.assertEqual([e['id'] for e in json.loads(self.read(new,'next',query='sapphire'))['retrieved']],['fa2'])
        print('L14-B',canonical(dict(delta_decoded_rows=delta['decoded_rows'],live_keys=519)),flush=True)
