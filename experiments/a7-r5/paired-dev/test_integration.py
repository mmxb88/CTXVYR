import tempfile
import unittest
from pathlib import Path
from integration import run_one, admit

class JournalDouble:
    def __init__(self, root, project): self.path = root/(project+'.sqlite3')
    def __enter__(self): self.path.touch(); return self
    def __exit__(self,*args): pass
    def commit(self, name, events): self.path.write_text(name)

class ClientDouble:
    calls = 0
    mutate = False
    def __init__(self, root, project): self.path = root/(project+'.sqlite3')
    def direct(self, now, keys):
        ClientDouble.calls += 1
        if ClientDouble.mutate: self.path.write_text('changed')
        return dict(status='available', value='actual', action_authorized=False)

class Tests(unittest.TestCase):
    def setUp(self):
        ClientDouble.calls=0; ClientDouble.mutate=False
        self.case=dict(id='x', key='k')
        self.plan=dict(projects={'p':[{'id':'e'}]}, project='p', as_of='t', keys=['k'], permitted=True)
    def run_case(self): return run_one(self.case, lambda _:self.plan, JournalDouble, ClientDouble, lambda reply,key:reply)
    def test_lookup(self):
        result=self.run_case(); self.assertEqual(result['value'],'actual'); self.assertEqual(result['stage'],'engine_lookup'); self.assertEqual(ClientDouble.calls,1)
    def test_permission(self):
        self.plan['permitted']=False; result=self.run_case(); self.assertEqual(result['stage'],'host_permission_refusal'); self.assertEqual(result['status'],'unsupported'); self.assertEqual(ClientDouble.calls,0)
    def test_mutation(self):
        ClientDouble.mutate=True
        with self.assertRaisesRegex(ValueError,'mutated'): self.run_case()
    def test_missing_db(self):
        class BadJournal(JournalDouble):
            def __enter__(self): return self
            def commit(self,*args): pass
        with self.assertRaisesRegex(ValueError,'inventory'): run_one(self.case,lambda _:self.plan,BadJournal,ClientDouble,lambda r,k:r)
    def test_wrong_wheel(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'fake.whl'; p.write_bytes(b'not a wheel')
            with self.assertRaisesRegex(ValueError,'unadmitted'): admit(p,d,'0.1.0a7')

if __name__=='__main__': unittest.main()
