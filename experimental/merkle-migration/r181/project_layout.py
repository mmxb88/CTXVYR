"""R181: fresh Linux project directories with disjoint service and agent UIDs."""
import json, os, re, stat, sys
from pathlib import Path


def validate(projects):
    if type(projects) is not list or not 1 <= len(projects) <= 16:
        raise ValueError('one to sixteen projects required')
    names, identities = set(), set()
    for p in projects:
        if type(p) is not dict or set(p) != {'project', 'service_uid', 'agent_uids'}:
            raise ValueError('invalid project fields')
        name, service, agents = p['project'], p['service_uid'], p['agent_uids']
        if type(name) is not str or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', name) or name in names:
            raise ValueError('invalid or duplicate project')
        if type(agents) is not list or not 1 <= len(agents) <= 2:
            raise ValueError('one or two agents required')
        for uid in [service, *agents]:
            if type(uid) is not int or not 0 < uid < 2**32-1 or uid in identities:
                raise ValueError('all identities must be distinct nonroot UIDs')
            identities.add(uid)
        names.add(name)


def provision(root, projects):
    """Allocate a NEW tree only. A failed partial tree stays inaccessible to agents."""
    validate(projects)
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise ValueError('Linux root operator required')
    root = Path(root)
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError('canonical absolute root required')
    for parent in root.parents:
        s = parent.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or (s.st_mode & 0o022 and not s.st_mode & stat.S_ISVTX):
            raise ValueError('trusted root-owned ancestors required')
    root.mkdir(mode=0o700, exist_ok=False)
    root.chmod(0o700)
    for p in projects:
        base = root / p['project']; base.mkdir(mode=0o755); base.chmod(0o755)
        private = base / 'private'; private.mkdir(mode=0o700); private.chmod(0o700)
        public = base / 'endpoint'; public.mkdir(mode=0o755); public.chmod(0o755)
        acl = private / 'agents.json'
        fd = os.open(acl, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(json.dumps(p['agent_uids']).encode()); f.flush(); os.fsync(f.fileno())
            os.fchmod(f.fileno(), 0o600); os.fchown(f.fileno(), p['service_uid'], p['service_uid'])
        os.chown(private, p['service_uid'], p['service_uid'])
        os.chown(public, p['service_uid'], p['service_uid'])
    root.chmod(0o755)


if __name__ == '__main__':
    if len(sys.argv) != 3: raise SystemExit('usage: project_layout.py ROOT MANIFEST.json')
    provision(sys.argv[1], json.loads(Path(sys.argv[2]).read_text()))
