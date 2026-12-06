import copy, unittest
from renew import proposal, MAX_EXTENSION
from ctxvyr_cognitive.dependencies import digest

class Tests(unittest.TestCase):
    def setUp(self):
        self.old={'update':{'body':{'project':'alpha','valid_from':10,'expires_at':200}},'metadata':{'records':[{'key':'k','version':1,'valid_from':10,'expires_at':200,'priority':2}]}}
        self.spec={'project':'alpha','previous':digest(self.old['update']['body']),'expires_at':300}
    def test_only_version_expiry(self):
        original=copy.deepcopy(self.old); r=proposal(self.old,self.spec,100)
        self.assertEqual(r['records'],[{'key':'k','version':2,'valid_from':10,'expires_at':300,'priority':2}]);self.assertEqual(self.old,original)
    def test_bad_specs(self):
        for change in ({'project':'beta'},{'previous':'0'*64},{'expires_at':True},{'expires_at':200},{'expires_at':100+MAX_EXTENSION+1},{'extra':1}):
            with self.subTest(change=change),self.assertRaises(ValueError):proposal(self.old,self.spec|change,100)
    def test_expired(self):
        with self.assertRaises(ValueError):proposal(self.old,self.spec,200)
    def test_nonuniform(self):
        self.old['metadata']['records'][0]['expires_at']=190
        with self.assertRaises(ValueError):proposal(self.old,self.spec,100)
    def test_max(self):
        self.assertEqual(proposal(self.old,self.spec|{'expires_at':100+MAX_EXTENSION},100)['records'][0]['expires_at'],100+MAX_EXTENSION)
