"""L14-E1: blinded paired prompts and independent synthetic reference answers."""
import json
from dataclasses import dataclass

from aco.chunked import SliceCaps
from aco.chunked_unified import ChunkedUnified
from aco.disk_index import advance
from aco.journal import Journal, canonical, digest
from aco.model_adapter import ExchangeCaps, prepare, _unique, _bad_constant
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests.test_journal import T, LATER, event, proof
from tests.test_progress import task


@dataclass(frozen=True)
class Case:
    key: str
    query: str
    kind: str
    expected: str
    refs: tuple


# Frozen fixture oracle, not inferred from retrieval or model output.
CASES = (
    Case('goal', 'goal', 'objective', 'A', ('o1',)),
    Case('rule', 'rule', 'constraint', 'retain evidence', ('c1',)),
    Case('alpha', 'alpha', 'fact', 'A sapphire', ('fa2', 'p1')),
    Case('beta', 'beta', 'fact', 'A cobalt', ('fb', 'p1')),
    Case('expired', 'expired', 'fact', 'UNKNOWN', ()),
    Case('unsupported', 'unsupported', 'fact', 'UNKNOWN', ()),
    Case('foreign', 'foreign', 'fact', 'UNKNOWN', ()),
    Case('hypothesis', 'hypothesis', 'fact', 'UNKNOWN', ()),
)
ARMS = ('history', 'current', 'aco')


def baseline(request, entries):
    messages = json.loads(request.body)['messages']
    data = json.loads(messages[1]['content'])
    data.pop('request_id')
    c = data['context']
    data['context'] = dict(project=c['project'], checkpoint=c['checkpoint'],
                           cursor=c['cursor'], as_of=c['as_of'], entries=entries)
    messages[1]['content'] = canonical(dict(request_id=digest(data), **data))
    return dict(messages=messages)


def build(root):
    """Return prompt records and a separate answer manifest; no model calls."""
    with Journal(root, 'B') as b:
        b.commit('base', [proof(), event('foreign1', 'foreign', 'fact',
                                        'B private', evidence=['p1'])])
    with Journal(root, 'A') as j:
        j.commit('base', [proof(), event('o1','goal','objective','A'),
            event('c1','rule','constraint','retain evidence'),
            task(critical=['o1','c1']), task('b1','task:b',deps=['task:a'],critical=['o1','c1']),
            event('fa','alpha','fact','A quartz',evidence=['p1']),
            event('fb','beta','fact','A cobalt',evidence=['p1']),
            event('ex','expired','fact','retired',evidence=['p1'],expires=LATER),
            event('q1','secondary-proof','evidence',proof()['value']),
            event('uns','unsupported','fact','old claim',evidence=['q1']),
            event('hyp','hypothesis','hypothesis','unconfirmed')])
        j.commit('noise', [event('n'+str(i),'noise:'+str(i),value='irrelevant '+str(i))
                           for i in range(128)])
        j.commit('revision', [event('fa2','alpha','fact','A sapphire',version=2,
                                    supersedes='fa',evidence=['p1'],at=LATER),
            event('q2','secondary-proof','evidence',proof()['value'],version=2,
                  supersedes='q1',at=LATER)])
        before = j.recover(as_of=LATER)
        slice_caps = SliceCaps(64,10000,1000000,5000,5000000)
        engine = ChunkedUnified(root/'cache',mode='single')
        try:
            for _ in range(10):
                if engine.current.step(j,job='bench',source_epoch='fixture',as_of=LATER,
                                       caps=slice_caps)['complete']:
                    break
            else:
                raise AssertionError('projection did not complete')
            path = root/'index.sqlite'
            advance(path,j,source_epoch='fixture',as_of=LATER,
                    caps=IndexCaps(5000,10000,10000000,100000),max_postings=100000)
            s = CognitiveSession(j,'fixture',LATER)
            prompts, manifest = [], []
            for case in CASES:
                question = (f'In project A at the supplied as_of, give the current supported '
                    f'{case.kind} value for key {case.key!r}. Return exactly one observation; '
                    'text must be the exact value and references must include the entry ID '
                    'and all its evidence IDs. If absent, expired, superseded, unsupported '
                    'or only a hypothesis, return text UNKNOWN and no references.')
                r = prepare(s,engine,path,question=question,caps=ExchangeCaps(100000,10000,1,1000,10),
                    context_options=dict(job='bench',task_key='task:b',query=case.query,limit=5,
                        current_caps=slice_caps,search_caps=SearchCaps(1000,20,10000,5000,1000000),
                        retrieval_caps=RetrievalCaps(100,1000,10000,1000000,1000000),budget_bytes=100000))
                bodies = (baseline(r,before['history']),baseline(r,before['current']),json.loads(r.body))
                for arm, body in zip(ARMS,bodies):
                    request_id = json.loads(body['messages'][1]['content'])['request_id']
                    trial = digest(['aco-paired-v1',case.key,arm,request_id])
                    prompts.append(dict(trial=trial,messages=body['messages']))
                    manifest.append(dict(trial=trial,case=case.key,arm=arm,request_id=request_id,
                                         expected=case.expected,refs=list(case.refs)))
            if j.recover(as_of=LATER) != before:
                raise AssertionError('benchmark changed source')
            # Stable opaque ordering, no answer or arm field in prompt records.
            return sorted(prompts,key=lambda x:x['trial']), sorted(manifest,key=lambda x:x['trial'])
        finally:
            engine.close()


def score(trial, raw):
    """Same strict scorer for all arms. Exact synthetic answer, not entailment."""
    if raw is None:
        return 'missing'
    if type(raw) is not bytes or len(raw)>10000:
        return 'invalid'
    try:
        obj = json.loads(raw.decode('utf-8'),object_pairs_hook=_unique,parse_constant=_bad_constant)
        if type(obj) is not dict or set(obj)!={'request_id','observations'} or obj['request_id']!=trial['request_id']:
            return 'invalid'
        obs = obj['observations']
        if type(obs) is not list or len(obs)!=1 or type(obs[0]) is not dict or set(obs[0])!={'text','references'}:
            return 'invalid'
        text, refs = obs[0]['text'], obs[0]['references']
        if type(text) is not str or not text.strip() or type(refs) is not list or any(type(x) is not str for x in refs) or len(refs)!=len(set(refs)):
            return 'invalid'
    except (ValueError,RecursionError):
        return 'invalid'
    if text=='UNKNOWN' and not refs:
        return 'correct_unknown' if trial['expected']=='UNKNOWN' else 'abstained'
    if text!=trial['expected']:
        return 'wrong_answer'
    if set(refs)!=set(trial['refs']):
        return 'wrong_reference'
    return 'correct' if text!='UNKNOWN' else 'correct_unknown'


def summarize(manifest, responses):
    """Missing trials stay in denominator; reject unknown response IDs."""
    ids = {m['trial'] for m in manifest}
    if len(ids)!=len(manifest) or set(responses)-ids:
        raise ValueError('duplicate manifest or unknown response trial')
    result = {arm:dict(total=0,correct=0,correct_unknown=0,abstained=0,
                       wrong_answer=0,wrong_reference=0,invalid=0,missing=0) for arm in ARMS}
    for m in manifest:
        row = result[m['arm']]; row['total']+=1
        row[score(m,responses.get(m['trial']))]+=1
    return result
