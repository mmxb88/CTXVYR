import json, os, pathlib, subprocess, sys, time, unittest
from test_protocol_cancel import INIT, call, cancel, frame, PING
from aco.mcp_stdio import WireCaps
from ctxvyr_local_mcp.protocol_cancel import CancelStdio

O=pathlib.Path(__file__).resolve().parent
class Boundaries(unittest.TestCase):
    def wire(self, data):
        p=subprocess.run([sys.executable,'-B',str(O/'test_host.py')],input=data,capture_output=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr)
        return [json.loads(x) for x in p.stdout.splitlines()]
    def test_final_slot_active_refused(self):
        r=self.wire(INIT+b''.join(frame(i,'ping') for i in range(10,39))+call(2))
        self.assertEqual(len(r),30);self.assertNotIn(2,[x['id'] for x in r])
    def test_cancellation_after_cap_refused(self):
        r=self.wire(INIT+call(2)+b''.join(frame(i,'ping') for i in range(10,39))+cancel(2))
        self.assertEqual([x['id'] for x in r],[1])
    def test_below_cap(self):
        r=self.wire(INIT+b''.join(frame(i,'ping') for i in range(10,38))+call(2))
        self.assertEqual(r[-1]['id'],2)
    def test_completed_cancellation_ignored(self):
        with subprocess.Popen([sys.executable,'-B',str(O/'test_host.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0) as p:
            p.stdin.write(INIT+call(2));p.stdin.flush()
            import select
            for ident in (1,2):
                self.assertTrue(select.select([p.stdout],[],[],5)[0])
                self.assertEqual(json.loads(p.stdout.readline())['id'],ident)
            out,err=p.communicate(cancel(2)+call(3)+PING,timeout=5)
            self.assertEqual(p.returncode,0,err)
            self.assertEqual([json.loads(x)['id'] for x in out.splitlines()],[3,9])
    def full_pipe(self):
        r,w=os.pipe(); self.addCleanup(os.close,r)
        f=os.fdopen(w,'wb',buffering=0);self.addCleanup(f.close)
        os.set_blocking(w,False)
        while True:
            try:os.write(w,b'x'*4096)
            except BlockingIOError:break
        os.set_blocking(w,True)
        return r,f
    def test_write_timeout(self):
        r,f=self.full_pipe();s=CancelStdio(lambda k:None,WireCaps(8192,8192,32));s.write_timeout=.1
        t=time.monotonic();self.assertFalse(s._send(f,b'hello\n'));self.assertLess(time.monotonic()-t,1);self.assertTrue(os.get_blocking(f.fileno()))
    def test_cancel_while_waiting(self):
        r,f=self.full_pipe();s=CancelStdio(lambda k:None,WireCaps(8192,8192,32));s.active=2
        ir,iw=os.pipe();self.addCleanup(os.close,ir);self.addCleanup(os.close,iw)
        import select
        from ctxvyr_adaptive_mcp import PeerWatch
        s.fd=ir;s.peer=PeerWatch(f.fileno());s.poller=select.poll();s.poller.register(ir,select.POLLIN)
        pid=os.fork()
        if pid==0:
            time.sleep(.08);os.write(iw,cancel(2));os._exit(0)
        try:
            t=time.monotonic();self.assertTrue(s._send(f,b'hello\n'));self.assertTrue(s.cancelled);self.assertLess(time.monotonic()-t,.8)
        finally:os.waitpid(pid,0)
        os.set_blocking(r,False);contents=b''
        while True:
            try:contents+=os.read(r,8192)
            except BlockingIOError:break
        self.assertNotIn(b'hello',contents)
    def test_partial_frame_timeout(self):
        import fcntl
        r,w=os.pipe();self.addCleanup(os.close,r)
        with os.fdopen(w,'wb',buffering=0) as f:
            fcntl.fcntl(w,fcntl.F_SETPIPE_SZ,4096)
            s=CancelStdio(lambda k:None,WireCaps(8192,8192,32));s.write_timeout=.1
            self.assertFalse(s._send(f,b'x'*8191+b'\n'));self.assertEqual(os.read(r,8192),b'x'*4096)
    def test_write_normal(self):
        r,w=os.pipe();self.addCleanup(os.close,r)
        with os.fdopen(w,'wb',buffering=0) as f:
            s=CancelStdio(lambda k:None,WireCaps(8192,8192,32));self.assertTrue(s._send(f,b'hello\n'));self.assertEqual(os.read(r,99),b'hello\n');self.assertTrue(os.get_blocking(w))

if __name__=='__main__':unittest.main()
