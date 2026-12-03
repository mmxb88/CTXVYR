import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from aco.config import MAX_CONFIG_BYTES, load
from aco.journal import Journal, canonical
from tests.test_journal import T, event


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = os.environ['ACO_INSTALLED_CLI']
        self.source = self.root/'journal with spaces'
        self.data = dict(schema='aco-local-v1',root=str(self.source),project='A',source_epoch='fixture',as_of=T)
        self.path = self.root/'session.json'
        self.flags = ['--root',str(self.source),'--project','A','--source-epoch','fixture','--as-of',T]
        with Journal(self.source,'A') as j:
            j.commit('base',[event('o1','goal','objective')])

    def invoke(self, args, raw=b''):
        env = dict(os.environ); env.pop('PYTHONPATH',None)
        return subprocess.run([self.exe,*args],input=raw,capture_output=True,cwd=self.root,env=env,timeout=10)

    def save(self, **kw):
        self.path.write_text(canonical(self.data | kw),encoding='ascii')

    def test_generation_and_installed_version(self):
        self.assertEqual(self.invoke(['--version']).stdout,b'aco 0.1.0a4\n')
        r = self.invoke(['config',*self.flags]); self.assertEqual(r.returncode,0,r.stderr)
        self.path.write_bytes(r.stdout); self.assertEqual(load(self.path),self.data)
        before = set(self.root.iterdir())
        r = self.invoke(['config',*self.flags,'--root','relative'])
        self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,b'')
        self.assertEqual(set(self.root.iterdir()),before)

    def test_same_mcp_replies_and_unchanged_source(self):
        self.save(); db = next(self.source.glob('*.sqlite3')); before = db.read_bytes()
        frames = [dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1'))),dict(jsonrpc='2.0',method='notifications/initialized'),dict(jsonrpc='2.0',id=2,method='tools/call',params=dict(name='lookup',arguments=dict(keys=['goal'])))]
        raw = ''.join(canonical(f)+'\n' for f in frames).encode()
        a = self.invoke(['mcp',*self.flags],raw); b = self.invoke(['mcp','--config',str(self.path)],raw)
        self.assertEqual((a.returncode,b.returncode),(0,0)); self.assertEqual(a.stdout,b.stdout)
        self.assertFalse(json.loads(b.stdout.splitlines()[-1])['result']['isError'])
        self.assertEqual(db.read_bytes(),before)

    def test_refuse_mixed_missing_and_nonexistent_project(self):
        self.save(project='B'); before = set(self.source.iterdir())
        for args in (['mcp','--config',str(self.path),'--project','A'],['mcp','--project','A'],['mcp','--config',str(self.path)]):
            r=self.invoke(args); self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,b'')
        self.assertEqual(set(self.source.iterdir()),before)

    def test_refuse_invalid_configurations(self):
        for changes in ({'schema':'wrong'},{'project':True},{'root':'relative'},{'as_of':'bad'},{'extra':1},{'source_epoch':' '},{'project':'\x00'}):
            self.save(**changes)
            with self.assertRaises(ValueError): load(self.path)
        for raw in (b'{',b'{"schema":1,"schema":2}',b'\xff',b'x'*(MAX_CONFIG_BYTES+1)):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError): load(self.path)
        self.path.unlink()
        with self.assertRaises(ValueError): load(self.path)
