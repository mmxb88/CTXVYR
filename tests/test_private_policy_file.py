import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aco.private_policy_file import PolicyFileError, read_private_json


@unittest.skipUnless(os.name == 'posix', 'POSIX file semantics')
class PrivatePolicyFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'policy.json'

    def put(self, raw=b'{"revision":1}', mode=0o600):
        self.path.write_bytes(raw)
        self.path.chmod(mode)

    def read(self, cap=1024):
        return read_private_json(self.path, max_bytes=cap)

    def refused(self, cap=1024):
        with self.assertRaisesRegex(PolicyFileError, '^private policy refused$'):
            self.read(cap)

    def test_exact_bound_and_fresh_replacement(self):
        raw = b'{"revision":1}'
        self.put(raw)
        self.assertEqual(self.read(len(raw)), {'revision': 1})
        self.refused(len(raw)-1)
        other = self.path.with_suffix('.new')
        other.write_bytes(b'{"revision":2}')
        other.chmod(0o600)
        other.replace(self.path)
        self.assertEqual(self.read(), {'revision': 2})

    def test_permissions(self):
        for mode in (0o644, 0o640, 0o602, 0o610):
            self.put(mode=mode); self.refused()

    def test_wrong_owner(self):
        self.put()
        with patch('aco.private_policy_file.os.geteuid', return_value=os.geteuid()+1):
            self.refused()

    def test_symlink_and_hardlink(self):
        other = self.path.with_suffix('.other')
        other.write_bytes(b'{}'); other.chmod(0o600)
        self.path.symlink_to(other); self.refused(); self.path.unlink()
        os.link(other, self.path); self.refused()

    def test_missing_directory_fifo(self):
        self.refused()
        self.path.mkdir(); self.refused(); self.path.rmdir()
        os.mkfifo(self.path, 0o600); self.refused()

    def test_strict_json(self):
        for raw in (b'', b'[]', b'{"x":1,"x":2}', b'{"x":{"a":1,"a":2}}',
                    b'{"x":NaN}', b'{"x":1.5}', b'{"x":1e999}', b'{"x":"\\ud800"}',
                    b'{"x":"\xff"}', b'{} trailing', b'{"secret":"synthetic"'):
            with self.subTest(raw=raw):
                self.put(raw); self.refused()

    def test_invalid_limits_and_relative_path(self):
        self.put()
        for limit in (True, 0, -1, 4194305, '100'):
            self.refused(limit)
        with self.assertRaises(PolicyFileError):
            read_private_json('policy.json', max_bytes=100)

    def test_replaced_during_read(self):
        self.put()
        other = self.path.with_suffix('.new')
        other.write_bytes(b'{"revision":2}'); other.chmod(0o600)
        real = os.stat
        def replaced(path, *args, **kwargs):
            other.replace(self.path)
            return real(path, *args, **kwargs)
        with patch('aco.private_policy_file.os.stat', side_effect=replaced):
            self.refused()

    def test_mutated_during_read(self):
        self.put()
        real = os.fstat
        count = 0
        def mutated(fd):
            nonlocal count
            count += 1
            if count == 2:
                self.path.write_bytes(b'{"revision":22}')
            return real(fd)
        with patch('aco.private_policy_file.os.fstat', side_effect=mutated):
            self.refused()

    def test_unsupported_platform(self):
        self.put()
        with patch('aco.private_policy_file.os.name', 'nt'):
            self.refused()


if __name__ == '__main__':
    unittest.main()
