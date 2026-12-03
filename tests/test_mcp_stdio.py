import io
import json
import tempfile
import unittest
from unittest.mock import patch

from aco.journal import Journal, canonical
from aco.logic import LogicCaps
from aco.mcp_stdio import StdioServer, WireCaps, VERSION
from aco.retrieval import RetrievalCaps
from aco.sdk import CognitiveSession
from tests.test_journal import T, event


def request(method, params=None, ident=1):
    result = dict(jsonrpc='2.0', method=method)
    if ident is not None: result['id'] = ident
    if params is not None: result['params'] = params
    return canonical(result).encode('ascii') + b'\n'


INIT = request('initialize', dict(protocolVersion=VERSION, capabilities={},
                                 clientInfo=dict(name='fixture',version='1')))
READY = request('notifications/initialized', ident=None)


class MCPTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.j=Journal(tmp.name,'A'); self.addCleanup(self.j.close)
        self.j.commit('base',[event('o1','goal','objective')])
        self.session=CognitiveSession(self.j,'fixture',T)
        self.opts=dict(context_bytes=100000,report_bytes=100000,
            loop_limits=dict(page_size=2,max_rows=100,max_row_bytes=10000,max_total_bytes=100000,
                max_replay_visits=10000,max_projection_entries=10000,max_attempts=10,
                max_stagnant=3,max_cycle_period=3,max_receipts=20),
            max_attempts_per_issue=3,max_proposals=2)

    def server(self, wire=None, retrieval=None):
        return StdioServer(self.session,wire=wire or WireCaps(4096,200000,100),
            retrieval=retrieval or RetrievalCaps(10,100,10000,100000,100000),
            logic=LogicCaps(100,10000,100000,3000,50000),stability_options=self.opts,
            inspection_bytes=100000)

    def exchange(self,*lines, server=None):
        out=io.BytesIO(); (server or self.server()).serve(io.BytesIO(b''.join(lines)),out)
        return [json.loads(l) for l in out.getvalue().splitlines()]

    def call(self,name,args=None,ident=7):
        return request('tools/call',dict(name=name,arguments=args or {}),ident)

    def test_handshake_and_discovery(self):
        r=self.exchange(request('tools/list'),INIT,request('tools/list'),READY,request('tools/list'),request('ping'))
        self.assertEqual(r[0]['error']['code'],-32002)
        self.assertEqual(r[1]['result']['protocolVersion'],VERSION)
        self.assertEqual(r[2]['error']['code'],-32002)
        self.assertEqual([t['name'] for t in r[3]['result']['tools']],['describe','lookup','audit','inspect'])
        self.assertEqual(r[4]['result'],{})

    def test_real_sdk_read_and_inspect(self):
        before=self.j.recover(as_of=T)
        r=self.exchange(INIT,READY,self.call('describe'),self.call('lookup',{'keys':['goal']}),self.call('audit'),self.call('inspect'))
        for x in r[1:]:
            self.assertFalse(x['result']['isError']); self.assertEqual(x['id'],7)
            value=json.loads(x['result']['content'][0]['text']); self.assertEqual(value['project'],'A'); self.assertFalse(value['action_authorized'])
        self.assertEqual(json.loads(r[2]['result']['content'][0]['text'])['entries'][0]['id'],'o1')
        self.assertEqual(before,self.j.recover(as_of=T))

    def test_reject_client_authority(self):
        r=self.exchange(INIT,READY,self.call('lookup',{'keys':['goal'],'project':'B'}),self.call('inspect',{'output_bytes':999999}),self.call('commit'),self.call('describe',{'path':'/tmp/a'}))
        self.assertTrue(all(x['error']['code']==-32602 for x in r[1:]))

    def test_invalid_json_and_notifications(self):
        r=self.exchange(INIT,READY,b'{bad\n',b'{"jsonrpc":"2.0","method":"ping","method":"tools/list","id":2}\n',b'[]\n',request('tools/call',{'name':'inspect'},None),request('unknown'))
        self.assertEqual([x['error']['code'] for x in r[1:]],[-32700,-32700,-32600,-32601])

    def test_stale_session_is_error_no_leak(self):
        self.j.commit('next',[])
        r=self.exchange(INIT,READY,self.call('describe'))[-1]['result']
        self.assertTrue(r['isError']); self.assertEqual(json.loads(r['content'][0]['text']),{'error':'cognitive_read_refused'})

    def test_engine_budget(self):
        server=self.server(retrieval=RetrievalCaps(1,1,1,1,1))
        r=self.exchange(INIT,READY,self.call('lookup',{'keys':['goal']}),server=server)[-1]['result']
        self.assertTrue(r['isError']); self.assertEqual(json.loads(r['content'][0]['text']),{'error':'budget_exceeded'})

    def test_wire_bounds(self):
        r=self.exchange(INIT,READY,b'x'*4096+b'\n',self.call('describe'))
        self.assertEqual(len(r),1)
        r=self.exchange(INIT,READY,request('tools/list'),self.call('describe'),server=self.server(WireCaps(4096,256,100)))
        self.assertEqual(r[-1]['error']['code'],-32000); self.assertEqual(len(r),2)
        self.assertEqual(len(self.exchange(INIT,READY,self.call('describe'),server=self.server(WireCaps(4096,200000,2)))),1)

    def test_interrupt_does_not_emit_partial_response(self):
        out=io.BytesIO()
        with patch.object(CognitiveSession,'lookup',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.server().serve(io.BytesIO(INIT+READY+self.call('lookup',{'keys':['goal']})),out)
        self.assertEqual(len(out.getvalue().splitlines()),1)
        self.assertFalse(self.j._db.in_transaction)
