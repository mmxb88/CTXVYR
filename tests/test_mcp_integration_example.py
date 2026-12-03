import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco.journal import Journal
from examples import mcp_local as client
from tests.test_journal import T, event, proof


class IntegrationExampleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = Path(os.environ['ACO_INSTALLED_CLI']).resolve()
        self.args = (str(self.exe),str(self.root),'A','fixture',T)
        with Journal(self.root,'A') as j:
            j.commit('base',[proof(),event('o1','goal','objective','keep evidence'),
                event('f1','claim','fact','supported',evidence=['p1'])])
        with Journal(self.root,'B') as j:
            j.commit('base',[event('foreign','secret',value='B only')])
        self.hashes = self.source_hashes()

    def source_hashes(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.glob('*.sqlite3')}

    def test_config_no_shell_and_absolute_paths(self):
        c = client.server_config(*self.args)
        self.assertEqual(c['command'],str(self.exe))
        self.assertEqual(c['args'][0],'mcp')
        self.assertEqual(c['args'][2],str(self.root))
        self.assertEqual(client.server_config(str(self.exe),str(self.root),'A ; B','fixture',T)['args'][4],'A ; B')
        with self.assertRaises(ValueError): client.server_config('aco',*self.args[1:])

    def test_installed_workflow_and_isolation(self):
        reports = client.run(*self.args,['goal','claim','secret','absent'])
        self.assertEqual(set(reports),client.TOOLS)
        lookup = reports['lookup']
        self.assertEqual({e['id'] for e in lookup['entries']},{'o1','f1','p1'})
        self.assertEqual({s['key']:s['status'] for s in lookup['statuses']},
                         dict(goal='available',claim='available',secret='missing',absent='missing'))
        self.assertEqual(self.source_hashes(),self.hashes)

    def test_missing_project_and_key_limits(self):
        with self.assertRaises(ValueError): client.run(*self.args[:2],'missing',*self.args[3:],['goal'])
        self.assertEqual(self.source_hashes(),self.hashes)
        for keys in ([],['x','x'],['x'*17000],['x'+str(i) for i in range(33)]):
            with patch.object(client.subprocess,'run',side_effect=AssertionError('unexpected launch')):
                with self.assertRaises(ValueError): client.run(*self.args,keys)

    def raw(self):
        c=client.server_config(*self.args)
        data=''.join(json.dumps(f)+'\n' for f in client.frames(['goal'])).encode()
        env=dict(os.environ); env.pop('PYTHONPATH',None); env.pop('PYTHONHOME',None)
        result=subprocess.run([c['command'],*c['args']],input=data,capture_output=True,cwd=self.root,env=env,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        return [json.loads(x) for x in result.stdout.splitlines()]

    def test_mixed_pins_and_authorization_refused(self):
        for key,value in [('checkpoint','foreign'),('project','B'),('action_authorized',True),('truth_verified',True)]:
            replies=self.raw(); item=replies[3]['result']['content'][0]
            body=json.loads(item['text']); body[key]=value; item['text']=json.dumps(body)
            with self.assertRaises(ValueError): client.checked_replies('\n'.join(map(json.dumps,replies)).encode(),'A',T)

    def test_incomplete_protocol_and_errors_refused(self):
        replies=self.raw()
        for candidate in (replies[:-1],replies[::-1], [dict(replies[0],result={'protocolVersion':'wrong'})]+replies[1:]):
            with self.assertRaises(ValueError): client.checked_replies('\n'.join(map(json.dumps,candidate)).encode(),'A',T)
        replies[3]['result']['isError']=True
        with self.assertRaises(ValueError): client.checked_replies('\n'.join(map(json.dumps,replies)).encode(),'A',T)
