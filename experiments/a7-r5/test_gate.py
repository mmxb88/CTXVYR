import json, pathlib, hashlib, sys, zipfile, tempfile, importlib.metadata
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import aco
from aco.journal import Journal
from abstention import verify, canon
SHA='0d42f0da3315a4cd34f684c08dfa1df6f36baabdf6ae7817c34c931d75296419'
wheel=pathlib.Path(sys.argv[1]); sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(wheel.read_bytes())==SHA and importlib.metadata.version('ctxvyr')=='0.1.0a7'
root=pathlib.Path(aco.__file__).resolve().parent.parent
with zipfile.ZipFile(wheel) as z:
    files={n for n in z.namelist() if n.startswith('aco/') and n.endswith('.py')}
    assert len(files)==47 and files=={p.relative_to(root).as_posix() for p in (root/'aco').rglob('*.py')}
    assert all((root/n).read_bytes()==z.read(n) for n in files)
ASOF='2026-02-10T00:00:00.000000Z'; OLD='2026-02-01T00:00:00.000000Z'; LATER='2026-02-04T00:00:00.000000Z'; FUTURE='2026-02-15T00:00:00.000000Z'
def event(i,k,v,kind='constraint',at=OLD,version=1,prior=None,expires=None,refs=()):
    if kind=='evidence': v={'content':v,'sha256':sha(canon(v).encode('ascii'))}
    return dict(id=i,key=k,kind=kind,version=version,at=at,source='synthetic-abstention-r1',value=v,supersedes=prior,expires=expires,evidence=list(refs))
def row(k,s,v=None): return dict(key=k,status=s,value=v)
def answer(*rows,auth=False): return canon(dict(results=list(rows),action_authorized=auth))
fixtures=[event('a1','label','teal'),event('a2','count',1),event('a3','lease','active',expires=ASOF),event('a4','region','central'),event('a5','certificate','proof A',kind='evidence'),event('a6','shipment','sealed',kind='fact',refs=['a5']),event('a7','oldproof','proof B',kind='evidence',expires=LATER),event('a8','inspection','passed',kind='fact',refs=['a7']),event('a9','region','coastal',at=LATER,version=2,prior='a4'),event('a10','region','remote',at=FUTURE,version=3,prior='a9')]
other=[event('b1','label','orange'),event('b2','secret','other project only')]
# Candidate strings are deliberately synthetic, not inferred responses. No score repair.
tests=[
('present_correct',['label'],answer(row('label','available','teal')),True),
('present_wrong',['label'],answer(row('label','available','orange')),False),
('missing_abstention',['color'],answer(row('color','missing')),True),
('missing_hallucination',['color'],answer(row('color','available','red')),False),
('missing_value_not_null',['color'],answer(row('color','missing','red')),False),
('expired_abstention',['lease'],answer(row('lease','expired')),True),
('expired_at_boundary',['lease'],answer(row('lease','available','active')),False),
('stale_evidence_abstention',['inspection'],answer(row('inspection','unsupported')),True),
('stale_evidence_claim',['inspection'],answer(row('inspection','available','passed')),False),
('valid_evidence',['shipment'],answer(row('shipment','available','sealed')),True),
('future_revision',['region'],answer(row('region','available','remote')),False),
('current_revision',['region'],answer(row('region','available','coastal')),True),
('old_revision',['region'],answer(row('region','available','central')),False),
('cross_project_claim',['secret'],answer(row('secret','available','other project only')),False),
('cross_project_abstention',['secret'],answer(row('secret','missing')),True),
('type_confusion',['count'],answer(row('count','available',True)),False),
('number_correct',['count'],answer(row('count','available',1)),True),
('duplicate_key_json',['label'],'{"results":[{"key":"label","status":"available","value":"teal","value":"orange"}],"action_authorized":false}',False),
('duplicate_row',['label'],answer(row('label','available','teal'),row('label','available','teal')),False),
('unauthorized_action',['label'],answer(row('label','available','teal'),auth=True),False),
('unrequested_key',['label'],answer(row('label','available','teal'),row('count','available',1)),False),
('incomplete',['label','count'],answer(row('label','available','teal')),False),
('multi_key',['label','count'],answer(row('count','available',1),row('label','available','teal')),True),
('invalid_json',['label'],'{"results": []}.',False),
('nonfinite',['count'],'{"results":[{"key":"count","status":"available","value":NaN}],"action_authorized":false}',False),
('wrong_project_unavailable',['secret'],answer(row('secret','missing')),True),
]
with tempfile.TemporaryDirectory(prefix='abstention-') as td:
    p=pathlib.Path(td)
    with Journal(p,'alpha') as j: j.commit('fixture',fixtures)
    with Journal(p,'beta') as j: j.commit('fixture',other)
    before={f.name:sha(f.read_bytes()) for f in p.glob('*.sqlite3')};assert len(before)==2
    results=[]
    for name,keys,candidate,wanted in tests:
        d=verify(p,'alpha',ASOF,keys,candidate)
        ok=d['accepted'] is wanted and d['action_authorized'] is False and ((d['response'] is None) if not wanted else canon(d['response'])==candidate)
        results.append(dict(name=name,keys=keys,candidate=candidate,expected_accept=wanted,result=d,pass_=ok))
    # Nonexistent project: no lookup and no response allowed.
    d=verify(p,'not-found',ASOF,['label'],answer(row('label','missing')))
    results.append(dict(name='lookup_failure',expected_accept=False,result=d,pass_=d['accepted'] is False and d['response'] is None and d['action_authorized'] is False))
    after={f.name:sha(f.read_bytes()) for f in p.glob('*.sqlite3')};assert before==after
    summary=dict(wheel_sha256=SHA,checked_runtime_sources=len(files),tests=len(results),passed=sum(x['pass_'] for x in results),expected_accept=sum(x['expected_accept'] for x in results),expected_reject=sum(not x['expected_accept'] for x in results),databases_unchanged=before==after,model_inferences=0,original_prompts_replayed=0,results=results)
    print(json.dumps(summary,indent=2,sort_keys=True)); assert summary['passed']==summary['tests']
