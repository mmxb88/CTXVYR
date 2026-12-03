import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from aco.claim_support import SupportCaps
from aco.exchange_trust import ExchangeTrust
from aco.private_policy_file import PolicyFileError
from aco.private_trust import load_exchange_trust
from aco.source_trust import SourceKey, Attestation

T = '2026-01-01T00:00:00.000000Z'
U = '2027-01-01T00:00:00.000000Z'
SECRET = 'ab' * 32


@unittest.skipUnless(os.name == 'posix', 'POSIX file semantics')
class PrivateTrustTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'trust.json'
        self.raw = dict(schema='aco-private-trust-v1', project='A', source_epoch='E',
            revision='r1', keys=[dict(key_id='k', source='s', secret_hex=SECRET,
                valid_from=T, valid_until=U, revoked=False)],
            attestations=[dict(evidence_id='p', key_id='k', issued_at=T, mac='cd'*32)])
        self.caps = SupportCaps(4, 10000, 100000, 1000, 100000)

    def put(self):
        other = self.path.with_suffix('.next')
        other.write_text(json.dumps(self.raw), encoding='utf-8'); other.chmod(0o600)
        other.replace(self.path)

    def load(self, **kw):
        self.put()
        return load_exchange_trust(self.path, **(dict(project='A', source_epoch='E',
            review_at=T, caps=self.caps, max_bytes=8192) | kw))

    def refused(self, **kw):
        with self.assertRaisesRegex(PolicyFileError, '^private policy refused$') as error:
            self.load(**kw)
        self.assertIsNone(error.exception.__cause__)
        self.assertNotIn(SECRET, str(error.exception))

    def test_native_types_and_host_caps(self):
        trust = self.load()
        self.assertIs(type(trust), ExchangeTrust)
        self.assertIs(type(trust.policy.keys[0]), SourceKey)
        self.assertIs(type(trust.attestations[0]), Attestation)
        self.assertEqual(trust.policy.keys[0].secret, bytes.fromhex(SECRET))
        self.assertIs(trust.caps, self.caps)
        self.assertEqual(trust.review_at, T)
        self.assertNotIn(SECRET, repr(trust))

    def test_scope_and_schema(self):
        self.refused(project='B'); self.refused(source_epoch='F')
        self.refused(project=True)
        self.raw['schema'] = 'unknown'; self.refused()

    def test_exact_fields_and_host_only_authority(self):
        original = copy.deepcopy(self.raw)
        for name in ('review_at', 'caps', 'mode', 'path'):
            self.raw = copy.deepcopy(original); self.raw[name] = T; self.refused()
        self.raw = copy.deepcopy(original); del self.raw['revision']; self.refused()
        self.raw = copy.deepcopy(original); self.raw['keys'][0]['extra'] = 1; self.refused()
        self.raw = copy.deepcopy(original); del self.raw['attestations'][0]['mac']; self.refused()

    def test_exact_secret_encoding(self):
        for value in ('AB'*32, 'ab '*32, 'a'*63, 'g'*64, 12, None):
            self.raw['keys'][0]['secret_hex'] = value; self.refused()

    def test_invalid_keys(self):
        original = copy.deepcopy(self.raw)
        for field, value in (('revoked', 0), ('valid_from', U), ('valid_until', T),
                             ('source', ''), ('key_id', 'x'*257)):
            self.raw = copy.deepcopy(original); self.raw['keys'][0][field] = value; self.refused()

    def test_duplicate_keys_and_attestations(self):
        self.raw['keys'] *= 2; self.refused(); self.raw['keys'].pop()
        self.raw['attestations'] *= 2; self.refused()

    def test_invalid_attestations_and_time(self):
        self.refused(review_at='2026-01-01')
        original = copy.deepcopy(self.raw)
        for field, value in (('mac', 'CD'*32), ('issued_at', 'bad'), ('evidence_id', ''), ('key_id', 1)):
            self.raw = copy.deepcopy(original); self.raw['attestations'][0][field] = value; self.refused()

    def test_record_and_file_caps(self):
        self.refused(caps=None); self.refused(max_bytes=1)
        self.raw['keys'] = [dict(self.raw['keys'][0], key_id=str(i)) for i in range(5)]
        self.refused(); self.raw['keys'].pop(); self.load()
        self.raw['attestations'] = [dict(self.raw['attestations'][0], evidence_id=str(i)) for i in range(5)]
        self.refused(); self.raw['attestations'].pop(); self.load()

    def test_fresh_replacement_preserves_revocation(self):
        old = self.load(); self.raw['revision'] = 'r2'; self.raw['keys'][0]['revoked'] = True
        new = self.load(review_at=U)
        self.assertFalse(old.policy.keys[0].revoked); self.assertTrue(new.policy.keys[0].revoked)
        self.assertEqual(new.policy.revision, 'r2'); self.assertEqual(new.review_at, U)

    def test_malformed_collections_and_revision(self):
        original = copy.deepcopy(self.raw)
        for field, value in (('keys', {}), ('attestations', None), ('keys', [None]), ('revision', 1)):
            self.raw = copy.deepcopy(original); self.raw[field] = value; self.refused()
