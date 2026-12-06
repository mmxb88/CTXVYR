import copy, unittest
from onboard import catalog
from ctxvyr_segmented_mcp.segmented import bucket

class Tests(unittest.TestCase):
    def setUp(self):
        keys=[next(f'k{i}' for i in range(100) if bucket(f'k{i}',2)==b) for b in (0,1)]
        self.spec=dict(project='alpha',valid_from=90,expires_at=200,constraints=[dict(key=k,value='preuve',domain='audit',mandatory=i==0,requires=[],priority=i) for i,k in enumerate(keys)])
    def test_valid(self):
        b,m=catalog(self.spec,100);self.assertEqual(len(b['entries']),2);self.assertEqual(len(m['records']),2)
    def reject(self,fn):
        s=copy.deepcopy(self.spec);fn(s)
        with self.assertRaises(ValueError):catalog(s,100)
    def test_expired(self):self.reject(lambda s:s.update(expires_at=100))
    def test_future(self):self.reject(lambda s:s.update(valid_from=101))
    def test_overlong_validity(self):self.reject(lambda s:s.update(expires_at=86501))
    def test_project(self):self.reject(lambda s:s.update(project='../alpha'))
    def test_duplicate(self):self.reject(lambda s:s['constraints'][1].update(key=s['constraints'][0]['key']))
    def test_dependency(self):self.reject(lambda s:s['constraints'][0].update(requires=['unknown']))
    def test_no_mandatory(self):self.reject(lambda s:s['constraints'][0].update(mandatory=False))
    def test_domain(self):self.reject(lambda s:s['constraints'][0].update(domain='unknown'))
    def test_priority(self):self.reject(lambda s:s['constraints'][0].update(priority=True))
    def test_value(self):self.reject(lambda s:s['constraints'][0].update(value='x'*4097))
    def test_extra_field(self):self.reject(lambda s:s['constraints'][0].update(command='ignored'))
