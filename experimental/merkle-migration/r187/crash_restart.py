"""R187: authenticated ready receipt and explicit same-boot owner-loss recovery."""
import contextlib, errno, fcntl, hmac, json, os, socket, stat, struct
from pathlib import Path
from fault_restart import State as FaultState, digest, hexhash, require, wrap, unwrap, identity, dead, atomic
from ctxvyr_cognitive.gateway import load
from peer_route import boot, start

READY=b'launcher-ready-r187'
APPROVAL=b'owner-recovery-r187'

def approve_crash(key,body,pin):
    require(hexhash(pin) and hmac.compare_digest(digest(body),pin),'approval digest mismatch')
    return wrap(key,APPROVAL,body)

class State(FaultState):
    def __init__(self,cut,endpoint):
        super().__init__(cut);self.endpoint=Path(endpoint)
    def ready_path(self,b):return self.g.root/('launcher-ready-'+digest(b))
    def socket_stat(self):
        s=(self.endpoint/'cognitive.sock').lstat()
        require(stat.S_ISSOCK(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o666 and s.st_nlink==1,'unsafe broker socket')
        return s
    def record_ready(self,broker):
        self._owned();g=self.g
        with g._lock():
            b=self.read();require(b['owner']==identity() and broker.poll() is None,'owner or broker unavailable')
            path=self.endpoint/'cognitive.sock';s=self.socket_stat()
            pin=dict(pid=broker.pid,start=start(broker.pid),boot=boot(),uid=os.geteuid(),dev=s.st_dev,ino=s.st_ino,path=str(path))
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
                c.settimeout(.2);c.connect(str(path))
                pid,uid,_=struct.unpack('3i',c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                require((pid,uid)==(pin['pid'],pin['uid']),'unexpected broker peer')
            t=self.socket_stat();require((t.st_dev,t.st_ino)==(s.st_dev,s.st_ino) and broker.poll() is None,'broker changed')
            dst=self.ready_path(b);require(not os.path.lexists(dst),'ready already recorded')
            atomic(dst,json.dumps(wrap(g.key,READY,dict(checkpoint=digest(b),head=b['head'],broker=pin)),sort_keys=True).encode())
    @contextlib.contextmanager
    def broker_lock(self):
        fd=os.open(self.endpoint/'broker.lock',os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            s=os.fstat(fd);t=(self.endpoint/'broker.lock').lstat()
            require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1 and (s.st_dev,s.st_ino)==(t.st_dev,t.st_ino),'unsafe broker lock')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield
        finally:os.close(fd)
    def stale_broker(self,pin,remove=False):
        path=self.endpoint/'cognitive.sock'
        require(pin['path']==str(path) and dead(pin),'broker still alive or wrong endpoint')
        with self.broker_lock():
            s=self.socket_stat();require((s.st_dev,s.st_ino)==(pin['dev'],pin['ino']),'broker socket replaced')
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
                c.setblocking(False);require(c.connect_ex(str(path))==errno.ECONNREFUSED,'broker not proven stale')
            with open('/proc/net/unix',encoding='utf-8',errors='surrogateescape') as f:
                header=next(f,'');require('Inode' in header and 'Path' in header,'socket registry unavailable')
                for line in f:
                    fields=line.rstrip('\n').split(maxsplit=7)
                    require(not (len(fields)==8 and fields[7]==str(path)),'broker socket still bound')
            t=self.socket_stat();require((t.st_dev,t.st_ino,t.st_ctime_ns)==(s.st_dev,s.st_ino,s.st_ctime_ns),'broker changed during probe')
            if remove:path.unlink()
    def crash_authorize(self,b,approval):
        require(not os.path.lexists(self.receipt_path(b)) and not os.path.lexists(self.fault_path(b)),'recorded stop requires its own mode')
        receipt=load(self.ready_path(b));body=unwrap(self.g.key,READY,receipt)
        require(set(body)=={'checkpoint','head','broker'} and body['checkpoint']==digest(b) and body['head']==b['head'],'invalid ready receipt')
        a=unwrap(self.g.key,APPROVAL,approval)
        require(set(a)=={'checkpoint','head','receipt','valid_from','expires_at'} and a['checkpoint']==digest(b) and a['head']==b['head'] and a['receipt']==digest(receipt),'approval scope mismatch')
        require(dead(b['owner']) and all(dead(e['pin']) for e in b['engines'].values()),'old owner or engine still alive')
        self.stale_broker(body['broker']);return a,set(b['engines'])
    def reclaim_broker(self,b,approval):
        # Called only after the existing durable group reservation, under owner and registry locks.
        self.crash_authorize(b,approval)
        self.stale_broker(unwrap(self.g.key,READY,load(self.ready_path(b)))['broker'],remove=True)
