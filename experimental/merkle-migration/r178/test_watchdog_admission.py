"""R178 deterministic admission boundary tests; integration is separate."""
import contextlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from ctxvyr_watchdog import watchdog as w

class Clock:
    def __init__(self):self.now=100.
    def monotonic(self):return self.now
    def monotonic_ns(self):return int(self.now*1e9)
    def sleep(self,n):self.now+=n

class Tests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.state={'status':'ready','completed_ns':100_000_000_000}
        self.sessions=[];self.reservations=0;self.delay=(.65,.10);self.listing={'tools':[{'name':'adaptive_lookup'}]};self.on_call=lambda:None
        self.s=object.__new__(w.Proactive);self.s.timeout=5;self.s.c={'audit_interval_seconds':2};self.s.root=None;self.s.common=[];self.s.reader=None;self.s.reader_starts=0;self.s.reader_calls=99
        self.s.probe=SimpleNamespace(state=lambda:dict(self.state));self.s.child_prefix=self.reserve
        for p in (patch.object(w,'time',self.clock),patch.object(w,'Session',self.session),patch.object(w,'shared_state',lambda _:contextlib.nullcontext())):
            p.start();self.addCleanup(p.stop)
    def reserve(self,role):self.assertEqual(role,'reader');self.reservations+=1;return []
    def session(self,command,timeout):
        outer=self
        class Session:
            closed=False
            def __init__(self):self.timeout=timeout
            def advance(self,n):
                outer.clock.now+=n
                if n>self.timeout:raise TimeoutError('mock timeout')
            def initialize(self,version):outer.assertEqual(version,'2025-06-18');self.advance(outer.delay[0])
            def call(self,method):outer.assertEqual(method,'tools/list');self.advance(outer.delay[1]);outer.on_call();return outer.listing
            def close(self):self.closed=True
        out=Session();self.sessions.append(out);return out
    def refused(self,exception):
        with self.assertRaises(exception):self.s.connect()
        self.assertIsNone(self.s.reader);self.assertEqual(self.s.timeout,5);self.assertEqual(self.s.reader_starts,0)
        self.assertTrue(all(x.closed for x in self.sessions))
    def test_delayed_handshake(self):
        self.s.connect();self.assertEqual(self.reservations,1);self.assertIs(self.s.reader,self.sessions[0]);self.assertEqual(self.s.reader.timeout,5);self.assertEqual(self.s.reader_calls,0);self.assertEqual(self.s.reader_starts,1)
    def test_combined_deadline(self):
        self.delay=(.8,.6);self.refused(TimeoutError);self.assertEqual(self.reservations,1)
    def test_bad_inventory(self):
        self.listing={'tools':[{'name':'wrong'}]};self.refused(w.RecoveryRefused);self.assertEqual(self.reservations,1)
    def test_paginated_inventory(self):
        self.listing['nextCursor']='extra';self.refused(w.RecoveryRefused)
    def test_failed_audit(self):
        self.state['status']='failed';self.refused(w.RecoveryRefused);self.assertEqual(self.reservations,0)
    def test_stale_audit(self):
        self.state['completed_ns']=90_000_000_000;self.refused(w.RecoveryRefused);self.assertEqual(self.reservations,0)
    def test_expired_after_handshake(self):
        self.on_call=lambda:self.state.update(completed_ns=90_000_000_000);self.refused(w.RecoveryRefused);self.assertEqual(self.reservations,1)
    def test_short_audit_window(self):
        self.s.c['audit_interval_seconds']=1;self.delay=(.4,.2);self.s.connect();self.assertEqual(self.s.reader_starts,1)
    def test_short_window_timeout(self):
        self.s.c['audit_interval_seconds']=1;self.delay=(.5,.3);self.refused(TimeoutError)
    def test_no_retry_on_spawn_blocking_error(self):
        def fail(*_):raise BlockingIOError('spawn failed')
        with patch.object(w,'Session',fail):self.refused(BlockingIOError)
        self.assertEqual(self.reservations,1)
    def test_reservation_exhausts_deadline(self):
        def reserve(role):self.reservations+=1;self.clock.now+=2;return []
        self.s.child_prefix=reserve;self.refused(TimeoutError);self.assertEqual(len(self.sessions),0);self.assertEqual(self.reservations,1)
    def test_outer_deadline(self):
        self.s.timeout=.5;self.delay=(.4,.2)
        with self.assertRaises(TimeoutError):self.s.connect()
        self.assertEqual(self.s.timeout,.5);self.assertIsNone(self.s.reader);self.assertTrue(self.sessions[0].closed)

if __name__=='__main__':unittest.main(verbosity=2)
