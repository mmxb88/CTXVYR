"""R111 prototype: cooperative block hashing, owner-only transport polling."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextvars import ContextVar
from hashlib import sha256
from threading import Event
from ctxvyr_segmented_mcp.shared_snapshot import SharedSnapshot
from ctxvyr_segmented_mcp.segmented import sha, inventory

BLOCK = 256 * 1024
POLL = 0.002
_callback = ContextVar('r111_owner_callback', default=lambda: None)


def digest(path, stop):
    h = sha256()
    with path.open('rb') as f:
        while not stop.is_set():
            block = f.read(BLOCK)
            if not block:
                return h.hexdigest()
            h.update(block)
    raise RuntimeError('hash stopped')


def all_digests(paths, check):
    stop = Event()
    check()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = []
        try:
            for path in paths:
                futures.append(pool.submit(digest, path, stop))
            pending = set(futures)
            while pending:
                check()  # only the request owner may poll the transport
                done, pending = wait(pending, timeout=POLL, return_when=FIRST_COMPLETED)
                for future in done:
                    future.result()  # propagate worker I/O errors immediately
            check()
            return [f.result() for f in futures]
        finally:
            stop.set()
            for future in futures:
                future.cancel()
            # Executor context joins every running worker before releasing lock.


class InterruptibleSnapshot(SharedSnapshot):
    def lookup(self, as_of, keys, check=lambda: None):
        token = _callback.set(check)
        try:
            return super().lookup(as_of, keys, check)
        finally:
            _callback.reset(token)

    def check(self):
        check = _callback.get()
        def check_inventory():
            check()
            if (sha(self.root/'snapshot.json') != self.pin
                    or inventory(self.root,self.project,len(self.paths)) != self.paths):
                raise ValueError('snapshot inventory changed')
        check_inventory()
        hashes = all_digests(self.paths, check)
        if hashes != [e['sha256'] for e in self.manifest['segments']]:
            raise ValueError('snapshot segment changed')
        check_inventory()
