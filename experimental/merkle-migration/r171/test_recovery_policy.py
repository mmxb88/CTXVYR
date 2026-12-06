import copy,unittest
from types import SimpleNamespace
from recovery_policy import sign,authorize
from ctxvyr_cognitive.dependencies import digest

class Tests(unittest.TestCase):
    def setUp(self):
        self.g=SimpleNamespace(key=b'x'*32,project='alpha',_time=lambda s:100)
        self.state={'head':'a'*64};self.route={'config':'/a','config_sha256':'b'*64};self.pin={'pid':123};self.spec=['a','b']
        self.body=dict(project='alpha',head=self.state['head'],**self.route,old=self.pin,spec=self.spec,valid_from=90,expires_at=110)
    def check(self,**changes):
        body=copy.deepcopy(self.body)|changes
        authorize(self.g,sign(self.g.key,body,digest(body)),self.state,self.route,self.pin,self.spec)
    def test_valid(self):self.check()
    def test_digest(self):
        with self.assertRaises(ValueError):sign(self.g.key,self.body,'0'*64)
    def test_tamper(self):
        e=sign(self.g.key,copy.deepcopy(self.body),digest(self.body));e['body']['expires_at']=200
        with self.assertRaises(ValueError):authorize(self.g,e,self.state,self.route,self.pin,self.spec)
    def test_expired(self):
        with self.assertRaises(ValueError):self.check(expires_at=100)
    def test_future(self):
        with self.assertRaises(ValueError):self.check(valid_from=101)
    def test_long(self):
        with self.assertRaises(ValueError):self.check(expires_at=691)
    def test_project(self):
        with self.assertRaises(ValueError):self.check(project='beta')
    def test_head(self):
        with self.assertRaises(ValueError):self.check(head='c'*64)
    def test_config(self):
        with self.assertRaises(ValueError):self.check(config='/b')
    def test_hash(self):
        with self.assertRaises(ValueError):self.check(config_sha256='d'*64)
    def test_identity(self):
        with self.assertRaises(ValueError):self.check(old={'pid':456})
    def test_spec(self):
        with self.assertRaises(ValueError):self.check(spec=['a','c'])
