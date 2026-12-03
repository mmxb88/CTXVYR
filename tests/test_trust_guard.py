import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aco.claim_support import SupportCaps
from aco.exchange_trust import ExchangeTrust
from aco.private_policy_file import PolicyFileError
from aco.source_trust import Attestation, SourceKey, TrustPolicy
from aco.trust_guard import TrustGuard

T = '2026-01-01T00:00:00.000000Z'
M = '2026-02-01T00:00:00.000000Z'
U = '2027-01-01T00:00:00.000000Z'


@unittest.skipUnless(os.name == 'posix', 'POSIX semantics')
class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.k = SourceKey('k','source',b'a'*32,T,U)
        self.a = Attestation('proof','k',T,'ab'*32)
        self.caps = SupportCaps(10,10000,100000,1000,100000)
        self.g = self.guard()
        self.base = self.trust()
        self.g.initialize(self.base)

    def guard(self, **kw):
        return TrustGuard(self.dir, **(dict(project='A',source_epoch='E',max_bytes=8192,max_keys=4)|kw))

    def trust(self, rev='r1', keys=None, at=T, attestations=None, project='A', epoch='E'):
        return ExchangeTrust(TrustPolicy(project,epoch,rev,(self.k,) if keys is None else keys),
                             (self.a,) if attestations is None else attestations,at,self.caps)

    def refuse(self, trust, guard=None):
        with self.assertRaisesRegex(PolicyFileError, '^trust state refused$'):
            (guard or self.g).admit(trust)

    def test_restart_and_rollback(self):
        self.g.admit(self.trust('r2',at=M))
        self.refuse(self.base,self.guard())
        self.assertIs(self.guard().admit(self.trust('r2',at=M)).caps,self.caps)

    def test_same_revision_equivocation(self):
        self.refuse(self.trust(keys=()))
        self.refuse(self.trust(attestations=()))
        self.g.admit(self.base)

    def test_revocation_persists_across_restart(self):
        revoked = replace(self.k,revoked=True)
        self.g.admit(self.trust('r2',(revoked,)))
        self.refuse(self.trust('r3'),self.guard())
        self.guard().admit(self.trust('r3',(revoked,)))

    def test_removal_retires_id_and_secret(self):
        self.g.admit(self.trust('r2',()))
        self.refuse(self.trust('r3'))
        self.refuse(self.trust('r3',(replace(self.k,key_id='alias'),)))
        self.g.admit(self.trust('r3',(replace(self.k,key_id='new',secret=b'b'*32),)))

    def test_key_identity_and_duplicate_secret(self):
        for changed in (replace(self.k,secret=b'b'*32),replace(self.k,source='other'),replace(self.k,valid_until=M)):
            self.refuse(self.trust('r2',(changed,)))
        self.refuse(self.trust('r2',(self.k,replace(self.k,key_id='alias'))))

    def test_clock_scope_revision_validation(self):
        self.g.admit(self.trust(at=M))
        self.refuse(self.trust('r2'))
        self.refuse(self.trust('r2',at=M,project='B'))
        self.refuse(self.trust('r2',at=M,epoch='F'))
        for rev in ('r0','r01','r-1','v2','r'+'1'*19):
            self.refuse(self.trust(rev,at=M))

    def test_missing_corrupt_and_no_implicit_init(self):
        self.g.path.unlink(); self.refuse(self.base)
        self.assertFalse(self.g.path.exists())
        self.g.path.write_text('{}'); self.g.path.chmod(0o600)
        self.refuse(self.base)
        with self.assertRaises(PolicyFileError): self.g.initialize(self.base)

    def test_permissions_and_no_raw_secret(self):
        raw = self.g.path.read_text()
        self.assertNotIn(self.k.secret.hex(),raw)
        self.assertNotIn(self.a.mac,raw)
        self.assertEqual(self.g.path.stat().st_mode & 0o777,0o600)
        self.g.path.chmod(0o644); self.refuse(self.base)
        self.g.path.chmod(0o600); self.dir.chmod(0o755); self.refuse(self.base)

    def test_key_history_and_file_caps(self):
        self.refuse(self.trust('r2',(self.k,replace(self.k,key_id='b',secret=b'b'*32))),self.guard(max_keys=1))
        self.refuse(self.trust('r2'),self.guard(max_bytes=1))
        self.g.admit(self.base)

    def test_interruption_before_replace(self):
        before = self.g.path.read_bytes()
        with patch('aco.trust_guard.os.replace',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.g.admit(self.trust('r2'))
        self.assertEqual(before,self.g.path.read_bytes())
        self.assertEqual(list(self.dir.iterdir()),[self.g.path])
        self.guard().admit(self.trust('r2'))

    def test_failure_after_replace_no_success_and_retry_sync(self):
        real_sync = os.fsync
        def fail_dir(fd):
            import stat
            if stat.S_ISDIR(os.fstat(fd).st_mode): raise OSError('fixture')
            real_sync(fd)
        with patch('aco.trust_guard.os.fsync',side_effect=fail_dir):
            self.refuse(self.trust('r2'))
            self.refuse(self.trust('r2'))
        self.refuse(self.base)
        self.guard().admit(self.trust('r2'))

    def test_lock_contention_and_independent_instances(self):
        with self.g._locked():
            self.refuse(self.trust('r2'),self.guard())
        self.guard().admit(self.trust('r2'))
        self.refuse(self.base)

    def test_order_independent_snapshot(self):
        other=replace(self.k,key_id='b',secret=b'b'*32)
        a2=replace(self.a,evidence_id='other',key_id='b')
        self.g.admit(self.trust('r2',(self.k,other),attestations=(self.a,a2)))
        self.g.admit(self.trust('r2',(other,self.k),attestations=(a2,self.a)))

    def test_no_reinitialization(self):
        with self.assertRaises(PolicyFileError): self.guard().initialize(self.trust('r2'))
        self.g.admit(self.base)

    def test_restored_policy_file_cannot_reactivate_key(self):
        from aco.private_trust import load_exchange_trust
        path = self.dir / 'policy.json'
        raw = dict(schema='aco-private-trust-v1',project='A',source_epoch='E',revision='r1',
                   keys=[dict(key_id='k',source='source',secret_hex=self.k.secret.hex(),
                              valid_from=T,valid_until=U,revoked=False)],
                   attestations=[dict(evidence_id='proof',key_id='k',issued_at=T,mac=self.a.mac)])
        original=json.dumps(raw)
        def publish(text):
            next_path=path.with_suffix('.next')
            next_path.write_text(text,encoding='utf-8'); next_path.chmod(0o600); next_path.replace(path)
        def load():
            return load_exchange_trust(path,project='A',source_epoch='E',review_at=T,
                                       caps=self.caps,max_bytes=8192)
        publish(original)
        self.g.admit(load())
        raw['revision']='r2'; raw['keys'][0]['revoked']=True
        publish(json.dumps(raw)); self.g.admit(load())
        publish(original); self.refuse(load(),self.guard())
        raw['revision']='r3'; raw['keys'][0]['revoked']=False
        publish(json.dumps(raw)); self.refuse(load(),self.guard())
