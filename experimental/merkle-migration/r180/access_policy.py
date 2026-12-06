"""Private service-owned allowlist; invalid policy denies all agents."""
import json, os, stat
from pathlib import Path


def read_agents(path, service):
    try:
        p=Path(path)
        if service<=0 or not p.is_absolute():raise ValueError('invalid policy location')
        d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
        try:
            ds=os.fstat(d)
            if ds.st_uid!=service or stat.S_IMODE(ds.st_mode)!=0o700:raise ValueError('private policy directory required')
            fd=os.open(p.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=d)
            with os.fdopen(fd,'rb') as f:
                s=os.fstat(f.fileno())
                if not stat.S_ISREG(s.st_mode) or s.st_uid!=service or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:raise ValueError('private regular policy required')
                raw=f.read(1025)
            if len(raw)>1024:raise ValueError('policy too large')
        finally:os.close(d)
        data=json.loads(raw)
        if type(data) is not list or len(data)>2 or any(type(a) is not int or not 0<a<2**32-1 or a==service for a in data) or len(set(data))!=len(data):raise ValueError('invalid UID allowlist')
        return frozenset(data)
    except (OSError,ValueError,TypeError):return frozenset()
