import io,json,unittest
from aco.mcp_stdio import WireCaps
from ctxvyr_adaptive_mcp.adapter import AdaptiveStdio

class Tests(unittest.TestCase):
    def setUp(self):
        self.calls=[];self.mode='ok';self.s=AdaptiveStdio(self.lookup,WireCaps(8192,8192,16))
    def lookup(self,keys):
        self.calls.append(keys)
        if self.mode=='raise': raise RuntimeError('private detail')
        return dict(status='accepted',response=dict(results=[dict(key=k,status='available',value='x'*self.size) for k in keys],action_authorized=self.mode=='unauthorized'),action_authorized=False)
    size=1
    def wire(self,m,p=None,i=1):
        o=dict(jsonrpc='2.0',method=m)
        if i is not None:o['id']=i
        if p is not None:o['params']=p
        return json.dumps(o).encode()+b'\n'
    def ready(self):
        self.s.handle(self.wire('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1'))));self.s.handle(self.wire('notifications/initialized',i=None))
    def call(self,keys):return self.wire('tools/call',dict(name='adaptive_lookup',arguments={'keys':keys}))
    def test_parse_invalid(self):self.assertEqual(self.s.handle(b'{')['error']['code'],-32700)
    def test_duplicate_json(self):self.assertEqual(self.s.handle(b'{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}')['error']['code'],-32700)
    def test_nan(self):self.assertEqual(self.s.handle(b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":NaN}}')['error']['code'],-32700)
    def test_surrogate(self):self.assertEqual(self.s.handle(b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"\\ud800"}}')['error']['code'],-32700)
    def test_invalid_id(self):self.assertEqual(self.s.handle(self.wire('ping',i=True))['error']['code'],-32600)
    def test_no_init(self):self.assertEqual(self.s.handle(self.call(['a']))['error']['code'],-32002);self.assertEqual(self.calls,[])
    def test_duplicate_init(self):self.ready();self.assertEqual(self.s.handle(self.wire('initialize'))['error']['code'],-32600)
    def test_invalid_key_scopes(self):
        self.ready()
        for ks in ([],['a','a'],[' '],['x'*129],list(map(str,range(17))),[True]):self.assertEqual(self.s.handle(self.call(ks))['error']['code'],-32602)
        self.assertEqual(self.calls,[])
    def test_exception(self):
        self.ready();self.mode='raise';r=self.s.handle(self.call(['a']))['result'];self.assertTrue(r['isError']);self.assertIsNone(json.loads(r['content'][0]['text'])['response']);self.assertNotIn('private detail',str(r))
    def test_unauthorized_candidate(self):
        self.ready();self.mode='unauthorized';r=self.s.handle(self.call(['a']))['result'];self.assertTrue(r['isError']);self.assertIsNone(json.loads(r['content'][0]['text'])['response'])
    def test_oversize_request_closes(self):
        self.s.wire=WireCaps(256,8192,16);out=io.BytesIO();self.s.serve(io.BytesIO(b'x'*257+b'\n'+self.wire('ping')),out);self.assertEqual(out.getvalue(),b'');self.assertEqual(self.s.phase,'closed')
    def test_unterminated_closes(self):
        out=io.BytesIO();self.s.serve(io.BytesIO(self.wire('ping').rstrip(b'\n')),out);self.assertEqual(out.getvalue(),b'');self.assertEqual(self.s.phase,'closed')
    def test_response_cap(self):
        self.ready();self.size=10000;self.s.wire=WireCaps(8192,256,16);out=io.BytesIO();self.s.serve(io.BytesIO(self.call(['a'])+self.wire('ping')),out);r=json.loads(out.getvalue());self.assertEqual(r['error']['code'],-32000);self.assertNotIn('result',r);self.assertEqual(self.s.phase,'closed')
    def test_message_cap(self):
        self.s.wire=WireCaps(8192,8192,1);out=io.BytesIO();self.s.serve(io.BytesIO(self.wire('ping')*2),out);self.assertEqual(len(out.getvalue().splitlines()),1)
if __name__=='__main__':unittest.main()
