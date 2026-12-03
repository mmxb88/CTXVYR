import hashlib
import hmac
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aco.cli import main
from aco.journal import Journal, canonical, digest

T = '2026-01-01T00:00:00.000000Z'
R = '2026-02-01T00:00:00.000000Z'
U = '2027-01-01T00:00:00.000000Z'
SECRET = 'ab'*32


def frame(method, params=None, ident=1):
    obj = dict(jsonrpc='2.0', method=method, params=params or {})
    if ident is not None:
        obj['id'] = ident
    return canonical(obj).encode('ascii') + b'\n'


INIT = frame('initialize', dict(protocolVersion='2025-06-18', capabilities={},
                               clientInfo=dict(name='fixture',version='1')))
READY = frame('notifications/initialized', ident=None)
LIST = frame('tools/list')
LOOKUP = frame('tools/call', dict(name='lookup', arguments={'keys':['claim:f']}))


class Input(io.BytesIO):
    def __init__(self, frames, hooks):
        super().__init__(b''.join(frames))
        self.hooks, self.index = hooks, 0

    def readline(self, *args):
        hook = self.hooks.get(self.index)
        self.index += 1
        if hook:
            hook()
        return super().readline(*args)


@unittest.skipUnless(os.name == 'posix', 'POSIX trust files')
class StrictCLITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root/'guard'; self.state.mkdir(mode=0o700)
        self.policy = self.root/'trust.json'
        claim = dict(scope='sample',subject='thing',predicate='color',value='blue')
        content = dict(schema='aco-evidence-assertion-v1',project='A',claim=claim)
        def event(i,key,kind,value,refs):
            return dict(id=i,key=key,kind=kind,version=1,at=T,source='source',value=value,
                        supersedes=None,expires=None,evidence=refs)
        proof = event('p','proof:p','evidence',dict(content=content,sha256=digest(content)),[])
        with Journal(self.root,'A') as journal:
            journal.commit('base',[proof,event('f','claim:f','fact',claim,['p'])])
        self.db = next(self.root.glob('*.sqlite3'))
        self.db_hash = hashlib.sha256(self.db.read_bytes()).hexdigest()
        mac = hmac.digest(bytes.fromhex(SECRET), canonical(['aco-source-attestation-v1',
                'A','E','k',T,proof]).encode('ascii'),'sha256').hex()
        self.raw = dict(schema='aco-private-trust-v1',project='A',source_epoch='E',revision='r1',
            keys=[dict(key_id='k',source='source',secret_hex=SECRET,valid_from=T,valid_until=U,revoked=False)],
            attestations=[dict(evidence_id='p',key_id='k',issued_at=T,mac=mac)])
        self.put()
        self.fields = ['--root',str(self.root),'--project','A','--source-epoch','E','--as-of',T]
        self.paths = ['--trust-policy',str(self.policy),'--trust-state',str(self.state)]

    def put(self):
        p = self.policy.with_suffix('.new')
        p.write_text(canonical(self.raw)); p.chmod(0o600); p.replace(self.policy)

    def invoke(self, args, frames=(), hooks=None, now=R):
        out, err = io.BytesIO(), io.StringIO()
        with patch('sys.stdin',SimpleNamespace(buffer=Input(frames,hooks or {}))), \
             patch('sys.stdout',SimpleNamespace(buffer=out)), patch('sys.stderr',err), \
             patch('aco.host_trust._utc_now',return_value=now):
            status = main(args)
        wire = out.getvalue()
        self.assertNotIn(SECRET.encode(),wire); self.assertNotIn(SECRET,err.getvalue())
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(),self.db_hash)
        return status,[json.loads(line) for line in wire.splitlines()],err.getvalue()

    def init(self):
        self.assertEqual(self.invoke(['trust-init']+self.paths+self.fields),(0,[],''))

    def serve(self, frames=(INIT,READY,LOOKUP), **kw):
        return self.invoke(['mcp','--strict']+self.paths+self.fields,frames,**kw)

    def refusal(self, result):
        self.assertEqual(result,(2,[],'aco: local session refused\n'))

    def value(self, response, error=False):
        self.assertIs(response['result']['isError'],error)
        return json.loads(response['result']['content'][0]['text'])

    def test_explicit_initialization_and_no_reinitialization(self):
        self.init(); original = (self.state/'state.json').read_bytes()
        self.refusal(self.invoke(['trust-init']+self.paths+self.fields))
        self.assertEqual((self.state/'state.json').read_bytes(),original)

    def test_missing_guard_never_provisions(self):
        self.refusal(self.serve()); self.assertFalse((self.state/'state.json').exists())

    def test_partial_flags_never_fall_back(self):
        for flags in (['--strict'],['--strict']+self.paths[:2],self.paths,self.paths[2:]):
            self.refusal(self.invoke(['mcp']+flags+self.fields,(INIT,READY,LIST)))

    def test_real_strict_wire_lookup_and_tools(self):
        self.init(); status, replies, stderr = self.serve((INIT,READY,LIST,LOOKUP,
            frame('tools/call',dict(name='audit',arguments={}))))
        self.assertEqual((status,stderr),(0,''))
        self.assertEqual([t['name'] for t in replies[1]['result']['tools']],['describe','lookup'])
        value = self.value(replies[2]); self.assertEqual({x['id'] for x in value['entries']},{'p','f'})
        self.assertEqual(value['trust_review']['policy_revision'],'r1')
        self.assertIs(value['trust_review']['truth_verified'],False)
        self.assertEqual(replies[3]['error']['code'],-32602)

    def test_standard_mode_stays_available_without_guard(self):
        status,replies,err = self.invoke(['mcp']+self.fields,(INIT,READY,LIST,LOOKUP))
        self.assertEqual((status,err),(0,''))
        self.assertEqual(len(replies[1]['result']['tools']),4)
        self.assertNotIn('trust_review',self.value(replies[2]))
        self.assertFalse((self.state/'state.json').exists())

    def test_live_revocation_and_restored_policy(self):
        self.init()
        def revoke():
            self.raw['revision']='r2'; self.raw['keys'][0]['revoked']=True; self.put()
        def restore():
            self.raw['revision']='r1'; self.raw['keys'][0]['revoked']=False; self.put()
        status,replies,err = self.serve((INIT,READY,LOOKUP,LOOKUP,LOOKUP),hooks={3:revoke,4:restore})
        self.assertEqual((status,err),(0,'')); self.value(replies[1])
        for reply in replies[2:]:
            self.assertEqual(self.value(reply,True),{'error':'cognitive_read_refused'})
        self.refusal(self.serve())

    def test_policy_loss_after_start_does_not_fall_back(self):
        self.init(); status,replies,err = self.serve((INIT,READY,LOOKUP,LOOKUP),hooks={3:self.policy.unlink})
        self.assertEqual((status,err),(0,'')); self.value(replies[1])
        self.assertEqual(self.value(replies[2],True),{'error':'cognitive_read_refused'})

    def test_wrong_scope_and_permissions_refuse_start(self):
        self.init(); self.policy.chmod(0o644); self.refusal(self.serve())
        self.policy.chmod(0o600); self.raw['project']='B'; self.put(); self.refusal(self.serve())

    def test_clock_rollback_and_future_snapshot(self):
        self.init(); self.refusal(self.serve(now=T))
        self.refusal(self.serve(now='2025-01-01T00:00:00.000000Z'))

    def test_config_and_host_only_controls(self):
        self.init(); cfg=self.root/'session.json'
        cfg.write_text(canonical(dict(schema='aco-local-v1',root=str(self.root),project='A',source_epoch='E',as_of=T)))
        args=['mcp','--strict','--config',str(cfg)]+self.paths
        status,replies,err=self.invoke(args,(INIT,READY,LOOKUP,
            frame('tools/call',dict(name='lookup',arguments={'keys':['claim:f'],'strict':False}))))
        self.assertEqual((status,err),(0,'')); self.value(replies[1]); self.assertEqual(replies[2]['error']['code'],-32602)
        self.refusal(self.invoke(args+self.fields))
        cfg.write_text(canonical(dict(schema='aco-local-v1',root=str(self.root),project='A',source_epoch='E',as_of=T,strict=False)))
        self.refusal(self.invoke(args))
