"""R99 full SHA-256 snapshot checks, at most two hashing threads."""
from concurrent.futures import ThreadPoolExecutor
from .segmented import Snapshot, inventory, sha


class ParallelSnapshot(Snapshot):
    def check(self):
        def check_inventory():
            if sha(self.root/'snapshot.json') != self.pin or inventory(self.root,self.project,len(self.paths)) != self.paths:
                raise ValueError('snapshot inventory changed')
        check_inventory()
        # All files, including unrequested segments; join all workers before lookup.
        with ThreadPoolExecutor(max_workers=2) as pool:
            hashes = list(pool.map(sha, self.paths))
        if hashes != [e['sha256'] for e in self.manifest['segments']]:
            raise ValueError('snapshot segment changed')
        check_inventory()
