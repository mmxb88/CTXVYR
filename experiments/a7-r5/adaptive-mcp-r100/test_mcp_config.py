import json, pathlib, tempfile, unittest
from segmented_mcp import config
from test_segmented import NOW

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=pathlib.Path(t.name); self.p=self.root/'config.json'
        self.c=dict(root=str(self.root),project='alpha',as_of=NOW,manifest_sha256='0'*64)
    def load(self, **kw):
        self.p.write_text(json.dumps(self.c|kw)); return config(self.p)
    def test_valid(self): self.assertEqual(self.load()['root'],self.root)
    def test_wrong_pin(self):
        with self.assertRaises(ValueError): self.load(manifest_sha256='x'*64)
    def test_wrong_project(self):
        with self.assertRaises(ValueError): self.load(project='../beta')
    def test_date(self):
        with self.assertRaises(ValueError): self.load(as_of='2026-02-30T00:00:00.000000Z')
    def test_relative(self):
        with self.assertRaises(ValueError): self.load(root='.')
    def test_extra(self):
        with self.assertRaises(ValueError): self.load(mode='ai')
    def test_duplicate(self):
        self.p.write_text('{"root":"a","root":"b"}')
        with self.assertRaises(ValueError): config(self.p)
    def test_oversize(self):
        self.p.write_bytes(b' '*8193)
        with self.assertRaises(ValueError): config(self.p)
if __name__=='__main__': unittest.main()
