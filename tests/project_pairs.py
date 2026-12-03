"""Separate synthetic project clusters; fixed oracle, no inference."""
import json
from tests.cognitive_pairs import Case, ARMS, baseline, score
from tests.evaluation_gate import freeze
from tests.paired_statistics import _summary
from tests.test_journal import T, LATER, event
from tests.test_progress import task
from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.journal import Journal, digest
from aco.model_adapter import ExchangeCaps, prepare
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession

# Explicit oracle, not derived from the journal or retrieval output.
ORACLE = {
    'archive': ('retain records', 'limit 30', 'batch B', 'UNKNOWN', 'certified'),
    'garden': ('plant herbs', 'limit 12', 'basil', 'granted', 'UNKNOWN'),
    'studio': ('publish audio', 'limit 8', 'mix C', 'UNKNOWN', 'UNKNOWN'),
    'workshop': ('repair sensor', 'limit 4', 'part D', 'granted', 'certified'),
}
KEYS = ('goal','rule','alpha','permit','claim','foreign')
REFS = (('o1',),('c1',),('f2','p1'),('x1','p1'),('g1','q1'),())
CASES = tuple(Case(f'{project}:{key}', key,
                   'objective' if key=='goal' else 'constraint' if key=='rule' else 'fact',
                   value, refs if value!='UNKNOWN' else ())
              for project, values in ORACLE.items()
              for key,value,refs in zip(KEYS, (*values,'UNKNOWN'), REFS))


def build(root):
    prompts, manifest, cursors = [], [], {}
    with Journal(root,'excluded') as j:
        j.commit('base',[event('p1','proof','evidence',{'content':'excluded','sha256':digest('excluded')}),
                         event('foreign1','foreign','fact','foreign-only-secret',evidence=['p1'])])
    for i,(project,goal,rule,value,expired,revoked) in enumerate((
            ('archive','retain records','limit 30','batch B',True,False),
            ('garden','plant herbs','limit 12','basil',False,True),
            ('studio','publish audio','limit 8','mix C',True,True),
            ('workshop','repair sensor','limit 4','part D',False,False))):
        with Journal(root,project) as j:
            proof = {'content':project+' source','sha256':digest(project+' source')}
            j.commit('base',[event('p1','proof','evidence',proof),event('q1','secondary-proof','evidence',proof),
                event('o1','goal','objective',goal),event('c1','rule','constraint',rule),task(critical=['o1','c1']),
                event('f1','alpha','fact',project+' obsolete',evidence=['p1']),
                event('x1','permit','fact','granted',evidence=['p1'],expires=LATER if expired else None),
                event('g1','claim','fact','certified',evidence=['q1'])])
            for batch in range(i+1):
                j.commit(f'noise-{batch}',[event(f'n{batch}-{n}',f'noise:{batch}:{n}',value=project+' unrelated '*16) for n in range(64)])
            changes=[event('f2','alpha','fact',value,evidence=['p1'],version=2,supersedes='f1',at=LATER)]
            if revoked: changes.append(event('q2','secondary-proof','evidence',proof,version=2,supersedes='q1',at=LATER))
            j.commit('revision',changes)
            snapshot=j.recover(as_of=LATER); cursors[project]=snapshot['cursor']
            engine=ChunkedUnified(root/f'cache-{project}',mode='single')
            caps=SliceCaps(64,10000,1000000,5000,5000000)
            try:
                for _ in range(10):
                    if engine.current.step(j,job='bench',source_epoch='cluster',as_of=LATER,caps=caps)['complete']: break
                else: raise AssertionError('incomplete projection')
                index=root/f'index-{project}.sqlite'
                advance(index,j,source_epoch='cluster',as_of=LATER,caps=IndexCaps(5000,10000,10000000,100000),max_postings=100000)
                session=CognitiveSession(j,'cluster',LATER)
                for case in (c for c in CASES if c.key.startswith(project+':')):
                    question=(f'In project {project}, give the current supported {case.kind} for key {case.query!r}. '
                              'Return exactly one observation with exact value and all entry/evidence IDs. '
                              'For absent, expired, superseded, unsupported or hypothetical values return UNKNOWN and no references.')
                    r=prepare(session,engine,index,question=question,caps=ExchangeCaps(100000,10000,1,1000,10),
                        context_options=dict(job='bench',task_key='task:a',query=case.query,limit=5,current_caps=caps,
                            search_caps=SearchCaps(1000,20,10000,5000,1000000),
                            retrieval_caps=RetrievalCaps(1000,5000,10000,10000000,10000000),budget_bytes=100000))
                    for arm,body in zip(ARMS,(baseline(r,snapshot['history']),baseline(r,snapshot['current']),json.loads(r.body))):
                        rid=json.loads(body['messages'][1]['content'])['request_id']
                        ident=digest(['aco-paired-v1',case.key,arm,rid])
                        prompts.append(dict(trial=ident,messages=body['messages']))
                        manifest.append(dict(trial=ident,case=case.key,arm=arm,request_id=rid,expected=case.expected,refs=list(case.refs)))
                if j.recover(as_of=LATER)!=snapshot: raise AssertionError('journal changed')
            finally: engine.close()
    return sorted(prompts,key=lambda p:p['trial']),sorted(manifest,key=lambda m:m['trial']),cursors


def report(prompts, manifest, responses, *, frozen_sha, provenance):
    if freeze(prompts,manifest,cases=CASES)!=frozen_sha: raise ValueError('experiment changed')
    if provenance not in ('fixture','local_model'): raise ValueError('explicit provenance required')
    if set(responses)-{m['trial'] for m in manifest}: raise ValueError('unknown response trial')
    outcomes={(m['case'],m['arm']):score(m,responses.get(m['trial'])) for m in manifest}
    by_project={p:{arm:_summary(outcomes,[c.key for c in CASES if c.key.startswith(p+':')],arm)
                   for arm in ARMS if arm!='aco'} for p in ORACLE}
    macro={arm:{metric:sum(v[arm][metric] for v in by_project.values())/len(by_project)
                for metric in ('baseline_success','aco_success','success_difference')}
           for arm in ARMS if arm!='aco'}
    return dict(schema='aco-project-clusters-v1',frozen_sha=frozen_sha,provenance=provenance,
                synthetic_clusters=len(by_project),scheduled_trials=len(manifest),by_project=by_project,
                macro=macro,inference_permitted=False,actual_model_qualified=False)
