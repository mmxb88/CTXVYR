"""R113 experimental reusable-buffer SHA-256; no integrity shortcut."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from hashlib import sha256
from threading import Event
from ctxvyr_segmented_mcp.interruptible import InterruptibleSnapshot, _callback, BLOCK, POLL
from ctxvyr_segmented_mcp.segmented import sha, inventory


def digest(path, stop):
    h = sha256()
    buf = bytearray(BLOCK)
    view = memoryview(buf)
    with path.open('rb', buffering=0) as f:
        while not stop.is_set():
            n = f.readinto(buf)
            if not n:
                return h.hexdigest()
            h.update(view[:n])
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
                check()
                done, pending = wait(pending, timeout=POLL, return_when=FIRST_COMPLETED)
                for future in done:
                    future.result()
            check()
            return [f.result() for f in futures]
        finally:
            stop.set()
            for future in futures:
                future.cancel()


class BufferedSnapshot(InterruptibleSnapshot):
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
