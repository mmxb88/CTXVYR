import hashlib
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests.local_model import LocalBackend, LocalSpec


class LocalModelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'fixture.gguf'
        self.path.write_bytes(b'GGUFfixture-not-model')
        self.spec = LocalSpec('fixture',hashlib.sha256(self.path.read_bytes()).hexdigest(),
                              'fixture-version',1000,128,16,1,42,1000,100)
        self.messages = [{'role':'system','content':'rules'},{'role':'user','content':'question'}]
        self.loaded = []; self.count = 40; self.finish = 'stop'; self.reported = 40; self.text = '{}'
        owner = self
        class Fake:
            def __init__(self, **kw): self.kw=kw; self.closed=False; self.calls=[]; owner.loaded.append(self)
            def n_ctx(self): return self.kw['n_ctx']
            def tokenize(self,raw,**kw): self.tokenized=(raw,kw); return [1]*owner.count
            def create_completion(self,**kw):
                self.calls.append(kw)
                return dict(choices=[dict(finish_reason=owner.finish,text=owner.text)],
                            usage=dict(prompt_tokens=owner.reported))
            def close(self): self.closed=True
        self.runtime = SimpleNamespace(__version__='fixture-version',Llama=Fake)
        p=patch('tests.local_model.importlib.import_module',return_value=self.runtime)
        self.importer=p.start(); self.addCleanup(p.stop)

    def backend(self, **kw): return LocalBackend(self.path,replace(self.spec,**kw))

    def test_admission_and_provenance(self):
        b=self.backend(); p=b.provenance()
        self.assertEqual(p['artifact_sha256'],self.spec.sha256)
        self.assertEqual(p['settings']['runtime_version'],'fixture-version')
        self.assertEqual(p['settings']['n_gpu_layers'],0)
        self.assertEqual(self.loaded,[])
        for kw in (dict(sha256='0'*64),dict(weight_bytes=4),dict(runtime_version='wrong')):
            with self.assertRaises(ValueError): self.backend(**kw)
        self.path.write_bytes(b'NOTGfixture')
        with self.assertRaises(ValueError): self.backend()

    def test_fresh_model_and_exact_tokens(self):
        b=self.backend(); self.assertEqual(b(self.messages),b'{}'); self.assertEqual(b(self.messages),b'{}')
        self.assertEqual(len(self.loaded),2)
        for m in self.loaded:
            self.assertTrue(m.closed); self.assertEqual(m.kw['n_gpu_layers'],0)
            self.assertEqual(m.calls[0]['prompt'],[1]*40)
            self.assertEqual(m.calls[0]['max_tokens'],16); self.assertEqual(m.calls[0]['seed'],42)
            self.assertFalse(m.tokenized[1]['special'])

    def test_preflight_and_no_truncation(self):
        b=self.backend(); self.count=112; self.reported=112
        self.assertEqual(b.preflight(self.messages),dict(prompt_tokens=112,fits=True))
        self.assertEqual(b(self.messages),b'{}')
        self.count=113
        self.assertFalse(b.preflight(self.messages)['fits'])
        with self.assertRaises(ValueError): b(self.messages)
        self.assertEqual(self.loaded[-1].calls,[]); self.assertTrue(self.loaded[-1].closed)

    def test_changed_artifact_fails_before_load(self):
        b=self.backend(); self.path.write_bytes(b'GGUFchanged')
        with self.assertRaises(ValueError): b(self.messages)
        self.assertEqual(self.loaded,[])

    def test_reject_nonfinal_accounting_and_oversized(self):
        b=self.backend(); self.finish='length'
        with self.assertRaises(ValueError): b(self.messages)
        self.finish='stop'; self.reported=41
        with self.assertRaises(ValueError): b(self.messages)
        self.reported=40; self.text='a'*101
        with self.assertRaises(ValueError): b(self.messages)
        self.assertTrue(all(m.closed for m in self.loaded))

    def test_invalid_limits_and_request(self):
        for kw in (dict(threads=True),dict(output_tokens=128),dict(seed=-1),dict(response_bytes=10001)):
            with self.assertRaises(ValueError): self.backend(**kw)
        b=self.backend(request_bytes=1)
        with self.assertRaises(ValueError): b(self.messages)
        with self.assertRaises(ValueError): b([{'role':'assistant','content':'x'}])
        self.assertEqual(self.loaded,[])
