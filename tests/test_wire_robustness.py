import io
import unittest
from unittest.mock import patch

from aco.journal import Conflict
from aco.mcp_stdio import VERSION, WireCaps
from aco.sdk import CognitiveSession
from tests import test_mcp_stdio as fx


class WireRobustnessTests(unittest.TestCase):
    setUp = fx.MCPTests.setUp
    server = fx.MCPTests.server
    exchange = fx.MCPTests.exchange
    call = fx.MCPTests.call

    def test_version_fallback_and_valid_metadata(self):
        init = fx.request('initialize', dict(protocolVersion='2099-01-01',
            capabilities={}, clientInfo=dict(name='client', version='1')))
        rows = self.exchange(init, fx.request('notifications/initialized', {'_meta':{}}, None),
                             fx.request('tools/list'))
        self.assertEqual(rows[0]['result']['protocolVersion'], VERSION)
        self.assertEqual(len(rows[1]['result']['tools']), 4)

    def test_empty_handshake_fields_do_not_advance(self):
        server = self.server()
        for name, version, protocol in [('', '1', VERSION), ('x', ' ', VERSION), ('x', '1', '')]:
            r = server.handle(fx.request('initialize', dict(protocolVersion=protocol,
                capabilities={}, clientInfo=dict(name=name, version=version))))
            self.assertEqual(r['error']['code'], -32602)
            self.assertEqual(server.phase, 'new')
        self.assertIn('result', server.handle(fx.INIT))

    def test_invalid_numbers_and_unicode_in_ignored_fields(self):
        for raw in [b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"_meta":{"x":1e999}}}',
                    b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}',
                    b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"_meta":{"\\udfff":0}}}']:
            r = self.server().handle(raw)
            self.assertEqual(r['error']['code'], -32700)
            self.assertIsNone(r['id'])
        self.assertIn('result', self.server().handle(fx.request('ping', {'_meta':{'x':'é😀', 'y':1.25}})))

    def test_hybrid_envelopes_rejected_before_dispatch(self):
        server = self.server()
        for suffix in [b',"result":{}', b',"error":{}', b',"extra":true']:
            raw = b'{"jsonrpc":"2.0","id":2,"method":"ping"'+suffix+b'}'
            self.assertEqual(server.handle(raw)['error']['code'], -32600)
        self.assertEqual(server.phase,'new')

    def test_invalid_metadata_and_ping_arguments(self):
        rows = self.exchange(fx.INIT, fx.request('notifications/initialized', {'_meta':[]}, None),
            fx.request('tools/list'), fx.READY, fx.request('tools/list', {'_meta':1}),
            fx.request('ping', {'x':1}), fx.request('ping', {'_meta':{}}))
        self.assertEqual([r['error']['code'] for r in rows[1:4]],[-32002,-32602,-32602])
        self.assertEqual(rows[4]['result'],{})

    def test_close_is_terminal_on_eof_oversize_and_message_budget(self):
        for raw, caps in [(fx.INIT+fx.READY, None), (b'x'*4097+b'\n', None),
                          (fx.INIT+fx.READY, WireCaps(4096,200000,1)), (b'partial',None)]:
            s = self.server(caps); s.serve(io.BytesIO(raw),io.BytesIO())
            self.assertEqual(s.phase,'closed'); self.assertIsNone(s.handle(fx.INIT))
            with self.assertRaises(Conflict): s.serve(io.BytesIO(fx.INIT),io.BytesIO())

    def test_interrupt_closes_and_no_later_tool_call(self):
        s=self.server(); out=io.BytesIO()
        with patch.object(CognitiveSession,'lookup',side_effect=KeyboardInterrupt) as lookup:
            with self.assertRaises(KeyboardInterrupt):
                s.serve(io.BytesIO(fx.INIT+fx.READY+self.call('lookup',{'keys':['goal']})),out)
            self.assertIsNone(s.handle(self.call('lookup',{'keys':['goal']})))
            self.assertEqual(lookup.call_count,1)
        self.assertEqual(s.phase,'closed'); self.assertEqual(len(out.getvalue().splitlines()),1)
        self.assertFalse(self.j._db.in_transaction)

    def test_short_write_aborts_before_next_call(self):
        class Short(io.BytesIO):
            def write(self, data): return super().write(data[:1])
        s=self.server(); out=Short()
        with patch.object(CognitiveSession,'describe') as describe:
            with self.assertRaises(OSError):
                s.serve(io.BytesIO(fx.INIT+fx.READY+self.call('describe')),out)
            describe.assert_not_called()
        self.assertEqual(s.phase,'closed'); self.assertEqual(len(out.getvalue()),1)
