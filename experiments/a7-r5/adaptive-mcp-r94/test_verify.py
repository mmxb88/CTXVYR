import hashlib, pathlib, tempfile, unittest, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'extracted'))
from verify_kit import verify
class Verify(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.r=pathlib.Path(t.name)
        self.f=self.r/'test.txt';self.f.write_bytes(b'good');self.m=self.r/'SHA256SUMS.txt';self.line=hashlib.sha256(b'good').hexdigest()+'  test.txt\n';self.m.write_text(self.line)
    def test_valid(self):self.assertEqual(verify(self.r),1)
    def test_changed(self):
        self.f.write_bytes(b'bad');self.reject()
    def test_missing(self):
        self.f.unlink();self.reject()
    def test_extra(self):
        (self.r/'extra').touch();self.reject()
    def test_duplicate(self):
        self.m.write_text(self.line*2);self.reject()
    def test_traversal(self):
        self.m.write_text(self.line.replace('test.txt','../test.txt'));self.reject()
    def test_absolute(self):
        self.m.write_text(self.line.replace('test.txt','/test.txt'));self.reject()
    def test_symlink(self):
        self.f.unlink();self.f.symlink_to(self.m);self.reject()
    def test_empty(self):
        self.m.write_text('');self.reject()
    def test_invalid_digest(self):
        self.m.write_text('x'*64+'  test.txt\n');self.reject()
    def reject(self):
        with self.assertRaises(ValueError):verify(self.r)
if __name__=='__main__':unittest.main()
