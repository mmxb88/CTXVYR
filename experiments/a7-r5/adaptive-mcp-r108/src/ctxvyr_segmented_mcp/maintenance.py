"""Cooperative, nonblocking Linux directory-inode reader/maintenance locks."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path


class MaintenanceBusy(RuntimeError):
    """A conflicting cooperating operation holds the directory lock."""


@contextmanager
def _lock(root, mode):
    root = Path(root).resolve(strict=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise MaintenanceBusy('snapshot operation already in progress') from exc
        yield root
    finally:
        os.close(fd)


def maintenance(root):
    return _lock(root, fcntl.LOCK_EX)


def reading(root):
    return _lock(root, fcntl.LOCK_SH)
