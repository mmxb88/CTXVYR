"""L16-C: installed-wheel portable smoke tests; native OS must be recorded."""
import ast
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import Mock, patch

import aco
from aco.config import checked, load
from aco.journal import Journal, canonical
from aco.chunked import SliceCaps, ChunkedProjection
from aco import pressure

AT = '2026-01-01T00:00:00.000000Z'
WHEEL_SHA = '204cb858d55d8fe374efeb7b681c0ea181885568ee40402a4923bad1a340cf6b'
PROJECT = 'Projet É中'
KEY = 'objectif:été'
VALUE = 'Conserver les preuves — 中文'


def frames():
    return [dict(jsonrpc='2.0',id=1,method='initialize',params=dict(
        protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='portable',version='1'))),
        dict(jsonrpc='2.0',method='notifications/initialized'),
        dict(jsonrpc='2.0',id=2,method='tools/list')]+[
        dict(jsonrpc='2.0',id=i,method='tools/call',params=dict(name=name,arguments=args))
        for i,(name,args) in enumerate((('describe',{}),('lookup',{'keys':[KEY]}),
                                       ('audit',{}),('inspect',{})),3)]


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base/'journal été # % 中文'
        self.config = self.base/'session été.json'
        self.fields = dict(root=str(self.root),project=PROJECT,source_epoch='essai-1',as_of=AT)
        self.flags = [x for k,v in self.fields.items() for x in ('--'+k.replace('_','-'),v)]
        self.event = dict(id='o1',key=KEY,kind='objective',value=VALUE,version=1,
                          at=AT,source='fixture',supersedes=None,expires=None,evidence=[])
        with Journal(self.root,PROJECT) as j: j.commit('base',[self.event])
        self.db = next(self.root.glob('*.sqlite3'))

    def invoke(self,args,raw=b''):
        env = dict(os.environ); env.pop('PYTHONPATH',None); env.pop('PYTHONHOME',None)
        env['PYTHONIOENCODING']='ascii'
        return subprocess.run([sys.executable,'-B','-m','aco.cli',*args],input=raw,
                              capture_output=True,cwd=self.base,env=env,timeout=10)

    def test_installed_wheel_source_and_python310_grammar(self):
        wheel=Path(os.environ['ACO_WHEEL'])
        self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(),WHEEL_SHA)
        installed=Path(aco.__file__).resolve().parent
        with zipfile.ZipFile(wheel) as z:
            modules=[n for n in z.namelist() if n.startswith('aco/') and n.endswith('.py')]
            self.assertEqual(len(modules),38)
            self.assertEqual({n.removeprefix('aco/') for n in modules},
                             {p.name for p in installed.glob('*.py')})
            for n in modules:
                raw=z.read(n)
                ast.parse(raw.decode('utf-8'),filename=n,feature_version=(3,10))
                self.assertEqual(raw,(installed/Path(n).name).read_bytes())
            meta=z.read(next(n for n in z.namelist() if n.endswith('/WHEEL')))
            self.assertIn(b'Tag: py3-none-any',meta)
        print('L16-C installed modules',len(modules),'Python 3.10 grammar accepted',flush=True)

    def test_unicode_path_config_and_crlf_wire(self):
        before=self.db.read_bytes()
        r=self.invoke(['config',*self.flags]); self.assertEqual(r.returncode,0,r.stderr)
        self.config.write_bytes(r.stdout.rstrip(b'\r\n')+b'\r\n')
        self.assertEqual(load(self.config),dict(schema='aco-local-v1',**self.fields))
        outputs=[]
        for sep,args in ((b'\n',['mcp',*self.flags]),(b'\r\n',['mcp','--config',str(self.config)])):
            raw=sep.join(canonical(f).encode('ascii') for f in frames())+sep
            r=self.invoke(args,raw); self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(r.stderr,b''); rows=[json.loads(line) for line in r.stdout.splitlines()]
            self.assertEqual(len(rows),6)
            for row in rows[2:]:
                self.assertFalse(row['result']['isError'],row)
                data=json.loads(row['result']['content'][0]['text'])
                self.assertEqual(data['project'],PROJECT); self.assertFalse(data['action_authorized'])
            found=json.loads(rows[3]['result']['content'][0]['text'])['entries'][0]
            self.assertEqual(found['value'],VALUE); self.assertEqual(found['key'],KEY)
            outputs.append(rows)
        self.assertEqual(*outputs); self.assertEqual(self.db.read_bytes(),before)

    def test_readonly_uri_and_missing_project(self):
        before=self.db.read_bytes(); names=set(self.root.iterdir())
        with Journal.open_readonly(self.root,PROJECT) as j:
            self.assertEqual(j.recover(as_of=AT)['current'],[self.event])
            with self.assertRaises(sqlite3.OperationalError): j.commit('refused',[])
        with self.assertRaises(FileNotFoundError): Journal.open_readonly(self.root,'absent')
        self.assertEqual(set(self.root.iterdir()),names); self.assertEqual(self.db.read_bytes(),before)

    def test_windows_path_grammar_only(self):
        with patch('aco.config.Path',PureWindowsPath):
            for root in ('C:\\Users\\Été # %\\journal','\\\\server\\share\\journal'):
                self.assertEqual(checked(dict(schema='aco-local-v1',**(self.fields|{'root':root})))['root'],root)
            for root in ('C:journal','\\journal','journal'):
                with self.assertRaises(ValueError): checked(dict(schema='aco-local-v1',**(self.fields|{'root':root})))
        self.assertEqual(PureWindowsPath('C:/Été # %/db.sqlite').as_uri(),
                         'file:///C:/%C3%89t%C3%A9%20%23%20%25/db.sqlite')

    def test_sqlite_json_and_persistent_projection(self):
        before=self.db.read_bytes()
        with Journal.open_readonly(self.root,PROJECT) as j:
            self.assertEqual(j._db.execute('SELECT json_extract(?,?)',('{"a":1}','$.a')).fetchone(),(1,))
            p=ChunkedProjection(self.base/'projection été.sqlite')
            try:
                caps=SliceCaps(10,10000,100000,100,1000000)
                self.assertTrue(p.step(j,job='test',source_epoch='essai-1',as_of=AT,caps=caps)['complete'])
                self.assertEqual(p.completed_view(PROJECT,'test',max_entries=100,max_state_bytes=1000000)['current'],[self.event])
            finally: p.close()
        self.assertEqual(self.db.read_bytes(),before)

    def test_missing_linux_psi_suspends_optional_adaptation(self):
        engine=Mock(); caps=SliceCaps(5,1000,5000,100,20000)
        gate=pressure.PressureGate(pressure.PressurePolicy(100,300,800,2,20,5))
        with patch.object(pressure,'time',SimpleNamespace()):
            result=pressure.adaptive_step(engine,None,gate=gate,reader=lambda:pressure.sample_psi(self.base),
                clock=pressure.boot_ns,constrained_rows=2,constrained_bytes=2000,
                current_caps=caps,loop_caps=caps)
        self.assertEqual(result,dict(pressure='critical',suspended=True,result=None))
        engine.step.assert_not_called()


if __name__=='__main__':
    print('Platform',sys.platform,'Python',sys.version,'SQLite',sqlite3.sqlite_version,flush=True)
    unittest.main(verbosity=2)
