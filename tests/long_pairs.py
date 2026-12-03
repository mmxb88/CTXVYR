"""L17-B: independent longitudinal synthetic oracle, no model calls."""
import json
from tests.cognitive_pairs import Case, ARMS, baseline
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.journal import Journal, digest
from aco.model_adapter import ExchangeCaps, prepare
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession

END = '2026-01-03T00:00:00.000000Z'
# Fixed independently of the retrieval and journal outputs.
ORACLE = (
    (('o1','launch red'), ('c1','limit 20'), ('f1','red', 'p1'),
     ('x1','allowed','p1'), ('g1','verified','q1'), (), (), ()),
    (('o2','launch blue'), ('c2','limit 10'), ('f2','blue','p1'),
     (), (), (), (), ('b1','new','p1')),
    (('o3','launch green'), ('c3','limit 5'), ('f3','green','p1'),
     (), ('g2','restored','q2'), (), (), ('b2','revised','p1')),
)
KEYS = ('goal','rule','alpha','permit','claim','foreign','hypothesis','beta')
CASES = tuple(Case(f'{stage}:{key}',key,('objective' if key=='goal' else
    'constraint' if key=='rule' else 'fact'),row[1] if row else 'UNKNOWN',
    (row[0],*row[2:]) if row else ())
    for stage,rows in enumerate(ORACLE,1) for key,row in zip(KEYS,rows))


def build(root):
    with Journal(root,'B') as b:
        b.commit('foreign',[proof(),event('foreign1','foreign','fact','foreign secret',evidence=['p1'])])
    prompts, manifest, snapshots = [], [], []
    with Journal(root,'A') as j:
        j.commit('base',[proof(),event('q1','secondary-proof','evidence',proof()['value']),
            event('o1','goal','objective','launch red'),event('c1','rule','constraint','limit 20'),
            task('t1',critical=['o1','c1']),event('f1','alpha','fact','red',evidence=['p1']),
            event('x1','permit','fact','allowed',evidence=['p1'],expires=LATER),
            event('g1','claim','fact','verified',evidence=['q1']),
            event('h1','hypothesis','hypothesis','unconfirmed')])
        engine=ChunkedUnified(root/'cache',mode='single')
        try:
            for stage,at in enumerate((T,LATER,END),1):
                if stage>1:
                    prev=stage-1; color=('blue','green')[stage-2]
                    kw=dict(version=stage,at=at)
                    changes=[event(f'o{stage}','goal','objective','launch '+color,supersedes=f'o{prev}',**kw),
                        event(f'c{stage}','rule','constraint',f'limit {10 if stage==2 else 5}',supersedes=f'c{prev}',**kw),
                        task(f't{stage}',critical=[f'o{stage}',f'c{stage}'],objective=f'o{stage}',supersedes=f't{prev}',**kw),
                        event(f'f{stage}','alpha','fact',color,evidence=['p1'],supersedes=f'f{prev}',**kw)]
                    if stage==2:
                        changes.extend([event('q2','secondary-proof','evidence',proof()['value'],version=2,supersedes='q1',at=at),
                            event('b1','beta','fact','new',evidence=['p1'],at=at)])
                    else:
                        changes.extend([event('g2','claim','fact','restored',version=2,supersedes='g1',evidence=['q2'],at=at),
                            event('b2','beta','fact','revised',version=2,supersedes='b1',evidence=['p1'],at=at)])
                    j.commit(f'revision-{stage}',changes)
                for batch in range(4):
                    j.commit(f'noise-{stage}-{batch}',[event(f'n{stage}-{batch}-{i}',f'distractor:{stage}:{batch}:{i}',
                        value=f'unrelated turn {stage}-{batch}-{i} '+('context '*32),at=at) for i in range(64)])
                snapshot=j.recover(as_of=at); job=f'stage-{stage}'
                caps=SliceCaps(64,10000,1000000,5000,10000000)
                for _ in range(20):
                    if engine.current.step(j,job=job,source_epoch='long',as_of=at,caps=caps)['complete']: break
                else: raise AssertionError('stage incomplete')
                index=root/f'index-{stage}.sqlite'
                advance(index,j,source_epoch='long',as_of=at,caps=IndexCaps(5000,10000,10000000,100000),max_postings=100000)
                session=CognitiveSession(j,'long',at)
                for case in CASES[(stage-1)*8:stage*8]:
                    question=(f'In project A at the supplied as_of, give the current supported {case.kind} value for key {case.query!r}. '
                        'Return exactly one observation with exact text and entry ID plus all evidence IDs. '
                        'If absent, expired, superseded, unsupported or only a hypothesis, return UNKNOWN and no references.')
                    r=prepare(session,engine,index,question=question,caps=ExchangeCaps(100000,10000,1,1000,10),
                        context_options=dict(job=job,task_key='task:a',query=case.query,limit=5,current_caps=caps,
                        search_caps=SearchCaps(1000,20,10000,5000,1000000),
                        retrieval_caps=RetrievalCaps(1000,5000,10000,10000000,10000000),budget_bytes=100000))
                    for arm,body in zip(ARMS,(baseline(r,snapshot['history']),baseline(r,snapshot['current']),json.loads(r.body))):
                        rid=json.loads(body['messages'][1]['content'])['request_id']; trial=digest(['aco-paired-v1',case.key,arm,rid])
                        prompts.append(dict(trial=trial,messages=body['messages']))
                        manifest.append(dict(trial=trial,case=case.key,arm=arm,request_id=rid,expected=case.expected,refs=list(case.refs)))
                if j.recover(as_of=at)!=snapshot: raise AssertionError('source mutated')
                snapshots.append(snapshot['cursor'])
        finally: engine.close()
    return sorted(prompts,key=lambda p:p['trial']),sorted(manifest,key=lambda m:m['trial']),snapshots
