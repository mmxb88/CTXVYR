"""Real local stdio subprocess qualification, standard library client.

Client framing deliberately does not import the ACO transport implementation.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest

from aco.journal import Journal, canonical, digest  # fixture construction only

ROOT = Path(__file__).resolve().parents[1]
T = '2026-01-01T00:00:00.000000Z'
U = '2099-01-01T00:00:00.000000Z'
SECRET = 'ab' * 32  # synthetic, not an operational credential


class Client:
    def __init__(self, command):
        self.p = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  bufsize=0)
        self.buf = b''
        self.next_id = 0

    def send(self, obj):
        data = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8') + b'\n'
        self.p.stdin.write(data)
        self.p.stdin.flush()

    def read(self):
        deadline = time.monotonic() + 5
        while b'\n' not in self.buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.p.stdout], [], [], remaining)[0]:
                raise AssertionError('server response timeout')
            chunk = os.read(self.p.stdout.fileno(), 8192)
            if not chunk:
                raise AssertionError('unexpected server EOF')
            self.buf += chunk
            if len(self.buf) > 262144:
                raise AssertionError('response exceeds client bound')
        line, self.buf = self.buf.split(b'\n', 1)
        if SECRET.encode() in line:
            raise AssertionError('secret disclosed')
        return json.loads(line)

    def call(self, method, params=None):
        self.next_id += 1
        ident = f'client-{self.next_id}'
        self.send(dict(jsonrpc='2.0', id=ident, method=method, params=params or {}))
        reply = self.read()
        if reply.get('jsonrpc') != '2.0' or reply.get('id') != ident:
            raise AssertionError('response correlation failed')
        return reply

    def initialize(self):
        result = self.call('initialize', dict(protocolVersion='2025-06-18', capabilities={},
                            clientInfo=dict(name='independent-stdlib-client',version='1')))['result']
        if result['protocolVersion'] != '2025-06-18' or 'tools' not in result['capabilities']:
            raise AssertionError('unsupported negotiation')
        self.send(dict(jsonrpc='2.0', method='notifications/initialized'))

    def finish(self):
        self.p.stdin.close()
        self.p.stdin = None
        out, err = self.p.communicate(timeout=5)
        if self.buf or out or err or self.p.returncode != 0:
            raise AssertionError('unexpected bytes or status on normal EOF')

    def cleanup(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.communicate(timeout=5)


@unittest.skipUnless(os.name == 'posix', 'POSIX strict provider')
class ProcessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root/'guard'; self.state.mkdir(mode=0o700)
        self.policy = self.root/'trust.json'
        claim = dict(scope='sample',subject='thing',predicate='color',value='bleu-é')
        content = dict(schema='aco-evidence-assertion-v1',project='A',claim=claim)
        def event(i,key,kind,value,refs):
            return dict(id=i,key=key,kind=kind,version=1,at=T,source='source',value=value,
                        supersedes=None,expires=None,evidence=refs)
        proof = event('p','proof:p','evidence',dict(content=content,sha256=digest(content)),[])
        with Journal(self.root,'A') as journal:
            journal.commit('base',[proof,event('f','claim:f','fact',claim,['p'])])
        self.db = next(self.root.glob('*.sqlite3'))
        self.before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.addCleanup(self.unchanged)
        mac = hmac.digest(bytes.fromhex(SECRET), canonical(['aco-source-attestation-v1',
                          'A','E','k',T,proof]).encode('ascii'),'sha256').hex()
        self.raw = dict(schema='aco-private-trust-v1',project='A',source_epoch='E',revision='r1',
            keys=[dict(key_id='k',source='source',secret_hex=SECRET,valid_from=T,valid_until=U,revoked=False)],
            attestations=[dict(evidence_id='p',key_id='k',issued_at=T,mac=mac)])
        self.put()
        self.fields = ['--root',str(self.root),'--project','A','--source-epoch','E','--as-of',T]
        self.paths = ['--trust-policy',str(self.policy),'--trust-state',str(self.state)]
        self.exe = [sys.executable,'-B','-m','aco.cli']

    def unchanged(self):
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(),self.before)

    def put(self):
        p = self.policy.with_suffix('.new')
        p.write_text(json.dumps(self.raw),encoding='utf-8'); p.chmod(0o600); p.replace(self.policy)

    def init(self):
        r = subprocess.run(self.exe+['trust-init']+self.paths+self.fields, cwd=ROOT,
                           capture_output=True,timeout=5)
        self.assertEqual((r.returncode,r.stdout,r.stderr),(0,b'',b''))

    def client(self, strict=True):
        cmd = self.exe+['mcp']+(['--strict']+self.paths if strict else [])+self.fields
        c=Client(cmd); self.addCleanup(c.cleanup); return c

    def lookup(self,c,error=False,keys=('claim:f',)):
        result=c.call('tools/call',dict(name='lookup',arguments=dict(keys=list(keys))))['result']
        self.assertIs(result['isError'],error)
        return json.loads(result['content'][0]['text'])

    def test_real_strict_process_protocol(self):
        self.init(); c=self.client(); c.initialize()
        self.assertEqual(c.call('ping')['result'],{})
        self.assertEqual([t['name'] for t in c.call('tools/list')['result']['tools']],['describe','lookup'])
        value=self.lookup(c)
        self.assertEqual({e['id'] for e in value['entries']},{'p','f'})
        self.assertEqual(next(e for e in value['entries'] if e['id']=='f')['value']['value'],'bleu-é')
        self.assertIs(value['trust_review']['truth_verified'],False)
        self.assertEqual(c.call('tools/call',dict(name='audit',arguments={}))['error']['code'],-32602)
        c.finish()

    def test_live_revocation_and_restart(self):
        self.init(); c=self.client(); c.initialize(); self.lookup(c)
        self.raw['revision']='r2'; self.raw['keys'][0]['revoked']=True; self.put()
        self.assertEqual(self.lookup(c,True),{'error':'cognitive_read_refused'})
        self.raw['revision']='r1'; self.raw['keys'][0]['revoked']=False; self.put()
        self.assertEqual(self.lookup(c,True),{'error':'cognitive_read_refused'}); c.finish()
        r=subprocess.run(self.exe+['mcp','--strict']+self.paths+self.fields,cwd=ROOT,
                         capture_output=True,timeout=5,input=b'')
        self.assertEqual((r.returncode,r.stdout,r.stderr),(2,b'',b'aco: local session refused\n'))

    def test_standard_process_and_no_guard_created(self):
        c=self.client(False); c.initialize()
        self.assertEqual(len(c.call('tools/list')['result']['tools']),4)
        self.assertNotIn('trust_review',self.lookup(c)); c.finish()
        self.assertFalse((self.state/'state.json').exists())

    def test_unknown_notification_has_no_response_and_no_partial_lookup(self):
        self.init(); c=self.client(); c.initialize()
        c.send(dict(jsonrpc='2.0',method='notifications/unknown',params={}))
        self.assertEqual(self.lookup(c,True,('claim:f','missing')),{'error':'cognitive_read_refused'})
        self.lookup(c); c.finish()


if __name__ == '__main__':
    unittest.main()
