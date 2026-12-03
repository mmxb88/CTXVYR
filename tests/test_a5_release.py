"""Installed a5 identity and a4 rollback, outside the source tree."""
import ast
import hashlib
import os
from pathlib import Path
import zipfile
import unittest
import aco
from tests import test_a3_release as previous
from aco.journal import canonical


class A5ReleaseTests(previous.A3ReleaseTests):
    def test_pinned_module_delta(self):
        wheel = Path(os.environ['ACO_WHEEL'])
        self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(),
                         '04779b0c810d8898083ca9f537b9ea2b793072196dbdd3181ee28eb8b5eb19b3')
        self.assertEqual(hashlib.sha256(Path(os.environ['ACO_RELEASE_A4_WHEEL']).read_bytes()).hexdigest(),
                         'bfd5410dbf299b7554c9016e96247e4bdececca94db53fe15edf4240fedbf29c')
        with zipfile.ZipFile(wheel) as a5, zipfile.ZipFile(os.environ['ACO_RELEASE_A4_WHEEL']) as a4:
            names = {n for n in a5.namelist() if n.startswith('aco/') and n.endswith('.py')}
            old = {n for n in a4.namelist() if n.startswith('aco/') and n.endswith('.py')}
            self.assertEqual(len(names), 42)
            self.assertEqual(names-old, set())
            self.assertEqual(old-names, set())
            self.assertEqual({n for n in old if a4.read(n)!=a5.read(n)},
                             {'aco/claim_support.py','aco/source_trust.py','aco/claim_quarantine.py','aco/exchange_trust.py'})
            installed = Path(aco.__file__).resolve().parent
            self.assertEqual({p.name for p in installed.glob('*.py')}, {Path(n).name for n in names})
            for n in names:
                raw = a5.read(n)
                self.assertEqual(raw, (installed/Path(n).name).read_bytes())
                ast.parse(raw.decode('utf-8'), filename=n, feature_version=(3,10))

    def test_valid_wire_and_rollback(self):
        raw = ''.join(canonical(f)+'\n' for f in (self.init,self.ready,self.lookup)).encode()
        a4 = self.invoke('ACO_RELEASE_A4_CLI',raw)
        self.assertEqual(self.invoke('ACO_INSTALLED_CLI',raw),a4)
        self.assertEqual(self.invoke('ACO_RELEASE_A4_CLI',raw),a4)

    def test_installed_hardening(self):
        raw = b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"_meta":{"x":1e999}}}\n{"jsonrpc":"2.0","id":2,"method":"ping","result":{}}\n{"jsonrpc":"2.0","id":3,"method":"ping"}\n'
        self.assertEqual(self.invoke('ACO_INSTALLED_CLI',raw),self.invoke('ACO_RELEASE_A4_CLI',raw))
        import json
        replies = [json.loads(line) for line in self.invoke('ACO_INSTALLED_CLI',raw).splitlines()]
        self.assertEqual([r['error']['code'] for r in replies[:2]],[-32700,-32600])
        self.assertEqual(replies[2]['result'],{})
