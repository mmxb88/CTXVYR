"""R106 explicit offline cleanup of exact redundant manifest copies.
Requires an exclusively controlled, quiescent trusted snapshot directory.
Not a concurrent publisher lock or power-loss recovery protocol.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from .streaming_snapshot import StreamingSnapshot
from .maintenance import maintenance


def read_manifest(dirfd, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dirfd)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise ValueError('not an owned regular file')
        raw = f.read(16385)
        if len(raw) > 16384:
            raise ValueError('manifest too large')
        return raw, info


def recover(root, project, pin, name, *, apply=False, offline_confirmed=False):
    if not re.fullmatch(r'\.snapshot-[a-z0-9_]{8}', name):
        raise ValueError('invalid temporary basename')
    if not re.fullmatch(r'[0-9a-f]{64}', pin):
        raise ValueError('invalid trusted pin')
    if apply and not offline_confirmed:
        raise ValueError('exclusive offline maintenance confirmation required')
    root = Path(root)
    if not root.is_absolute() or root.is_symlink():
        raise ValueError('invalid root')
    with maintenance(root) as locked_root:
        return _recover_locked(locked_root, project, pin, name, apply)


def _recover_locked(root, project, pin, name, apply):
    with_directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        raw, target = read_manifest(with_directory, 'snapshot.json')
        if hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError('published manifest pin mismatch')
        candidate, info = read_manifest(with_directory, name)
        if candidate != raw:
            raise ValueError('temporary bytes differ; preserve for review')
        shared = (info.st_dev, info.st_ino) == (target.st_dev, target.st_ino)
        if info.st_nlink != (2 if shared else 1) or target.st_nlink != (2 if shared else 1):
            raise ValueError('unexpected hard links')
        StreamingSnapshot(root, project, pin)  # full admission, not only manifest equality
        # Recheck bytes and identities immediately before action. Not a race-proof lock.
        for path, original in [('snapshot.json', target), (name, info)]:
            current, st = read_manifest(with_directory, path)
            if current != raw or (st.st_dev, st.st_ino, st.st_nlink) != (original.st_dev, original.st_ino, original.st_nlink):
                raise ValueError('file changed during review')
        if apply:
            os.unlink(name, dir_fd=with_directory)
            os.fsync(with_directory)
        return dict(status='removed' if apply else 'eligible', name=name, manifest_sha256=pin, shared_inode=shared)
    finally:
        os.close(with_directory)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path); p.add_argument('project'); p.add_argument('pin'); p.add_argument('name')
    p.add_argument('--apply', action='store_true'); p.add_argument('--offline-confirmed', action='store_true')
    a = p.parse_args()
    try:
        print(json.dumps(recover(a.root, a.project, a.pin, a.name, apply=a.apply, offline_confirmed=a.offline_confirmed)))
    except Exception as e:
        p.exit(2, f'Recovery failed ({type(e).__name__}); inspect state before retry.\n')

if __name__ == '__main__': main()
