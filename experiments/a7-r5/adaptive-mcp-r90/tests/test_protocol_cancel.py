import json, subprocess, sys, unittest, pathlib
from ctxvyr_local_mcp.protocol_cancel import cancellation

O=pathlib.Path(__file__).resolve().parent

def frame(i,m,p=None):
    o=dict(jsonrpc='2.0',method=m)
    if i is not None:o['id']=i
    if p is not None:o['params']=p
    return json.dumps(o).encode()+b'\n'

INIT=frame(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1')))+frame(None,'notifications/initialized')
def call(i=2):return frame(i,'tools/call',dict(name='adaptive_lookup',arguments={'keys':['a']}))
def cancel(i):return frame(None,'notifications/cancelled',{'requestId':i})
PING=frame(9,'ping')

class Tests(unittest.TestCase):
    def run_wire(self,wire):
        p=subprocess.run([sys.executable,'-B',str(O/'test_host.py')],input=wire,capture_output=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr); return [json.loads(x) for x in p.stdout.splitlines()]
    def ids(self,wire):return [r['id'] for r in self.run_wire(wire)]
    def test_normal(self):self.assertEqual(self.ids(INIT+call()+PING),[1,2,9])
    def test_matching(self):self.assertEqual(self.ids(INIT+call()+cancel(2)+PING),[1,9])
    def test_wrong(self):self.assertEqual(self.ids(INIT+call()+cancel(3)+PING),[1,2,9])
    def test_id_type(self):self.assertEqual(self.ids(INIT+call()+cancel('2')+PING),[1,2,9])
    def test_string_id(self):self.assertEqual(self.ids(INIT+call('s')+cancel('s')+PING),[1,9])
    def test_unknown_before(self):self.assertEqual(self.ids(INIT+cancel(2)+call()+PING),[1,2,9])
    def test_initialize_not_cancelled(self):self.assertEqual(self.ids(INIT+cancel(1)+PING),[1,9])
    def test_bool_invalid(self):self.assertEqual(self.ids(INIT+call()+cancel(True)+PING),[1,2,9])
    def test_malformed(self):self.assertEqual(self.ids(INIT+call()+frame(None,'notifications/cancelled',{'requestId':2,'reason':1})+PING),[1,2,9])
    def test_request_not_notification(self):self.assertEqual(self.ids(INIT+call()+frame(7,'notifications/cancelled',{'requestId':2})+PING),[1,2,7,9])
    def test_duplicate_id(self):
        rs=self.run_wire(INIT+call()+call()+PING);self.assertEqual(rs[2]['error']['code'],-32600)
    def test_recovery(self):self.assertEqual(self.ids(INIT+call()+cancel(2)+call(3)+PING),[1,3,9])
    def test_oversize(self):self.assertEqual(self.ids(INIT+call()+b'x'*8193+b'\n'),[1])
    def test_truncated(self):self.assertEqual(self.ids(INIT+call()+b'{'),[1])
    def test_message_cap(self):self.assertEqual(len(self.run_wire(INIT+frame(2,'ping')*40)),31)

    def test_queued_cancel(self):self.assertEqual(self.ids(INIT+call()+call(3)+cancel(3)+PING),[1,2,9])
    def test_both_cancel(self):self.assertEqual(self.ids(INIT+call()+call(3)+cancel(3)+cancel(2)+PING),[1,9])
    def test_many_queued(self):self.assertEqual(self.ids(INIT+call()+call(3)+call(4)+call('5')+cancel(4)+cancel('5')+PING),[1,2,3,9])
    def test_queued_wrong_type(self):self.assertEqual(self.ids(INIT+call()+call(3)+cancel('3')+PING),[1,2,3,9])
    def test_queued_future_id(self):self.assertEqual(self.ids(INIT+call()+cancel(3)+call(3)+PING),[1,2,3,9])
    def test_queued_repeated_cancel(self):self.assertEqual(self.ids(INIT+call()+call(3)+cancel(3)+cancel(3)+PING),[1,2,9])
    def test_queued_id_reserved(self):
        rs=self.run_wire(INIT+call()+call(3)+cancel(3)+call(3)+PING)
        self.assertEqual([r['id'] for r in rs],[1,2,3,9]); self.assertEqual(rs[2]['error']['code'],-32600)
    def test_cancelled_ping(self):self.assertEqual(self.ids(INIT+call()+frame(3,'ping')+cancel(3)+PING),[1,2,9])
    def test_duplicate_queued_does_not_replace_original(self):
        rs=self.run_wire(INIT+call()+call(3)+call(3)+cancel(3)+PING)
        self.assertEqual([r['id'] for r in rs],[1,2,3,9]); self.assertEqual(rs[2]['error']['code'],-32600)
    def test_completed_id_not_cancelled(self):self.assertEqual(self.ids(INIT+call()+call(3)+cancel(1)+PING),[1,2,3,9])

if __name__=='__main__':unittest.main()
