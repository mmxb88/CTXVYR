import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from aco.journal import Journal, canonical
from release import bundle


class DistributionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.artifacts = Path(os.environ['ACO_RELEASE_ARTIFACTS'])
        self.archive = self.root/'release.zip'
        bundle.build(self.artifacts, self.archive)
        self.extracted = self.root/'extracted'; self.extracted.mkdir()
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), bundle.NAMES | {bundle.MANIFEST})
            self.assertEqual(len(z.namelist()), len(set(z.namelist())))
            z.extractall(self.extracted)

    def test_reproducible_archive_and_manifest(self):
        second = self.root/'second.zip'; bundle.build(self.artifacts, second)
        self.assertEqual(self.archive.read_bytes(), second.read_bytes())
        self.assertEqual(bundle.verify(self.extracted), bundle.sha((self.extracted/bundle.MANIFEST).read_bytes()))
        self.assertEqual(len(json.loads((self.extracted/bundle.MANIFEST).read_bytes())['files']), 7)

    def test_tamper_and_missing(self):
        p = self.extracted/'GUIDE.md'; raw = p.read_bytes()
        p.write_bytes(raw+b'x')
        with self.assertRaises(ValueError): bundle.verify(self.extracted)
        p.unlink()
        with self.assertRaises(ValueError): bundle.verify(self.extracted)

    def test_unexpected_and_symlink(self):
        p = self.extracted/'extra'; p.touch()
        with self.assertRaises(ValueError): bundle.verify(self.extracted)
        p.unlink(); p = self.extracted/'GUIDE.md'; p.unlink(); p.symlink_to(self.extracted/'QUALIFICATION.md')
        with self.assertRaises(ValueError): bundle.verify(self.extracted)

    def test_rewritten_manifest_cannot_admit_changed_wheel(self):
        files = {k: (self.extracted/k).read_bytes() for k in bundle.NAMES}
        name = next(k for k in files if k.endswith('a2-py3-none-any.whl'))
        files[name] += b'x'; (self.extracted/name).write_bytes(files[name])
        m = json.loads((self.extracted/bundle.MANIFEST).read_bytes())
        m['files'][name] = dict(bytes=len(files[name]), sha256=bundle.sha(files[name]))
        (self.extracted/bundle.MANIFEST).write_text(json.dumps(m, sort_keys=True, indent=2)+'\n')
        with self.assertRaises(ValueError): bundle.verify(self.extracted)

    def test_installed_versions_and_readonly_rollback(self):
        bundle.verify(self.extracted)
        source = self.root/'journal'; at = '2026-01-01T00:00:00.000000Z'
        with Journal(source, 'demo') as j:
            j.commit('start', [dict(id='o1', key='goal', kind='objective', value='keep', version=1,
                at=at, source='fixture', supersedes=None, expires=None, evidence=[])])
        db = next(source.glob('*.sqlite3')); before = hashlib.sha256(db.read_bytes()).hexdigest()
        flags = ['--root',str(source),'--project','demo','--source-epoch','fixture','--as-of',at]
        frames = [dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1'))),dict(jsonrpc='2.0',method='notifications/initialized'),dict(jsonrpc='2.0',id=2,method='tools/call',params=dict(name='lookup',arguments=dict(keys=['goal'])))]
        raw = ''.join(canonical(f)+'\n' for f in frames).encode()
        outputs = []
        for version in ('a1','a2','a1'):
            exe = Path(os.environ['ACO_RELEASE_'+version.upper()+'_CLI'])
            env = dict(os.environ); env.pop('PYTHONPATH',None)
            def invoke(args, data=b''):
                result = subprocess.run([str(exe),*args],input=data,capture_output=True,cwd=self.root,env=env,timeout=10)
                self.assertEqual(result.returncode,0,result.stderr)
                return result.stdout
            self.assertEqual(invoke(['--version']), ('aco 0.1.0'+version+'\n').encode())
            args = ['mcp',*flags]
            if version == 'a2':
                config = self.root/'session.json'; config.write_bytes(invoke(['config',*flags]))
                args = ['mcp','--config',str(config)]
            out = invoke(args,raw); result = json.loads(out.splitlines()[-1])['result']
            self.assertFalse(result['isError']); self.assertEqual(json.loads(result['content'][0]['text'])['entries'][0]['id'],'o1')
            outputs.append(out)
            self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(),before)
        self.assertEqual(outputs[0],outputs[1]); self.assertEqual(outputs[1],outputs[2])
