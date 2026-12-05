"""R103 experimental four-worker full-file SHA-256 checks, streaming admission."""
from concurrent.futures import ThreadPoolExecutor
from . import parallel_snapshot as prior
from .streaming_snapshot import StreamingSnapshot


class FourWorkerSnapshot(StreamingSnapshot):
    def check(self):
        def check_inventory():
            if (prior.sha(self.root/'snapshot.json') != self.pin
                    or prior.inventory(self.root,self.project,len(self.paths)) != self.paths):
                raise ValueError('snapshot inventory changed')
        check_inventory()
        # All files, including unrequested segments. Workers join before SQLite lookup.
        with ThreadPoolExecutor(max_workers=4) as pool:
            hashes = list(pool.map(prior.sha,self.paths))
        if hashes != [e['sha256'] for e in self.manifest['segments']]:
            raise ValueError('snapshot segment changed')
        check_inventory()
