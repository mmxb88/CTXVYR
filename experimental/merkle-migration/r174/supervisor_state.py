"""R174 atomic two-generation recovery: authenticated checkpoint and one fresh approval.
Trusted service UID, cooperative registry writers. Never adopt a live orphan.
"""
import contextlib, fcntl, hashlib, hmac, json, os, signal, stat, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.admission import tag, number
from ctxvyr_cognitive.dependencies import digest, hexhash
from ctxvyr_cognitive.gateway import load
from ctxvyr_cognitive.selector import require
from ctxvyr_service.stale_socket import service_lock, reclaim
from ctxvyr_watchdog.watchdog import prefix
from cutover import config_pin
from generation_lease import Leases
from peer_route import boot, start, capture, endpoint, seal, verify
from update_catalog import atomic

DOMAIN=b'supervisor-state-r174'
APPROVAL=b'supervisor-resume-r174'
FIELDS={'project','head','owner','route','engines'}
FLAGS=('--socket-dir','--config','--coordinator','--epoch','--limit')

def identity():
    return dict(pid=os.getpid(),start=start(os.getpid()),boot=boot(),uid=os.geteuid())

def dead(pin):
    require(pin['boot']==boot() and pin['uid']==os.geteuid(),'different boot or uid')
    try:parts=Path(f"/proc/{pin['pid']}/stat").read_text().rsplit(')',1)[1].split()
    except FileNotFoundError:return True
    # A reused PID is not our old process; never signal it.
    return int(parts[19])!=pin['start'] or parts[0]=='Z'

def wrap(key,domain,body):return {'body':body,'mac':tag(key,domain,body)}
def unwrap(key,domain,obj):
    require(type(obj) is dict and set(obj)=={'body','mac'} and type(obj['body']) is dict and hexhash(obj['mac']),'invalid envelope')
    require(hmac.compare_digest(obj['mac'],tag(key,domain,obj['body'])),'authentication failed')
    return obj['body']

def approve(key,body,approved_digest):
    require(hexhash(approved_digest) and hmac.compare_digest(digest(body),approved_digest),'approval digest mismatch')
    return wrap(key,APPROVAL,body)

class State:
    def __init__(self,cut):
        self.cut=cut;self.g=cut.g;self.path=self.g.root/'supervisor.json';self.fd=None
    @contextlib.contextmanager
    def own(self):
        require(self.fd is None,'already owned')
        fd=os.open(self.g.root/'supervisor.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,0o600)
        try:
            self.g._private(os.fstat(fd),stat.S_ISREG);require(os.fstat(fd).st_nlink==1,'unsafe owner lock')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);self.fd=fd;yield self
        finally:self.fd=None;os.close(fd)
    def _owned(self):require(self.fd is not None,'ownership lock required')
    def read(self):
        b=unwrap(self.g.key,DOMAIN,load(self.path));require(set(b)==FIELDS and b['project']==self.g.project,'invalid checkpoint')
        require(type(b['owner']) is dict and set(b['owner'])=={'pid','start','boot','uid'},'invalid owner')
        engines=b['engines'];require(type(engines) is dict and 1<=len(engines)<=2 and b['route']['config'] in engines,'invalid engines')
        for name,e in engines.items():
            require(set(e)=={'pin','spec'} and type(e['spec']) is list and len(e['spec'])==10 and tuple(e['spec'][::2])==FLAGS,'invalid spec')
            pin,spec=e['pin'],e['spec']
            require(spec[1]==pin['directory'] and spec[3]==name and config_pin(name)==pin['config_sha256'],'checkpoint mismatch')
        require(len({e['pin']['directory'] for e in engines.values()})==len(engines) and len({e['pin']['pid'] for e in engines.values()})==len(engines) and len({e['spec'][5] for e in engines.values()})==len(engines),'duplicate engine identity')
        require(engines[b['route']['config']]['pin']['config_sha256']==b['route']['config_sha256'],'active pin mismatch')
        return b
    def _write(self,b):atomic(self.path,json.dumps(wrap(self.g.key,DOMAIN,b),sort_keys=True).encode())
    def checkpoint(self,manager):
        self._owned();g=self.g
        with g._lock():
            require(not os.path.lexists(self.path),'checkpoint already exists')
            s=g._read();r,_=self.cut._validate(s);name=r['config']
            require(name in manager.engines and 1<=len(manager.engines)<=2 and not manager.failed and not manager.retired,'active engine required')
            engines={}
            for n,(p,pin) in manager.engines.items():
                spec=list(manager.specs[n])
                require(p.poll() is None and pin['pid']==p.pid and capture(pin['directory'],p.pid,config_pin(n))==pin,'engine identity changed')
                engines[n]=dict(pin=pin,spec=spec)
            b=dict(project=g.project,head=s['head'],owner=identity(),route=r,engines=engines)
            require(len({e['pin']['directory'] for e in engines.values()})==len(engines) and len({e['spec'][5] for e in engines.values()})==len(engines),'duplicate endpoints or coordinators')
            self._write(b);return b
    def resume(self,approval):
        """Restore the checkpointed engines as a group, or fail closed. No live adoption."""
        self._owned();g=self.g
        with g._lock():
            s=g._read();r,_=self.cut._validate(s);b=self.read();now=g._time(s);engines=b['engines']
            require(b['head']==s['head'] and b['route']==r,'checkpoint no longer current')
            a=unwrap(g.key,APPROVAL,approval)
            require(set(a)=={'checkpoint','head','valid_from','expires_at'} and a['checkpoint']==digest(b) and a['head']==s['head'],'approval scope mismatch')
            def valid(t):return number(a['valid_from']) and number(a['expires_at']) and a['valid_from']<=t<a['expires_at'] and a['expires_at']-a['valid_from']<=600
            require(valid(now),'inactive approval')
            require(dead(b['owner']) and all(dead(e['pin']) for e in engines.values()),'old owner or engine still alive')
            markers=[g.root/('recovery-'+hashlib.sha256(n.encode()).hexdigest()) for n in sorted(engines)]
            group=g.root/('group-recovery-'+digest(b))
            require(not any(os.path.lexists(p) for p in [group,*markers]),'recovery already reserved')
            with contextlib.ExitStack() as stack:
                for name,e in sorted(engines.items()):
                    fd=Leases(self.cut)._open({'config':name});stack.callback(os.close,fd)
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    budgets=json.loads(subprocess.check_output([sys.executable,'-I','-B','-m','ctxvyr_service.cli','diagnose',*e['spec']],timeout=10))
                    require(set(budgets)=={'worker','reader','auditor'} and all(v['starts']<v['limit'] for v in budgets.values()),'budget exhausted')
                require(valid(g._time(s)),'approval expired before reservation')
                # Reserve the entire group before any start. Group marker is never deleted.
                # Individual markers additionally exclude old per-config recovery paths.
                for marker in [group,*markers]:
                    mfd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
                    with os.fdopen(mfd,'wb') as f:
                        f.write(json.dumps(wrap(g.key,DOMAIN,dict(checkpoint=digest(b),approval=digest(a))),sort_keys=True).encode());f.flush();os.fsync(f.fileno())
                    dfd=os.open(g.root,os.O_DIRECTORY|os.O_NOFOLLOW)
                    try:os.fsync(dfd)
                    finally:os.close(dfd)
                children={};new={}
                try:
                    for name,e in sorted(engines.items()):
                        pin,spec=e['pin'],e['spec'];d=Path(pin['directory'])
                        with service_lock(d) as dfd:
                            _,st=endpoint(d);require((st.st_dev,st.st_ino)==(pin['dev'],pin['ino']),'old endpoint replaced')
                            require(reclaim(d,dfd),'stale endpoint not reclaimed')
                        p=subprocess.Popen([*prefix(),sys.executable,'-I','-B','-m','ctxvyr_service.cli','daemon',*spec]);children[name]=p
                        end=time.monotonic()+12
                        while time.monotonic()<end:
                            require(p.poll() is None,'engine exited')
                            try:np=capture(d,p.pid,pin['config_sha256'])
                            except FileNotFoundError:time.sleep(.025);continue
                            require(config_pin(name)==pin['config_sha256'],'configuration changed')
                            new[name]=dict(pin=np,spec=spec);break
                        else:raise ValueError('startup deadline')
                    require(all(p.poll() is None for p in children.values()),'engine exited before publication')
                    self._write(b|{'owner':identity(),'engines':new});return children,new
                except BaseException:
                    for p in children.values():
                        if p.poll() is None:p.terminate()
                    for p in children.values():p.wait(timeout=12)
                    raise
