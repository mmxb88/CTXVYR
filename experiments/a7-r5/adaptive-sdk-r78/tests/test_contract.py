import json, unittest, importlib.metadata as md
from pathlib import Path
import ctxvyr_adaptive as sdk
from ctxvyr_adaptive import Budget, BudgetExceeded, Supervisor, retrieve

class FakeClient:
    def __init__(self): self.mode='ok'
    def prepare(self, now, keys):
        if self.mode=='prepare': return None, {'status':'unavailable'}
        return tuple(keys), {'status':'prepared','context':{'results':[{'key':k,'status':'available','value':k} for k in keys],'action_authorized':False}}
    def verify(self,handle,candidate):
        if self.mode=='group_verification' or self.mode=='full_verification' and len(handle)==6: return {'status':'rejected'}
        return {'status':'accepted'}

class Contract(unittest.TestCase):
    def test_exports_and_distribution(self):
        self.assertEqual(set(sdk.__all__),{'Budget','BudgetExceeded','Supervisor','retrieve'})
        self.assertEqual(sdk.__version__,md.version('ctxvyr-adaptive-sdk'))
        self.assertIn('site-packages',str(Path(sdk.__file__).resolve()))
        self.assertEqual(md.version('ctxvyr'),'0.1.0a7')
        self.assertEqual(md.version('ctxvyr-router'),'0.1.0a1')
    def call(self,mode='ok',**kwargs):
        c=FakeClient(); c.mode=mode
        args=dict(measure=lambda c:(100,64*len(c['results'])),generate=lambda c,r:c,check=lambda:None); args.update(kwargs)
        return retrieve(c,'now',list('abcdef'),Budget(512,1000,2),**args)
    def denied(self,out,reason): self.assertEqual(out,{'status':'unavailable','response':None,'action_authorized':False,'reason':reason}); json.dumps(out,allow_nan=False)
    def test_success_envelope(self):
        out=self.call(); self.assertEqual(set(out),{'status','response','action_authorized'}); self.assertEqual(out['status'],'accepted');self.assertIs(out['action_authorized'],False); self.assertEqual(len(out['response']['results']),6); json.dumps(out,allow_nan=False)
    def test_prepare(self): self.denied(self.call('prepare'),'prepare')
    def test_plan(self): self.denied(self.call(measure=lambda c:(500,100)),'plan')
    def test_scope(self): self.denied(retrieve(FakeClient(),'now',['a','a'],Budget(512,1000,2),measure=None,generate=None,check=None),'scope')
    def test_budget(self):
        def fail(): raise BudgetExceeded('private diagnostic')
        self.denied(self.call(check=fail),'budget')
    def test_execution(self):
        def fail(c): raise RuntimeError('private diagnostic')
        self.denied(self.call(measure=fail),'execution')
    def test_group_reject(self): self.denied(self.call('group_verification'),'group_verification')
    def test_full_reject(self): self.denied(self.call('full_verification'),'full_verification')
