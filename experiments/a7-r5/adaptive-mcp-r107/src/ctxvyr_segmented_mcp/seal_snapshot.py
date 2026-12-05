"""Publish an admitted frozen snapshot manifest without replacing an existing one.
Trusted local Linux filesystem and quiescent input required; not a write transaction.
"""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile
from aco.journal import canonical
from .streaming_snapshot import inspect_streaming
from .maintenance import maintenance


def seal_snapshot(root, project, count):
    with maintenance(root) as locked_root:
        return _seal_locked(locked_root, project, count)


def _seal_locked(root, project, count):
    target = root / 'snapshot.json'
    if os.path.lexists(target):
        raise FileExistsError(target)
    data = inspect_streaming(root, project, count)
    raw = (canonical(data) + '\n').encode('ascii')
    # Temporary file on the same filesystem; only complete bytes become visible.
    fd, name = tempfile.mkstemp(prefix='.snapshot-', dir=root)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(name, target, follow_symlinks=False)  # no replacement, even on race
    finally:
        os.unlink(name)
    dirfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('project')
    parser.add_argument('segments', type=int)
    args = parser.parse_args()
    try:
        print(seal_snapshot(args.root, args.project, args.segments))
    except Exception:
        print('Snapshot sealing failed; inspect destination before any retry.', file=sys.stderr)
        return 2
    return 0
