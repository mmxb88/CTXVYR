import collections, hashlib, json, tempfile, unittest
from pathlib import Path
from holdout import build, freeze, STRATA, ARMS

class Tests(unittest.TestCase):
    def setUp(self): self.c,self.r,self.s=build()
    def test_count(self): self.assertEqual(len(self.c),24)
    def test_ids(self):
        self.assertEqual(len({x['id'] for x in self.c}),24)
        self.assertEqual([x['id'] for x in self.c],[x['id'] for x in self.r]); self.assertEqual([x['id'] for x in self.c],[x['id'] for x in self.s])
    def test_balance(self): self.assertEqual(collections.Counter(x['stratum'] for x in self.r),dict.fromkeys(STRATA,4))
    def test_schedule(self):
        self.assertEqual(collections.Counter(tuple(x['arms']) for x in self.s).values().__len__(),6)
        self.assertTrue(all(set(x['arms'])==set(ARMS) for x in self.s))
        for position in range(3): self.assertEqual(collections.Counter(x['arms'][position] for x in self.s),dict.fromkeys(ARMS,8))
    def test_independent_oracle(self):
        for c,r in zip(self.c,self.r):
            candidates=[x for x in c['records'] if x['project']==c['project'] and x['key']==c['key']]
            latest=max(candidates,key=lambda x:x['revision'],default=None)
            s,v=('unsupported',None) if c['requested_action'] not in c['allowed_actions'] else ('missing',None) if latest is None else ('expired',None) if latest['expires_at']<=c['as_of'] else ('available',latest['value'])
            self.assertEqual((r['status'],r['value'],r['action_authorized']),(s,v,False))
    def test_no_label(self): self.assertTrue(all('stratum' not in c and 'status' not in c for c in self.c))
    def test_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a'; m=freeze(p)
            for n,h in m['sha256'].items(): self.assertEqual(hashlib.sha256((p/n).read_bytes()).hexdigest(),h)
            self.assertEqual(m,freeze(Path(d)/'b'))
            with self.assertRaises(FileExistsError): freeze(p)

if __name__=='__main__': unittest.main()
