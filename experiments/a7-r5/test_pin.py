"""Targeted tests: valid current answers must fail with a mismatching pin."""
import pathlib, sys, tempfile, json
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from aco.journal import Journal
from abstention import canon
from router import route
AT='2026-02-01T00:00:00.000000Z'; NOW='2026-02-10T00:00:00.000000Z'
def e(i,v,version=1,prior=None):
    return dict(id=i,key='color',kind='constraint',version=version,at=AT,source='r8-pin',value=v,supersedes=prior,expires=None,evidence=[])
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td)
    with Journal(p,'one') as j: j.commit('initial',[e('a','cyan')])
    with Journal(p,'two') as j: j.commit('initial',[e('b','orange')])
    old=route(p,'one',NOW,['color'],'prepare')['resume_token']
    other=route(p,'two',NOW,['color'],'direct')
    assert other['status']=='accepted'
    assert route(p,'two',NOW,['color'],'verify',candidate=canon(other['response']),resume_token=other['resume_token'])['status']=='accepted'
    assert route(p,'two',NOW,['color'],'verify',candidate=canon(other['response']),resume_token=old)['status']=='rejected'
    with Journal(p,'one') as j: j.commit('revision',[e('c','navy',2,'a')])
    new=route(p,'one',NOW,['color'],'direct')
    assert new['status']=='accepted'
    assert route(p,'one',NOW,['color'],'verify',candidate=canon(new['response']),resume_token=new['resume_token'])['status']=='accepted'
    assert route(p,'one',NOW,['color'],'verify',candidate=canon(new['response']),resume_token=old)['status']=='rejected'
print(json.dumps({'tests':2,'passed':2,'checks':['valid answer with wrong project pin rejected','valid new answer with old pin rejected'],'positive_controls':2,'model_calls':0}))
