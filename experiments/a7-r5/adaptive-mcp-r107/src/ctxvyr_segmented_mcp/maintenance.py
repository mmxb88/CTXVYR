"""Cooperative, nonblocking Linux directory-inode maintenance lock."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path


class MaintenanceBusy(RuntimeError):
    """Another cooperating maintenance operation holds the directory lock."""


@contextmanager
def maintenance(root):
    root = Path(root).resolve(strict=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise MaintenanceBusy('snapshot maintenance already in progress') from exc
        yield root
    finally:
        # Closing releases the lock, also on process death. No lock-file unlink.
        os.close(fd)
