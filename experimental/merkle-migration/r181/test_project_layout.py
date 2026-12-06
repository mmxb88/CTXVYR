import copy, os, tempfile, unittest
from pathlib import Path
from project_layout import validate, provision

PROJECTS=[dict(project='alpha',service_uid=61001,agent_uids=[61002]),dict(project='beta',service_uid=61011,agent_uids=[61012])]
class Tests(unittest.TestCase):
    def test_valid(self):validate(PROJECTS)
    def test_invalid(self):
        for field,value in [('project','../escape'),('project','alpha'),('service_uid',61001),('service_uid',61002),('service_uid',0),('agent_uids',[61002]),('agent_uids',[61011]),('agent_uids',[True]),('agent_uids',[]),('agent_uids',[61012,61012])]:
            p=copy.deepcopy(PROJECTS);p[1][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):validate(p)
    @unittest.skipUnless(os.geteuid()==0,'root fixture required')
    def test_fresh_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'projects';provision(root,PROJECTS)
            for p in PROJECTS:
                private=root/p['project']/'private';acl=private/'agents.json'
                self.assertEqual(private.stat().st_uid,p['service_uid']);self.assertEqual(private.stat().st_mode&0o777,0o700)
                self.assertEqual(acl.stat().st_uid,p['service_uid']);self.assertEqual(acl.stat().st_mode&0o777,0o600)
            with self.assertRaises(FileExistsError):provision(root,PROJECTS)
    @unittest.skipUnless(os.geteuid()==0,'root fixture required')
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'alias';p.symlink_to(Path(d));self.assertRaises(ValueError,provision,p,PROJECTS)
    @unittest.skipUnless(os.geteuid()==0,'root fixture required')
    def test_invalid_no_creation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad';self.assertRaises(ValueError,provision,p,[]);self.assertFalse(p.exists())
