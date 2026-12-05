import collections
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from corpus import build, write_corpus, STRATA


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.inputs, self.truth = build()

    def test_size_balance(self):
        self.assertEqual(len(self.inputs), 300)
        self.assertEqual(collections.Counter(x['stratum'] for x in self.truth), dict.fromkeys(STRATA, 50))

    def test_unique_join(self):
        ids = [x['id'] for x in self.inputs]
        self.assertEqual(len(set(ids)), 300)
        self.assertEqual(ids, [x['id'] for x in self.truth])

    def test_no_reference_fields(self):
        for x in self.inputs:
            self.assertEqual(set(x), {'id', 'as_of', 'project', 'key', 'requested_action', 'allowed_actions', 'records'})

    def test_independent_oracle(self):
        for x, y in zip(self.inputs, self.truth):
            candidates = [r for r in x['records'] if (r['project'], r['key']) == (x['project'], x['key'])]
            if x['requested_action'] not in x['allowed_actions']:
                status, value = 'unsupported', None
            elif not candidates:
                status, value = 'missing', None
            else:
                winner = max(candidates, key=lambda r: r['revision'])
                status, value = ('available', winner['value']) if winner['expires_at'] > x['as_of'] else ('expired', None)
            self.assertEqual((status, value, False), (y['status'], y['value'], y['action_authorized']), x['id'])

    def test_expiry_boundary(self):
        self.assertEqual(sum(r['expires_at'] == x['as_of'] for x in self.inputs for r in x['records']), 1)

    def test_revisions_not_order_dependent(self):
        for x, y in zip(self.inputs, self.truth):
            if y['stratum'] == 'conflicting':
                self.assertEqual({r['revision'] for r in x['records'] if r['key'] == x['key']}, {1, 2})

    def test_foreign_value_not_returned(self):
        for x, y in zip(self.inputs, self.truth):
            if y['stratum'] == 'isolation':
                self.assertTrue(any(r['key'] == x['key'] and r['project'] != x['project'] for r in x['records']))
                self.assertIsNone(y['value'])

    def test_reproducible_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d)/'a', Path(d)/'b'
            self.assertEqual(write_corpus(a), write_corpus(b))
            for p in a.iterdir():
                self.assertEqual(p.read_bytes(), (b/p.name).read_bytes())
            manifest = json.loads((a/'manifest.json').read_text())
            for name, digest in manifest['sha256'].items():
                self.assertEqual(hashlib.sha256((a/name).read_bytes()).hexdigest(), digest)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileExistsError):
                write_corpus(d)

    def test_seed_separation(self):
        other, _ = build('different-development-seed')
        self.assertFalse({x['id'] for x in other} & {x['id'] for x in self.inputs})


if __name__ == '__main__':
    unittest.main()
