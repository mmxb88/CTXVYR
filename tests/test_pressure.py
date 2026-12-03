import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from aco.chunked import SliceCaps
from aco.pressure import PressureGate, PressurePolicy, Sample, adaptive_step, sample_psi
from tests import test_chunked_unified as fixtures


class PressureTests(unittest.TestCase):
    def setUp(self):
        self.g = PressureGate(PressurePolicy(100, 300, 800, 2, 20, 5))
        self.t = 0

    def observe(self, cpu=0, memory=0):
        self.t += 2
        return self.g.observe(Sample(self.t, self.t, cpu, memory), self.t)

    def test_hysteresis_and_memory_critical(self):
        self.assertEqual([self.observe() for _ in range(4)], ['critical','constrained','constrained','normal'])
        self.assertEqual(self.observe(memory=800), 'critical')
        self.assertEqual(self.observe(cpu=300), 'critical')
        self.assertEqual(self.observe(), 'critical')
        self.assertEqual(self.observe(), 'constrained')
        self.assertEqual(self.observe(cpu=200), 'constrained')
        self.assertEqual(self.observe(), 'constrained')
        self.assertEqual(self.observe(), 'normal')
        self.assertEqual(self.observe(cpu=300), 'constrained')

    def test_stale_repeat_reversal_and_span(self):
        for _ in range(4): self.observe()
        self.assertEqual(self.g.observe(Sample(8,8,0,0),8), 'critical')
        self.assertEqual(self.g.observe(Sample(9,9,0,0),30), 'critical')
        self.assertEqual(self.g.observe(Sample(31,37,0,0),37), 'critical')
        self.assertEqual(self.g.observe(Sample(31,31,0,0),31), 'critical')
        self.assertEqual(self.g.observe(Sample(38,38,0,0),38), 'critical')
        self.assertEqual(self.g.observe(Sample(39,39,0,0),39), 'constrained')

    def test_invalid_observation_and_policy(self):
        for s in (None, Sample(1,1,True,0), Sample(1,1,10001,0), Sample(1,2,0,0)):
            self.assertEqual(self.g.observe(s,1), 'critical')
        with self.assertRaises(ValueError): PressurePolicy(1,1,3,2,10,2)
        with self.assertRaises(ValueError): PressurePolicy(0,1,3,True,10,2)

    def test_passive_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('cpu','memory'):
                (root/(name+'.pressure')).write_bytes(b'some avg10=2.34 avg60=0.00 avg300=0.00 total=10\n')
            self.assertEqual(sample_psi(root,clock=iter([1,2]).__next__),Sample(1,2,234,234))
            (root/'cpu.pressure').write_bytes(b'x'*1025)
            with self.assertRaises(ValueError): sample_psi(root,clock=lambda:1)
            (root/'cpu.pressure').unlink()
            with self.assertRaises(OSError): sample_psi(root,clock=lambda:1)

    def test_admission_and_caps(self):
        e = Mock(); caps = SliceCaps(5,1000,5000,100,20000)
        def call(reader):
            self.t += 2
            return adaptive_step(e,None,gate=self.g,reader=reader,clock=lambda:self.t,
                constrained_rows=2,constrained_bytes=2000,current_caps=caps,loop_caps=caps,context_bytes=123)
        self.assertTrue(call(lambda:Sample(self.t,self.t,0,0))['suspended'])
        e.step.assert_not_called()
        self.assertFalse(call(lambda:Sample(self.t,self.t,0,0))['suspended'])
        self.assertEqual(e.step.call_args.kwargs['current_caps'],SliceCaps(2,1000,2000,100,20000))
        self.assertEqual(e.step.call_args.kwargs['context_bytes'],123)
        def missing(): raise OSError('missing PSI')
        self.assertTrue(call(missing)['suspended'])
        self.assertEqual(e.step.call_count,1)

    def test_real_chunked_engine_resume_and_parity(self):
        f = fixtures.ChunkedUnifiedTests(); f.setUp(); self.addCleanup(f.doCleanups)
        expected = f.oracle()
        for cpu in (0,0,800,0,0,0,0,0,0,0):
            self.t += 2
            r = adaptive_step(f.u,f.j,gate=self.g,reader=lambda:Sample(self.t,self.t,cpu,0),clock=lambda:self.t,
                constrained_rows=1,constrained_bytes=10000,**f.opts)
            if r['suspended']:
                self.assertIsNone(r['result'])
            elif r['result']['complete']:
                import json
                self.assertEqual(json.loads(r['result']['report']),expected)
                return
        self.fail('did not resume to completion')
