"""R186: repeated receipt-bound recovery without changing the admitted head.
Trusted service UID; fresh checkpoint-bound approval; one attempt per authenticated checkpoint.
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

from update_catalog import atomic
from ctxvyr_cognitive.gateway import load

RESUME=b'clean-resume-r184'
STOP=b'clean-stop-r184'

def approve_resume(key,body,pin):
    require(hexhash(pin) and hmac.compare_digest(digest(body),pin),'approval digest mismatch')
    return wrap(key,RESUME,body)

class State(PromotionState):
    def receipt_path(self,b):return self.g.root/('clean-stop-'+digest(b))
    def record_stop(self,manager,broker,broker_path):
        self._owned();g=self.g
        with g._lock():
            b=self.read();require(b['owner']==identity(),'owner mismatch')
            require(broker.returncode==0 and not os.path.lexists(broker_path),'broker not cleanly stopped')
            require(set(manager.engines)==set(b['engines']),'engine set mismatch')
            with contextlib.ExitStack() as stack:
                for name,e in sorted(b['engines'].items()):
                    p,pin=manager.engines[name]
                    require(p.returncode==0 and pin==e['pin'] and dead(pin),'engine not cleanly stopped')
                    fd=Leases(self.cut)._open({'config':name});stack.callback(os.close,fd)
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    d=Path(pin['directory']);stack.enter_context(service_lock(d))
                    require(not os.path.lexists(d/'mcp.sock'),'engine endpoint remains')
                path=self.receipt_path(b);require(not os.path.lexists(path),'stop already recorded')
                atomic(path,json.dumps(wrap(g.key,STOP,{'checkpoint':digest(b),'head':b['head']}),sort_keys=True).encode())

    def resume(self,approval,fault=False,crash=False):
        """Restart from an authenticated receipt once per checkpoint, within persistent budgets."""
        self._owned();g=self.g
        with g._lock():
            s=g._read();r,_=self.cut._validate(s);b=self.read();now=g._time(s);engines=b['engines']
            require(b['head']==s['head'] and b['route']==r,'checkpoint no longer current')
            failed=set()
            if crash:a,failed=self.crash_authorize(b,approval)
            elif fault:a,failed=self.fault_authorize(b,approval)
            else:
                receipt=load(self.receipt_path(b));require(unwrap(g.key,STOP,receipt)=={'checkpoint':digest(b),'head':s['head']},'invalid stop receipt')
                a=unwrap(g.key,RESUME,approval)
                require(set(a)=={'checkpoint','head','receipt','valid_from','expires_at'} and a['receipt']==digest(receipt) and a['checkpoint']==digest(b) and a['head']==s['head'],'approval scope mismatch')
            def valid(t):return number(a['valid_from']) and number(a['expires_at']) and a['valid_from']<=t<a['expires_at'] and a['expires_at']-a['valid_from']<=600
            require(valid(now),'inactive approval')
            require(dead(b['owner']) and all(dead(e['pin']) for e in engines.values()),'old owner or engine still alive')
            markers=[g.root/('recovery-'+hashlib.sha256(n.encode()).hexdigest()) for n in sorted(engines)]
            group=g.root/('group-recovery-'+digest(b))
            require(not os.path.lexists(group),'recovery already reserved')
            # Permanent legacy markers disable older per-generation recovery writers.
            # A prior marker is accepted only if its authenticated group reservation exists.
            for marker in markers:
                if os.path.lexists(marker):
                    previous=unwrap(g.key,DOMAIN,load(marker))
                    require(set(previous)=={'checkpoint','approval'} and all(hexhash(v) for v in previous.values()),'invalid legacy reservation')
                    require(previous['checkpoint']!=digest(b),'current checkpoint already reserved')
                    prior=g.root/('group-recovery-'+previous['checkpoint'])
                    require(unwrap(g.key,DOMAIN,load(prior))==previous,'legacy reservation missing group')
            with contextlib.ExitStack() as stack:
                for name,e in sorted(engines.items()):
                    fd=Leases(self.cut)._open({'config':name});stack.callback(os.close,fd)
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    d=Path(e['pin']['directory'])
                    with service_lock(d):
                        if fault or crash:self.check_endpoint(e['pin'],name in failed)
                        else:require(not os.path.lexists(d/'mcp.sock'),'unexpected endpoint')
                    budgets=json.loads(subprocess.check_output([sys.executable,'-I','-B','-m','ctxvyr_service.cli','diagnose',*e['spec']],timeout=10))
                    require(set(budgets)=={'worker','reader','auditor'} and all(v['starts']<v['limit'] for v in budgets.values()),'budget exhausted')
                require(valid(g._time(s)),'approval expired before reservation')
                # Reserve the entire group before any start. Group marker is never deleted.
                # Individual markers additionally exclude old per-config recovery paths.
                for marker in [group,*[m for m in markers if not os.path.lexists(m)]]:
                    mfd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
                    with os.fdopen(mfd,'wb') as f:
                        f.write(json.dumps(wrap(g.key,DOMAIN,dict(checkpoint=digest(b),approval=digest(a))),sort_keys=True).encode());f.flush();os.fsync(f.fileno())
                    dfd=os.open(g.root,os.O_DIRECTORY|os.O_NOFOLLOW)
                    try:os.fsync(dfd)
                    finally:os.close(dfd)
                children={};new={}
                try:
                    if crash:self.reclaim_broker(b,approval)
                    for name,e in sorted(engines.items()):
                        pin,spec=e['pin'],e['spec'];d=Path(pin['directory'])
                        with service_lock(d) as dfd:
                            if fault or crash:
                                self.check_endpoint(pin,name in failed)
                                if name in failed:require(reclaim(d,dfd),'stale endpoint not reclaimed')
                            else:require(not os.path.lexists(d/'mcp.sock'),'unexpected endpoint')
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
