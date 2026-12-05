import importlib.metadata as md
import unittest
from pathlib import Path
import ctxvyr_adaptive_mcp as m

class Tests(unittest.TestCase):
    def test_exports(self):
        self.assertEqual(set(m.__all__), {'DisconnectSafeStdio','CancellableSupervisor','PeerWatch','PeerClosed'})
        self.assertTrue(all(callable(getattr(m, k)) for k in m.__all__))
    def test_install(self):
        self.assertIn('site-packages',str(Path(m.__file__).resolve()))
        self.assertEqual(m.__version__,md.version('ctxvyr-adaptive-mcp'))
    def test_pins(self):
        self.assertEqual(md.version('ctxvyr'),'0.1.0a7')
        self.assertEqual(md.version('ctxvyr-router'),'0.1.0a1')
        self.assertEqual(md.version('ctxvyr-adaptive-sdk'),'0.1.0a1')
