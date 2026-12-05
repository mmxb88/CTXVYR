import io, unittest
from aco.mcp_stdio import WireCaps
from ctxvyr_adaptive_mcp.transport import DisconnectSafeStdio

class BrokenWriter:
    def __init__(self, on_flush=False): self.calls=0; self.on_flush=on_flush
    def write(self,data):
        self.calls+=1
        if not self.on_flush: raise BrokenPipeError('peer gone')
        return len(data)
    def flush(self): raise BrokenPipeError('peer gone')

class Tests(unittest.TestCase):
    def server(self): return DisconnectSafeStdio(lambda keys:None, WireCaps(8192,8192,8))
    def test_write_disconnect(self):
        s=self.server(); w=BrokenWriter(); s.serve(io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'*2),w)
        self.assertEqual((s.phase,w.calls),('closed',1))
    def test_flush_disconnect(self):
        s=self.server(); w=BrokenWriter(True); s.serve(io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'*2),w)
        self.assertEqual((s.phase,w.calls),('closed',1))
    def test_eof(self):
        s=self.server(); w=io.BytesIO(); s.serve(io.BytesIO(b''),w); self.assertEqual((s.phase,w.getvalue()),('closed',b''))
    def test_other_io_error_not_swallowed(self):
        class Writer:
            def write(self,data): raise OSError('other error')
        s=self.server()
        with self.assertRaisesRegex(OSError,'other error'): s.serve(io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'),Writer())
        self.assertEqual(s.phase,'closed')
