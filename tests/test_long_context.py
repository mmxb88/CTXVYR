"""L14-A synthetic integrated qualification; no model calls or token estimates."""
import json
import tempfile
import unittest
from pathlib import Path

from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.journal import Conflict, Journal, canonical
from aco.model_adapter import ExchangeCaps, prepare
from aco.provider_formats import FORMATS, encode_request, decode_response
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


class LongContextTests(unittest.TestCase):
    def scenario(self, count, restart=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            j = Journal(root, 'A'); self.addCleanup(j.close)
            j.commit('base', [proof(), event('o1','goal','objective',evidence=['p1']),
                event('c1','rule','constraint',value='retain evidence',evidence=['p1']),
                task(critical=['o1','c1']),
                event('f1','target','fact',value='needle old',evidence=['p1']),
                event('x1','expired','hypothesis',value='needle expired',expires=LATER)])
            for offset in range(0,count,64):
                batch = []
                for i in range(offset,min(count,offset+64)):
                    v = i//32+1
                    batch.append(event('n'+str(i),'noise:'+str(i%32),value='irrelevant '+str(i)+' '+('z'*128),
                        version=v,supersedes='n'+str(i-32) if v>1 else None))
                j.commit('batch:'+str(offset),batch)
            j.commit('latest',[event('f2','target','fact',value='needle current',version=2,
                supersedes='f1',evidence=['p1'],at=LATER)])
            with Journal(root,'B') as other:
                other.commit('foreign',[event('foreign','target',value='needle foreign')])
            caps = SliceCaps(64,10000,1000000,1000,2000000)
            path = root/'index.sqlite'
            opts = dict(job='bench',task_key='task:a',query='needle',limit=10,current_caps=caps,
                search_caps=SearchCaps(1000,20,1000,100,100000),
                retrieval_caps=RetrievalCaps(100,1000,10000,1000000,1000000),budget_bytes=100000)
            exchange = ExchangeCaps(100000,10000,5,1000,5)
            common = dict(job='bench',source_epoch='fixture',as_of=LATER,caps=caps)
            u = ChunkedUnified(root/'cache',mode='single')
            try:
                first = u.current.step(j,**common)
                self.assertFalse(first['complete'])
                if restart:
                    u.close(); j.close()
                    j = Journal(root,'A'); self.addCleanup(j.close)
                    u = ChunkedUnified(root/'cache',mode='single')
                steps = 1
                while not u.current.step(j,**common)['complete']:
                    steps += 1
                    self.assertLessEqual(steps,count//64+3)
                advance(path,j,source_epoch='fixture',as_of=LATER,
                    caps=IndexCaps(count+10,10000,10000000,100000),max_postings=100000)
                s = CognitiveSession(j,'fixture',LATER)
                r = prepare(s,u,path,question='next step?',context_options=opts,caps=exchange)
                context = json.loads(json.loads(r.body)['messages'][1]['content'])['context']
                entries = [e for tier in ('immediate','working','retrieved') for e in context[tier]]
                self.assertEqual({e['id'] for e in entries},{'o1','c1','p1','a1','f2'})
                self.assertEqual(len(entries),5)
                full = j.recover(as_of=LATER)
                baseline = canonical(full['history']).encode('ascii')
                compact = canonical(context).encode('ascii')
                self.assertEqual(len(full['history']),count+7)
                self.assertLess(len(compact),len(baseline))
                for provider in FORMATS:
                    encode_request(provider,r,model='fixture',max_output_tokens=100,caps=exchange)
                    proposal = canonical(dict(request_id=r.request_id,observations=[dict(text='fixture',references=['f2'])]))
                    if provider == FORMATS[0]:
                        body = dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=proposal))])
                    elif provider == FORMATS[1]:
                        body = dict(role='assistant',stop_reason='end_turn',content=[dict(type='text',text=proposal)])
                    else:
                        body = dict(candidates=[dict(finishReason='STOP',content=dict(role='model',parts=[dict(text=proposal)]))])
                    result = json.loads(decode_response(provider,s,r,canonical(body).encode(),caps=exchange))
                    self.assertFalse(result['truth_verified']); self.assertFalse(result['journal_write_authorized'])
                self.assertEqual(full,j.recover(as_of=LATER))
                self.assertEqual(r,prepare(CognitiveSession(j,'fixture',LATER,expected_token=s.token),u,path,
                    question='next step?',context_options=opts,caps=exchange))
                j.commit('new',[])
                with self.assertRaises(Conflict): s.describe()
                print('L14-A',canonical(dict(events=count+7,history_bytes=len(baseline),context_bytes=len(compact),
                    request_bytes=len(r.body),mandatory_retained=4,mandatory_expected=4,
                    foreign_entries=0,reopened=restart)),flush=True)
            finally:
                u.close()
                j.close()

    def test_64_revisions(self): self.scenario(64)
    def test_512_revisions_restart(self): self.scenario(512,True)
    def test_2048_revisions_restart(self): self.scenario(2048,True)
