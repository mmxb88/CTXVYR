"""R102 bounded-memory admission of trusted frozen constraint snapshots."""
from contextlib import ExitStack
from heapq import merge
from pathlib import Path
import json
from aco.journal import Journal, instant
from aco.mcp_stdio import _unique, _bad_constant
from .segmented import inventory, bucket, sha
from .parallel_snapshot import ParallelSnapshot


def inspect_streaming(root, project, count):
    paths = inventory(root, project, count)
    hashes = [sha(p) for p in paths]
    rows = []
    with ExitStack() as stack:
        journals = []
        for p in paths:
            j = stack.enter_context(Journal.open_readonly(p.parent, project))
            j._db.execute('PRAGMA cache_size=-128')
            j._db.execute('BEGIN')
            journals.append(j)
        # SQLite BINARY order of valid UTF-8 text is Unicode codepoint order.
        # Explicit byte sort key also checks the assumed ordering of each input.
        def ids(j):
            last = None
            for (ident,) in j._db.execute('SELECT id FROM events ORDER BY id COLLATE BINARY'):
                if type(ident) is not str:
                    raise ValueError('invalid identifier')
                key = ident.encode('utf8')
                if last is not None and key <= last:
                    raise ValueError('invalid local ID ordering or duplicate')
                last = key
                yield key
        previous = None
        total = 0
        for ident in merge(*(ids(j) for j in journals)):
            if previous is not None and ident <= previous:
                raise ValueError('duplicate global ID')
            previous = ident
            total += 1
        for i, j in enumerate(journals):
            cursor = j._db.execute('SELECT cursor FROM checkpoints ORDER BY ordinal DESC LIMIT 1').fetchone()
            n = j._db.execute('SELECT COUNT(*), COALESCE(MAX(seq),0) FROM events').fetchone()
            if cursor != (n[1],) or n[0] != n[1]:
                raise ValueError('invalid checkpoint extent')
            previous = None
            seen = 0
            for row in j._db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events ORDER BY business_key,version'):
                _, e = j._decode(row)
                if e['kind'] != 'constraint' or e['evidence'] or bucket(e['key'], count) != i:
                    raise ValueError('unsupported event or segment mismatch')
                if previous is None or previous['key'] != e['key']:
                    if e['version'] != 1 or e['supersedes'] is not None:
                        raise ValueError('invalid first revision')
                elif e['version'] != previous['version']+1 or e['supersedes'] != previous['id'] or instant(e['at']) < instant(previous['at']):
                    raise ValueError('invalid revision lineage')
                previous = e
                seen += 1
            if seen != n[0]:
                raise ValueError('event scan count mismatch')
            rows.append(dict(index=i, sha256=hashes[i], events=seen))
        if total != sum(r['events'] for r in rows):
            raise ValueError('global ID count mismatch')
        # Read transactions close with their connections. Hash all files again
        # while transactions are still held; no cross-file atomicity claimed.
        if inventory(root, project, count) != paths or [sha(p) for p in paths] != hashes:
            raise ValueError('segment changed during admission')
    return dict(schema='r98-constraint-snapshot-v1', project=project, count=count, segments=rows)


class StreamingSnapshot(ParallelSnapshot):
    def __init__(self, root, project, manifest_sha):
        self.root = Path(root).resolve(strict=True)
        p = self.root/'snapshot.json'
        if p.is_symlink() or not p.is_file():
            raise ValueError('invalid manifest')
        with p.open('rb') as f:
            raw = f.read(16385)
        from hashlib import sha256
        if len(raw) > 16384 or sha256(raw).hexdigest() != manifest_sha:
            raise ValueError('manifest pin mismatch')
        self.manifest = json.loads(raw.decode('ascii'), object_pairs_hook=_unique, parse_constant=_bad_constant)
        count = self.manifest['count']
        if self.manifest != inspect_streaming(self.root, project, count) or sha(p) != manifest_sha:
            raise ValueError('snapshot mismatch')
        self.project = project
        self.paths = inventory(self.root, project, count)
        self.pin = manifest_sha
