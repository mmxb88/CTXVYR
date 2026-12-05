import unittest
from ctxvyr_adaptive.atomic import execute
from ctxvyr_adaptive.supervisor import BudgetExceeded

class Tests(unittest.TestCase):
    def setUp(self):
        self.keys=['a','b','c']; self.groups=[['a'],['b','c']]; self.invocations=[]; self.full=[]
    def invoke(self,i,g):
        self.invocations.append(i)
        return dict(results=[dict(key=k,status='available',value=k) for k in g],action_authorized=False)
    def verify(self,c): self.full.append(c); return True
    def go(self,**kwargs):
        kw=dict(invoke=self.invoke,verify_group=lambda *a:True,verify_full=self.verify,check=lambda:None);kw.update(kwargs)
        return execute(self.keys,self.groups,**kw)
    def denied(self,r,reason): self.assertEqual(r,dict(status='unavailable',response=None,action_authorized=False,reason=reason))
    def test_success(self):
        r=self.go();self.assertEqual(r['status'],'accepted');self.assertEqual([x['key'] for x in r['response']['results']],self.keys)
    def test_invalid_partition(self):
        self.groups=[['a','b'],['b','c']];self.denied(self.go(),'scope');self.assertEqual(self.invocations,[])
    def test_second_call_budget(self):
        def run(i,g):
            if i: raise BudgetExceeded('cap')
            return self.invoke(i,g)
        self.denied(self.go(invoke=run),'budget');self.assertEqual(self.invocations,[0]);self.assertEqual(self.full,[])
    def test_group_rejected(self):
        self.denied(self.go(verify_group=lambda i,*a:i==0),'group_verification');self.assertEqual(self.full,[])
    def test_final_rejected(self): self.denied(self.go(verify_full=lambda c:False),'full_verification')
    def test_malformed(self): self.denied(self.go(invoke=lambda *a:{'results':[]}), 'execution')
    def test_duplicate_keys(self):
        def run(i,g):
            c=self.invoke(i,g);c['results'][-1]['key']='a';return c
        self.denied(self.go(invoke=run),'execution')
    def test_authorization(self):
        def run(i,g):
            c=self.invoke(i,g);c['action_authorized']=True;return c
        self.denied(self.go(invoke=run),'execution')
    def test_expired_value(self):
        def run(i,g):
            c=self.invoke(i,g);c['results'][0]['status']='expired';return c
        self.denied(self.go(invoke=run),'execution')
    def test_expiry_after_final_verification(self):
        def check():
            if self.full: raise BudgetExceeded('deadline')
        self.denied(self.go(check=check),'budget')
    def test_verifier_mutation(self):
        def verify(c): c['results'].clear();return True
        self.assertEqual(len(self.go(verify_full=verify)['response']['results']),3)
    def test_exception_no_partial(self):
        def run(i,g):
            if i: raise RuntimeError('secret')
            return self.invoke(i,g)
        self.denied(self.go(invoke=run),'execution')

if __name__=='__main__': unittest.main()
