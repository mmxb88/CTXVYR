import itertools, json, unittest
from ctxvyr_adaptive.unified import feasible_intervals, retrieve
from ctxvyr_adaptive.planner import Budget
from ctxvyr_adaptive.supervisor import BudgetExceeded

class Client:
    def __init__(self): self.rev=0; self.prepares=[]; self.verifies=[]
    def prepare(self,now,keys):
        self.prepares.append(tuple(keys)); return (self.rev,tuple(keys)),dict(status='prepared',context=self.context(keys))
    def context(self,keys): return dict(results=[dict(key=k,status='available',value=k+str(self.rev)) for k in keys],action_authorized=False)
    def verify(self,h,c):
        self.verifies.append(h); return dict(status='accepted' if h[0]==self.rev and json.loads(c)==self.context(h[1]) else 'rejected')

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=Client(); self.keys=list('abcdef'); self.measured=[]; self.generated=[]
    def measure(self,c): self.measured.append(c); return 100,64*len(c['results'])
    def generate(self,c,r): self.generated.append(c); return c
    def go(self,**kw):
        args=dict(measure=self.measure,generate=self.generate,check=lambda:None); args.update(kw)
        return retrieve(self.c,'now',self.keys,Budget(512,1000,2),**args)
    def test_exhaustive_edges(self):
        for n,cap,calls in itertools.product(range(1,17),range(1,5),range(1,5)):
            expected=set()
            for count in range(1,calls+1):
                for sizes in itertools.product(range(1,cap+1),repeat=count):
                    if sum(sizes)!=n: continue
                    a=0
                    for size in sizes: expected.add((a,a+size)); a+=size
            self.assertEqual(feasible_intervals(n,cap,calls),sorted(expected))
    def test_success(self):
        r=self.go(); self.assertEqual(r['response'],self.c.context(self.keys)); self.assertEqual(len(self.measured),6);self.assertEqual(len(self.generated),2);self.assertEqual(len(self.c.verifies),3)
    def test_no_partition(self):
        self.keys=list('abcdefghi'); self.assertEqual(self.go()['reason'],'plan');self.assertEqual(self.measured,[])
    def test_duplicate(self): self.keys=['a','a'];self.assertEqual(self.go()['reason'],'scope')
    def test_plan_refusal(self): self.assertEqual(self.go(measure=lambda c:(500,100))['reason'],'plan');self.assertEqual(self.generated,[])
    def test_budget_measure(self):
        def fail(c): raise BudgetExceeded('private')
        self.assertEqual(self.go(measure=fail)['reason'],'budget'); self.assertEqual(self.generated,[])
    def test_budget_generation(self):
        def fail(c,r):
            if self.generated: raise BudgetExceeded('private')
            return self.generate(c,r)
        self.assertIsNone(self.go(generate=fail)['response']);self.assertEqual(len(self.generated),1)
    def test_mutated_measure(self):
        def measure(c): c['results'].clear();return 100,256
        self.assertEqual(self.go(measure=measure)['status'],'accepted')
    def test_wrong_generation(self):
        def wrong(c,r): c['results'][0]['value']='wrong';return c
        self.assertEqual(self.go(generate=wrong)['reason'],'group_verification')
    def test_changed_context(self):
        def change(c,r): self.c.rev+=1;return c
        self.assertIsNone(self.go(generate=change)['response'])
    def test_final_refusal(self):
        verify=self.c.verify
        self.c.verify=lambda h,c:dict(status='rejected') if len(h[1])==6 else verify(h,c)
        self.assertEqual(self.go()['reason'],'full_verification')
    def test_invalid_caps(self):
        with self.assertRaises(ValueError): feasible_intervals(6,5,2)

if __name__=='__main__': unittest.main()
