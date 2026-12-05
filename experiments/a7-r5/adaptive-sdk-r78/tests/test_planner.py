import unittest
from ctxvyr_adaptive.planner import Budget, plan


class Tests(unittest.TestCase):
    def setUp(self):
        self.keys = ['k'+str(i) for i in range(16)]
        self.costs = {(a,b):(100+30*(b-a),64*(b-a)) for a in range(16) for b in range(a+1,min(a+4,16)+1)}
    def test_four_groups(self):
        p=plan(self.keys,self.costs,Budget(4096,3000,4))
        self.assertEqual(p['calls'],4)
        self.assertEqual([k for g in p['groups'] for k in g['keys']],self.keys)
    def test_small_single_call(self):
        self.assertEqual(plan(self.keys[:2],{(0,2):(100,128)},Budget(512,512,1))['calls'],1)
    def test_budget(self):
        p=plan(self.keys,self.costs,Budget(4096,3000,4))
        self.assertIsNone(plan(self.keys,self.costs,Budget(4096,p['reserved_tokens']-1,4)))
    def test_call_cap(self):
        self.assertIsNone(plan(self.keys,self.costs,Budget(4096,5000,3)))
    def test_context_cap(self):
        self.assertIsNone(plan(self.keys,self.costs,Budget(100,5000,16)))
    def test_missing_cost(self):
        self.assertIsNone(plan(self.keys,{},Budget(4096,5000,16)))
    def test_bad_scope(self):
        with self.assertRaises(ValueError): plan(['x','x'],{},Budget(512,512,1))
    def test_bad_cost(self):
        with self.assertRaises(ValueError): plan(['x'],{(0,1):(True,1)},Budget(512,512,1))
    def test_bad_budget(self):
        with self.assertRaises(ValueError): plan(['x'],{},Budget(512,512,True))
    def test_adaptive_split(self):
        costs={(0,3):(400,192),(0,1):(50,64),(1,3):(60,128)}
        p=plan(self.keys[:3],costs,Budget(512,500,2))
        self.assertEqual([len(g['keys']) for g in p['groups']],[1,2])
    def test_min_tokens_not_greedy(self):
        costs={(0,2):(400,128),(2,3):(20,64),(0,1):(20,64),(1,3):(20,128)}
        p=plan(self.keys[:3],costs,Budget(1024,1000,2))
        self.assertEqual([len(g['keys']) for g in p['groups']],[1,2])
    def test_margin(self):
        self.assertIsNone(plan(['x'],{(0,1):(100,64)},Budget(171,1000,1)))

if __name__=='__main__': unittest.main()
