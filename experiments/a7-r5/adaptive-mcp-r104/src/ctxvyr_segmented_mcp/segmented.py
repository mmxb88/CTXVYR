"""R98 read-only key-affinity snapshot prototype, constraint-only, trusted host."""
import hashlib
import json
import re
from pathlib import Path
from aco.journal import Journal, instant, canonical
from aco.mcp_stdio import _unique, _bad_constant
from ctxvyr_router.host_sdk import ReadOnlyClient
from ctxvyr_local_mcp.direct_launcher import retrieve_direct


def bucket(key, count):
    return int.from_bytes(hashlib.sha256(key.encode('utf8')).digest()[:8], 'big') % count


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def filename(project):
    return hashlib.sha256(project.encode('utf8')).hexdigest()+'.sqlite3'


def inventory(root, project, count):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', project) or type(count) is not int or not 2 <= count <= 32:
        raise ValueError('invalid snapshot scope')
    paths = []
    for i in range(count):
        folder = root / f'segment-{i:02d}'
        p = folder / filename(project)
        if folder.is_symlink() or p.is_symlink() or not p.is_file() or set(folder.iterdir()) != {p}:
            raise ValueError('invalid segment inventory')
        paths.append(p)
    return paths


def inspect(root, project, count):
    """Validate key affinity and constraint lineage, under immutable-source assumption."""
    ids = set()
    rows = []
    for i, p in enumerate(inventory(root, project, count)):
        before = sha(p)
        with Journal.open_readonly(p.parent, project) as j:
            cursor = j._db.execute('SELECT cursor FROM checkpoints ORDER BY ordinal DESC LIMIT 1').fetchone()
            n = j._db.execute('SELECT COUNT(*), COALESCE(MAX(seq),0) FROM events').fetchone()
            if cursor != (n[1],) or n[0] != n[1]:
                raise ValueError('invalid checkpoint extent')
            previous = None
            for row in j._db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events ORDER BY business_key,version'):
                _, e = j._decode(row)
                if e['kind'] != 'constraint' or e['evidence'] or bucket(e['key'], count) != i or e['id'] in ids:
                    raise ValueError('unsupported event or segment mismatch')
                ids.add(e['id'])
                if previous is None or previous['key'] != e['key']:
                    if e['version'] != 1 or e['supersedes'] is not None:
                        raise ValueError('invalid first revision')
                elif e['version'] != previous['version']+1 or e['supersedes'] != previous['id'] or instant(e['at']) < instant(previous['at']):
                    raise ValueError('invalid revision lineage')
                previous = e
        if sha(p) != before:
            raise ValueError('segment changed during admission')
        rows.append(dict(index=i, sha256=before, events=n[0]))
    return dict(schema='r98-constraint-snapshot-v1',project=project,count=count,segments=rows)


def seal(root, project, count):
    root = Path(root).resolve(strict=True)
    data = inspect(root, project, count)
    path = root/'snapshot.json'
    with path.open('x',encoding='ascii') as f:
        f.write(canonical(data)+'\n')
    return sha(path)


class Snapshot:
    def __init__(self, root, project, manifest_sha):
        self.root = Path(root).resolve(strict=True)
        p = self.root/'snapshot.json'
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 16384 or sha(p) != manifest_sha:
            raise ValueError('manifest pin mismatch')
        self.manifest = json.loads(p.read_text(encoding='ascii'), object_pairs_hook=_unique, parse_constant=_bad_constant)
        count = self.manifest['count']
        if self.manifest != inspect(self.root, project, count):
            raise ValueError('snapshot mismatch')
        self.project = project
        self.paths = inventory(self.root, project, count)
        self.pin = manifest_sha

    def check(self):
        # Full digest checks, intentionally conservative. Not a cross-file transaction.
        if sha(self.root/'snapshot.json') != self.pin or inventory(self.root,self.project,len(self.paths)) != self.paths:
            raise ValueError('snapshot inventory changed')
        for p, entry in zip(self.paths,self.manifest['segments']):
            if sha(p) != entry['sha256']:
                raise ValueError('snapshot segment changed')

    def lookup(self, as_of, keys, check=lambda: None):
        def deny(reason):
            return dict(status='unavailable',response=None,action_authorized=False,reason=reason)
        try:
            if type(keys) is not list or not 1 <= len(keys) <= 16 or any(type(k) is not str or not k.strip() or len(k)>128 for k in keys) or len(set(keys))!=len(keys):
                return deny('scope')
            instant(as_of)
            self.check();check()
            groups = {}
            for k in keys:
                groups.setdefault(bucket(k,len(self.paths)),[]).append(k)
            merged = {}
            for i, group in groups.items():
                check()
                result=retrieve_direct(ReadOnlyClient(self.paths[i].parent,self.project),as_of,group,check)
                if result['status']!='accepted' or result['action_authorized'] is not False:
                    return deny('full_verification')
                for row in result['response']['results']:
                    merged[row['key']]=row
            self.check();check()
            if set(merged)!=set(keys):
                return deny('full_verification')
            return dict(status='accepted',response=dict(results=[merged[k] for k in keys],action_authorized=False),action_authorized=False)
        except Exception:
            return deny('execution')
