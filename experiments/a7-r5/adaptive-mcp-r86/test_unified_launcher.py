import json, pathlib, tempfile, unittest, sys
from unittest.mock import patch
from unified_launcher import config, dispatch

class Tests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root = pathlib.Path(t.name); self.p = self.root/'config.json'
        self.c = dict(root=str(self.root), project='alpha', as_of='2026-02-10T00:00:00.000000Z')
    def load(self, **kw):
        self.p.write_text(json.dumps(self.c | kw)); return config(self.p)
    def test_default(self): self.assertEqual(self.load()[0], 'direct')
    def test_auto(self): self.assertEqual(self.load(mode='auto')[0], 'direct')
    def test_direct(self): self.assertEqual(self.load(mode='direct')[0], 'direct')
    def test_ai_requires_paths(self):
        with self.assertRaises(ValueError): self.load(mode='ai')
    def test_ai_valid(self):
        model=self.root/'model'; model.touch()
        self.assertEqual(self.load(mode='ai',runtime=str(self.root),model=str(model))[0], 'ai')
    def test_auto_rejects_ai_fields(self):
        with self.assertRaises(ValueError): self.load(mode='auto',model='x')
    def test_invalid_modes(self):
        for m in ('reasoning','AI','',True,None):
            with self.assertRaises(ValueError): self.load(mode=m)
    def test_unknown_field(self):
        with self.assertRaises(ValueError): self.load(action='write')
    def test_invalid_date_project(self):
        for kw in ({'as_of':'2026-02-30T00:00:00.000000Z'},{'project':'../beta'}):
            with self.assertRaises(ValueError): self.load(**kw)
    def test_relative_root(self):
        with self.assertRaises(ValueError): self.load(root='.')
    def test_duplicate(self):
        self.p.write_text('{"mode":"auto","mode":"ai"}')
        with self.assertRaises(ValueError): config(self.p)
    def test_oversize(self):
        self.p.write_bytes(b' '*8193)
        with self.assertRaises(ValueError): config(self.p)
    def test_direct_only(self):
        with patch('direct_launcher.serve') as d, patch('launcher.serve') as a:
            dispatch('direct',self.c); d.assert_called_once_with(self.c); a.assert_not_called()
    def test_ai_only(self):
        with patch('direct_launcher.serve') as d, patch('launcher.serve') as a:
            dispatch('ai',self.c); a.assert_called_once_with(self.c); d.assert_not_called()
    def test_failure_no_fallback(self):
        with patch('direct_launcher.serve',side_effect=RuntimeError('private')) as d, patch('launcher.serve') as a:
            with self.assertRaises(RuntimeError): dispatch('direct',self.c)
            a.assert_not_called()
        with patch('launcher.serve',side_effect=RuntimeError('private')) as a, patch('direct_launcher.serve') as d:
            with self.assertRaises(RuntimeError): dispatch('ai',self.c)
            d.assert_not_called()
    def test_invalid_dispatch(self):
        with self.assertRaises(ValueError): dispatch('auto',self.c)

if __name__=='__main__': unittest.main()
