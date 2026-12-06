"""R118: in-process single-flight audit for one explicitly shared frozen scope."""
import threading
import time
from ctxvyr_segmented_mcp.maintenance import reading
from audited_mcp import read_json
from disk_merkle import DiskIndex
from interruptible_audit import audit, AuditInterrupted
from merkle_map import manifest_pin


class SharedGate:
    def __init__(self, c, clock=time.monotonic):
        self.c = c.copy()
        self.clock = clock
        self.cv = threading.Condition()
        self.running = False
        self.failed = False
        self.audits = 0
        self.deadline = 0
        with reading(c['index']), reading(c['source']):
            self.receipt = read_json(c['index']/'audit.json', 32768)
            if manifest_pin(self.receipt) != c['audit_sha256']:
                raise ValueError('receipt pin')
            self.projection = self.receipt['projection']
            self.pin = manifest_pin(self.projection)
            if self.projection['project'] != c['project'] or self.projection['as_of'] != c['as_of']:
                raise ValueError('projection scope')
            with DiskIndex(c['index'], self.projection, self.pin):
                pass
            self.ensure()

    def ensure(self, check=lambda: None):
        # Each caller holds both shared directory locks. Only its own thread
        # may poll its cancellation/transport callback. No persistent receipt.
        while True:
            check()
            with self.cv:
                if self.failed:
                    raise ValueError('audit latched')
                if self.running:
                    self.cv.wait(timeout=0.002)
                    continue
                if self.audits and self.clock() < self.deadline:
                    return
                self.running = True
                break
        try:
            if not audit(self.c['index'], self.receipt, self.c['audit_sha256'], self.c['source'], check):
                raise ValueError('audit refused')
            completed = self.clock()
        except BaseException as exc:
            with self.cv:
                if not isinstance(exc, AuditInterrupted):
                    self.failed = True
                self.running = False
                self.cv.notify_all()
            raise
        with self.cv:
            self.audits += 1
            self.deadline = completed + self.c['audit_interval_seconds']
            self.running = False
            self.cv.notify_all()

    def lookup(self, keys, check=lambda: None):
        denied = dict(status='unavailable', response=None, action_authorized=False, reason='verification')
        try:
            with reading(self.c['index']), reading(self.c['source']):
                self.ensure(check)
                with DiskIndex(self.c['index'], self.projection, self.pin) as d:
                    result = d.lookup(self.c['project'], self.c['as_of'], keys)
                if result['status'] != 'accepted':
                    return denied
                check()
                self.ensure(check)
                return result
        except Exception:
            return denied
