"""L15-C1: exercise the installed wheel in a fresh local environment."""
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from aco.journal import Journal, canonical
from tests.test_journal import T, event


class PackagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = Path(os.environ['ACO_INSTALLED_CLI']).resolve()
        self.wheel = Path(os.environ['ACO_WHEEL']).resolve()
        with Journal(self.root, 'A') as j:
            j.commit('base', [event('o1','goal','objective','keep evidence')])
        self.db = next(self.root.glob('*.sqlite3'))
        self.args = ['mcp','--root',str(self.root),'--project','A',
                     '--source-epoch','fixture','--as-of',T]

    def invoke(self, args, messages=b''):
        env = dict(os.environ); env.pop('PYTHONPATH',None)
        return subprocess.run([str(self.exe),*args], input=messages,
            capture_output=True, cwd=self.root, env=env, timeout=10)

    def exchange(self, calls):
        frames = [dict(jsonrpc='2.0',id=1,method='initialize',params=dict(
            protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1'))),
            dict(jsonrpc='2.0',method='notifications/initialized')]+calls
        r = self.invoke(self.args, ''.join(canonical(f)+'\n' for f in frames).encode())
        self.assertEqual(r.returncode,0,r.stderr); self.assertEqual(r.stderr,b'')
        return [json.loads(line) for line in r.stdout.splitlines()]

    def test_wheel_contents(self):
        with zipfile.ZipFile(self.wheel) as z:
            names = z.namelist()
            self.assertIn('aco/cli.py',names)
            self.assertIn('aco/journal.py',names)
            self.assertFalse(any(n.startswith(('tests/','benchmarks/','docs/')) for n in names))
            meta = z.read(next(n for n in names if n.endswith('/METADATA'))).decode()
            self.assertIn('Version: 0.1.0a5',meta)
            self.assertNotIn('Requires-Dist:',meta)

    def test_installed_version_and_help(self):
        r = self.invoke(['--version']); self.assertEqual(r.returncode,0)
        self.assertEqual(r.stdout,b'aco 0.1.0a5\n')
        r = self.invoke(['mcp','--help']); self.assertEqual(r.returncode,0)
        self.assertIn(b'--source-epoch',r.stdout)

    def test_installed_mcp_tools(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        calls = [dict(jsonrpc='2.0',id=2,method='tools/list')]
        for i,(name,args) in enumerate([('describe',{}),('lookup',{'keys':['goal']}),('audit',{}),('inspect',{})],3):
            calls.append(dict(jsonrpc='2.0',id=i,method='tools/call',params=dict(name=name,arguments=args)))
        replies = self.exchange(calls)
        self.assertEqual(replies[0]['result']['protocolVersion'],'2025-06-18')
        self.assertEqual([t['name'] for t in replies[1]['result']['tools']],['describe','lookup','audit','inspect'])
        for reply in replies[2:]:
            result=reply['result']; self.assertFalse(result['isError'],result)
            data=json.loads(result['content'][0]['text'])
            self.assertEqual(data['project'],'A'); self.assertFalse(data['action_authorized'])
        self.assertEqual(json.loads(replies[3]['result']['content'][0]['text'])['entries'][0]['id'],'o1')
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(),before)

    def test_missing_project_never_created(self):
        args=list(self.args); args[args.index('A')]='B'
        before=set(self.root.iterdir()); r=self.invoke(args)
        self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,b'')
        self.assertEqual(set(self.root.iterdir()),before)

    def test_readonly_connection_rejects_write(self):
        with Journal.open_readonly(self.root,'A') as j:
            self.assertEqual(j.recover(as_of=T)['current'][0]['id'],'o1')
            with self.assertRaises(sqlite3.OperationalError): j.commit('bad',[event('h1','claim')])
            self.assertFalse(j._db.in_transaction)
        with Journal(self.root,'A') as j:
            self.assertEqual(len(j.recover(as_of=T)['history']),1)

    def test_invalid_timestamp_and_foreign_identity(self):
        args=list(self.args); args[-1]='not-time'
        r=self.invoke(args); self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,b'')
        with sqlite3.connect(self.db) as db: db.execute("UPDATE meta SET project='B'")
        r=self.invoke(self.args); self.assertEqual(r.returncode,2); self.assertEqual(r.stdout,b'')
