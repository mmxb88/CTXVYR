"""R172 single-active recovery: authenticated checkpoint and one fresh approval.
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

DOMAIN=b'supervisor-state-r172'
APPROVAL=b'supervisor-resume-r172'
FIELDS={'project','head','owner','route','pin','spec'}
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
        require(type(b['spec']) is list and len(b['spec'])==10 and tuple(b['spec'][::2])==FLAGS,'invalid spec')
        require(b['spec'][1]==b['pin']['directory'] and b['spec'][3]==b['route']['config'] and b['pin']['config_sha256']==b['route']['config_sha256'],'checkpoint mismatch')
        return b
    def _write(self,b):atomic(self.path,json.dumps(wrap(self.g.key,DOMAIN,b),sort_keys=True).encode())
    def checkpoint(self,manager):
        self._owned();g=self.g
        with g._lock():
            require(not os.path.lexists(self.path),'checkpoint already exists')
            s=g._read();r,_=self.cut._validate(s);name=r['config']
            require(set(manager.engines)=={name} and not manager.failed and not manager.retired,'single active engine required')
            p,pin=manager.engines[name];spec=list(manager.specs[name])
            require(p.poll() is None and pin['pid']==p.pid and capture(pin['directory'],p.pid,config_pin(name))==pin,'engine identity changed')
            require(verify(g.key,load(g.root/'routes.json'))=={name:pin},'route manifest mismatch')
            b=dict(project=g.project,head=s['head'],owner=identity(),route=r,pin=pin,spec=spec)
            self._write(b);return b
    def resume(self,approval):
        """Single attempt after owner and engine death; caller must hold own() until shutdown."""
        self._owned();g=self.g
        with g._lock():
            s=g._read();r,_=self.cut._validate(s);b=self.read();name=r['config'];pin=b['pin'];spec=b['spec'];now=g._time(s)
            require(b['head']==s['head'] and b['route']==r and config_pin(name)==r['config_sha256'],'checkpoint no longer current')
            a=unwrap(g.key,APPROVAL,approval)
            require(set(a)=={'checkpoint','head','valid_from','expires_at'} and a['checkpoint']==digest(b) and a['head']==s['head'],'approval scope mismatch')
            def valid(t):return number(a['valid_from']) and number(a['expires_at']) and a['valid_from']<=t<a['expires_at'] and a['expires_at']-a['valid_from']<=600
            require(valid(now),'inactive approval')
            require(dead(b['owner']) and dead(pin),'old owner or engine still alive')
            require(verify(g.key,load(g.root/'routes.json'))=={name:pin},'route manifest mismatch')
            marker=g.root/('recovery-'+hashlib.sha256(name.encode()).hexdigest())
            require(not os.path.lexists(marker),'recovery already reserved')
            fd=Leases(self.cut)._open(r)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                budgets=json.loads(subprocess.check_output([sys.executable,'-I','-B','-m','ctxvyr_service.cli','diagnose',*spec],timeout=10))
                require(set(budgets)=={'worker','reader','auditor'} and all(v['starts']<v['limit'] for v in budgets.values()),'budget exhausted')
                require(valid(g._time(s)),'approval expired before reservation')
                mfd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
                with os.fdopen(mfd,'wb') as f:
                    f.write(json.dumps(wrap(g.key,DOMAIN,dict(checkpoint=digest(b),approval=digest(a))),sort_keys=True).encode());f.flush();os.fsync(f.fileno())
                dfd=os.open(g.root,os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(dfd)
                finally:os.close(dfd)
                d=Path(pin['directory'])
                with service_lock(d) as dfd:
                    _,st=endpoint(d);require((st.st_dev,st.st_ino)==(pin['dev'],pin['ino']),'old endpoint replaced')
                    require(reclaim(d,dfd),'stale endpoint not reclaimed')
                p=subprocess.Popen([*prefix(),sys.executable,'-I','-B','-m','ctxvyr_service.cli','daemon',*spec])
                try:
                    end=time.monotonic()+12
                    while time.monotonic()<end:
                        require(p.poll() is None,'engine exited')
                        try:new=capture(d,p.pid,r['config_sha256'])
                        except FileNotFoundError:time.sleep(.025);continue
                        require(config_pin(name)==r['config_sha256'],'configuration changed')
                        # Reservation precedes both writes. Interrupted publication cannot be retried.
                        atomic(g.root/'routes.json',json.dumps(seal(g.key,{name:new}),sort_keys=True).encode())
                        self._write(b|{'owner':identity(),'pin':new});return p,new
                    raise ValueError('startup deadline')
                except BaseException:
                    if p.poll() is None:p.terminate();p.wait(timeout=12)
                    raise
            finally:os.close(fd)
