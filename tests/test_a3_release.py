"""Installed a3 fix, valid-wire parity, and pinned a2 rollback."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from aco.journal import Journal, canonical
from tests.test_journal import T, event


class A3ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        with Journal(self.root, 'A') as j:
            j.commit('base', [event('o1','goal','objective','keep')])
        self.db = next(self.root.glob('*.sqlite3'))
        self.before = self.db.read_bytes()
        self.flags = ['mcp','--root',str(self.root),'--project','A','--source-epoch','fixture','--as-of',T]
        self.init = dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='release',version='1')))
        self.ready = dict(jsonrpc='2.0',method='notifications/initialized')
        self.lookup = dict(jsonrpc='2.0',id=2,method='tools/call',params=dict(name='lookup',arguments=dict(keys=['goal'])))

    def invoke(self, env_key, raw):
        env = dict(os.environ); env.pop('PYTHONPATH',None); env.pop('PYTHONHOME',None)
        r = subprocess.run([os.environ[env_key],*self.flags],input=raw,capture_output=True,cwd=self.root,env=env,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr); self.assertEqual(r.stderr,b'')
        self.assertEqual(self.db.read_bytes(),self.before)
        return r.stdout

    def test_valid_wire_and_rollback(self):
        raw = ''.join(canonical(f)+'\n' for f in (self.init,self.ready,self.lookup)).encode()
        a2 = self.invoke('ACO_RELEASE_A2_CLI',raw)
        a3 = self.invoke('ACO_INSTALLED_CLI',raw)
        self.assertEqual(a2,a3); self.assertEqual(self.invoke('ACO_RELEASE_A2_CLI',raw),a2)
        self.assertEqual(json.loads(json.loads(a3.splitlines()[-1])['result']['content'][0]['text'])['entries'][0]['id'],'o1')

    def test_installed_hardening(self):
        raw = b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"_meta":{"x":1e999}}}\n{"jsonrpc":"2.0","id":2,"method":"ping","result":{}}\n{"jsonrpc":"2.0","id":3,"method":"ping"}\n'
        a3 = [json.loads(x) for x in self.invoke('ACO_INSTALLED_CLI',raw).splitlines()]
        a2 = [json.loads(x) for x in self.invoke('ACO_RELEASE_A2_CLI',raw).splitlines()]
        self.assertEqual([x['error']['code'] for x in a3[:2]],[-32700,-32600]); self.assertEqual(a3[2]['result'],{})
        self.assertTrue(all(x['result']=={} for x in a2))

    def test_pinned_module_delta(self):
        with zipfile.ZipFile(os.environ['ACO_WHEEL']) as a3, zipfile.ZipFile(os.environ['ACO_RELEASE_A2_WHEEL']) as a2:
            names = {n for n in a3.namelist() if n.startswith('aco/') and n.endswith('.py')}
            self.assertEqual(len(names),38)
            self.assertEqual(names,{n for n in a2.namelist() if n.startswith('aco/') and n.endswith('.py')})
            self.assertEqual({n for n in names if a3.read(n)!=a2.read(n)},{'aco/mcp_stdio.py'})
            for name in names:
                self.assertEqual(a3.read(name),Path(name).read_bytes())
            raw=a3.read('aco/mcp_stdio.py')
            self.assertEqual(hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),'60e7e8901c26a6d1c2fdcb17d221ed97bf3b7d89')
