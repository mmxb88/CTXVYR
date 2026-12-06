"""R176: recover the current R175 checkpoint without changing its admitted head.
Trusted service UID; fresh checkpoint-bound approval; bounded one-shot recovery.
"""
import contextlib, fcntl, hashlib, hmac, json, os, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.admission import number
from ctxvyr_cognitive.dependencies import digest, hexhash
from ctxvyr_cognitive.selector import require
from ctxvyr_service.stale_socket import service_lock, reclaim
from ctxvyr_watchdog.watchdog import prefix
from generation_lease import Leases
from peer_route import capture, endpoint
from promotion import State as PromotionState, Cutover, DOMAIN, wrap, unwrap, identity, dead, config_pin

RESUME=b'unified-resume-r176'

def approve_resume(key,body,pin):
    require(hexhash(pin) and hmac.compare_digest(digest(body),pin),'approval digest mismatch')
    return wrap(key,RESUME,body)

class State(PromotionState):
    def resume(self,approval):
        """Restore the checkpointed engines as a group, or fail closed. No live adoption."""
        self._owned();g=self.g
        with g._lock():
            s=g._read();r,_=self.cut._validate(s);b=self.read();now=g._time(s);engines=b['engines']
            require(b['head']==s['head'] and b['route']==r,'checkpoint no longer current')
            a=unwrap(g.key,RESUME,approval)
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
                    g._write(s|{'last_time':g._time(s),'supervisor':wrap(g.key,DOMAIN,b|{'owner':identity(),'engines':new})});return children,new
                except BaseException:
                    for p in children.values():
                        if p.poll() is None:p.terminate()
                    for p in children.values():p.wait(timeout=12)
                    raise
