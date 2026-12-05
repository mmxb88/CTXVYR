"""R89 experimental, bounded stdout and cancellation before first byte."""
import collections
import json
import os
import select
import time
from aco.mcp_stdio import _unique, _bad_constant, _valid_json_values, _error
from ctxvyr_adaptive_mcp import DisconnectSafeStdio, PeerWatch
from ctxvyr_adaptive import BudgetExceeded


def parse(raw):
    try:
        obj = json.loads(raw.decode('utf8'), object_pairs_hook=_unique, parse_constant=_bad_constant)
        _valid_json_values(obj)
        return obj if type(obj) is dict else {}
    except (ValueError, UnicodeError, RecursionError):
        return {}


def valid_id(i):
    return (type(i) is str and len(i) <= 64) or (type(i) is int and abs(i) <= 2**53-1)


def cancellation(obj):
    if obj.get('jsonrpc') != '2.0' or obj.get('method') != 'notifications/cancelled' or set(obj) != {'jsonrpc', 'method', 'params'}:
        return None
    p = obj['params']
    if type(p) is not dict or set(p)-{'requestId','reason','_meta'} or not valid_id(p.get('requestId')) or ('reason' in p and type(p['reason']) is not str) or type(p.get('_meta',{})) is not dict:
        return None
    return p['requestId']


class CancelStdio(DisconnectSafeStdio):
    def __init__(self, lookup, wire):
        super().__init__(lookup, wire)
        self.active = None
        self.cancelled = False
        self.bad_frame = False
        self.eof = False
        self.count = 0
        self.pending = collections.deque()
        self.buffer = bytearray()
        self.seen = set()
        self.queued = {}
        self.write_timeout = 1.0

    def _pump(self, block=False):
        # Sole reader; bounded by frame and session caps. No buffered readline.
        while not self.eof and not self.bad_frame and self.count < self.wire.messages:
            if not self.poller.poll(-1 if block and not self.pending else 0):
                return
            data = os.read(self.fd, self.wire.request_bytes + 1 - len(self.buffer))
            if not data:
                self.eof = True
                self.bad_frame = bool(self.buffer)
                return
            self.buffer.extend(data)
            self._drain_buffer()
            if self.bad_frame or (block and self.pending):
                return
            block = block and not self.pending

    def _drain_buffer(self):
        # Process complete buffered frames without requiring further pipe input.
        while b'\n' in self.buffer and self.count < self.wire.messages and not self.bad_frame:
            pos = self.buffer.index(10)+1
            if pos > self.wire.request_bytes:
                self.bad_frame = True; return
            raw = bytes(self.buffer[:pos]); del self.buffer[:pos]
            self.count += 1
            obj = parse(raw)
            if obj.get('method') == 'notifications/cancelled' and 'id' not in obj:
                ident = cancellation(obj)
                if self.active is not None and type(ident) is type(self.active) and ident == self.active:
                    self.cancelled = True
                elif ident is not None and ident in self.queued:
                    self.queued[ident][2] = True
            else:
                ident = obj.get('id')
                duplicate = valid_id(ident) and ident in self.seen
                if valid_id(ident):
                    self.seen.add(ident)
                entry = [raw, duplicate, False]
                if (not duplicate and valid_id(ident) and self.phase == 'ready'
                        and obj.get('jsonrpc') == '2.0'
                        and type(obj.get('method')) is str and obj['method']
                        and obj['method'] != 'initialize'
                        and not set(obj)-{'jsonrpc','id','method','params'}):
                    self.queued[ident] = entry
                self.pending.append(entry)
                if self.active is None:
                    return
        if len(self.buffer) >= self.wire.request_bytes:
            self.bad_frame = True

    def check(self):
        self.peer.check()
        self._drain_buffer()
        self._pump()
        if self.active is not None and self.count >= self.wire.messages:
            self.bad_frame = True
        if self.cancelled or self.bad_frame:
            raise BudgetExceeded('request cancelled or invalid transport')

    def _send(self, writer, data):
        # No buffered writes. Recheck cancellation until the first successful
        # write; after that point a frame cannot be withdrawn. Close on timeout.
        fd = writer.fileno()
        previous = os.get_blocking(fd)
        poller = select.poll()
        poller.register(fd, select.POLLOUT | select.POLLERR | select.POLLHUP)
        deadline = time.monotonic() + self.write_timeout
        offset = 0
        try:
            os.set_blocking(fd, False)
            while offset < len(data):
                if offset == 0 and self.active is not None:
                    try:
                        self.check()
                    except BudgetExceeded:
                        return self.cancelled and not self.bad_frame
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                try:
                    n = os.write(fd, data[offset:])
                except BlockingIOError:
                    poller.poll(max(1, min(20, int(remaining * 1000))))
                    continue
                if n <= 0:
                    return False
                offset += n
            return True
        finally:
            os.set_blocking(fd, previous)

    def serve(self, reader, writer):
        if self.phase == 'closed':
            raise ValueError('session closed')
        self.fd = reader.fileno()
        self.peer = PeerWatch(writer.fileno())
        self.poller = select.poll()
        self.poller.register(self.fd, select.POLLIN | select.POLLHUP | select.POLLERR)
        try:
            while not self.bad_frame:
                if not self.pending:
                    self._drain_buffer()
                if not self.pending:
                    self._pump(block=True)
                if not self.pending or self.bad_frame:
                    break
                entry = self.pending.popleft()
                raw, duplicate, cancelled = entry
                obj = parse(raw)
                ident = obj.get('id')
                if valid_id(ident) and self.queued.get(ident) is entry:
                    del self.queued[ident]
                if cancelled:
                    continue
                self.active = ident if not duplicate and self.phase == 'ready' and obj.get('method') == 'tools/call' and valid_id(ident) else None
                self.cancelled = False
                try:
                    if duplicate:
                        reply = _error(ident,-32600,'Duplicate request ID')
                    else:
                        reply = self.handle(raw)
                    if self.active is not None:
                        try: self.check()
                        except BudgetExceeded: pass
                    if self.bad_frame: break
                    if not self.cancelled and reply is not None:
                        data = json.dumps(reply, ensure_ascii=True, allow_nan=False, separators=(',',':'), sort_keys=True).encode('ascii')+b'\n'
                        if len(data) > self.wire.response_bytes:
                            data = json.dumps(_error(reply.get('id'),-32000,'Response too large'),separators=(',',':')).encode('ascii')+b'\n'
                            if len(data) <= self.wire.response_bytes: self._send(writer,data)
                            break
                        if not self._send(writer,data): break
                finally:
                    self.active = None
        except BrokenPipeError:
            pass
        finally:
            self.phase = 'closed'
