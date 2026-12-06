import copy,os,socket,tempfile,unittest
from pathlib import Path
from peer_route import capture,connect,seal,verify,boot,start
class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(dir='/tmp');self.addCleanup(self.t.cleanup);self.d=Path(self.t.name);self.d.chmod(0o700);self.path=self.d/'mcp.sock';self.s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.addCleanup(self.s.close);self.s.bind(str(self.path));self.path.chmod(0o600);self.s.listen(16);self.pin=capture(self.d,os.getpid(),'1'*64);self.key=b'k'*32
    def test_valid_peer(self):
        with connect(self.pin) as c:
            s,_=self.s.accept()
            with s:c.sendall(b'proof');self.assertEqual(s.recv(5),b'proof')
    def refused(self,**changes):
        with self.assertRaises((ValueError,OSError)):connect(self.pin|changes)
    def test_pid(self):self.refused(pid=os.getpid()+1)
    def test_start(self):self.refused(start=self.pin['start']+1)
    def test_boot(self):self.refused(boot='wrong')
    def test_uid(self):self.refused(uid=os.geteuid()+1)
    def test_inode(self):self.refused(ino=self.pin['ino']+1)
    def test_socket_permissions(self):self.path.chmod(0o666);self.refused()
    def test_directory_permissions(self):self.d.chmod(0o755);self.refused()
    def test_replaced_socket(self):
        self.path.rename(self.d/'original.sock');replacement=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.addCleanup(replacement.close);replacement.bind(str(self.path));self.path.chmod(0o600);replacement.listen(1);self.refused()
    def test_valid_manifest(self):self.assertEqual(verify(self.key,seal(self.key,{'/a':self.pin})),{'/a':self.pin})
    def test_tampered_manifest(self):
        e=seal(self.key,{'/a':self.pin});e=copy.deepcopy(e);e['body']['/a']['pid']+=1
        with self.assertRaises(ValueError):verify(self.key,e)
    def test_wrong_key(self):
        with self.assertRaises(ValueError):verify(b'x'*32,seal(self.key,{'/a':self.pin}))
    def test_duplicate(self):
        with self.assertRaises(ValueError):verify(self.key,seal(self.key,{'/a':self.pin,'/b':self.pin}))
    def test_invalid_field(self):
        with self.assertRaises(ValueError):verify(self.key,seal(self.key,{'/a':self.pin|{'pid':True}}))
