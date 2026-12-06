"""R170: one explicitly approved recovery of a killed owned daemon.
Trusted service UID; no supervisor crash recovery, no fallback or budget reset.
"""
import fcntl, hashlib, json, os, signal, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.gateway import load
from ctxvyr_cognitive.admission import tag
from ctxvyr_cognitive.selector import require
from ctxvyr_service.stale_socket import service_lock, reclaim
from ctxvyr_watchdog.watchdog import prefix
from cutover import config_pin
from peer_route import capture, endpoint, seal, verify, boot
from update_catalog import atomic


def recover(manager, route_file, config, coordinator, epoch, directory, approved_pin, limit=8, *, policy_path=None):
    g=manager.cut.g; config=Path(config); directory=Path(directory); route_file=Path(route_file)
    require(route_file==g.root/'routes.json','invalid route file')
    with g._lock():
        state=g._read(); route,_=manager.cut._validate(state)
        name=str(config)
        require(route['config']==name and route['config_sha256']==approved_pin==config_pin(config),'active configuration mismatch')
        require(name not in manager.retired and name in manager.engines,'unknown engine')
        old,pin=manager.engines[name]
        require(old.poll()==-signal.SIGKILL and pin is not None,'not an owned killed engine')
        require(str(directory)==pin['directory'] and boot()==pin['boot'],'endpoint approval mismatch')
        routes=verify(g.key,load(route_file))
        require(routes.get(name)==pin,'route pin mismatch')
        fd=manager.leases._open(route)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            # The same persistent coordinator, epoch and limits must be used.
            args=['--socket-dir',str(directory),'--config',name,'--coordinator',str(coordinator),'--epoch',epoch,'--limit',str(limit)]
            require(tuple(args)==manager.specs[name],'restart specification changed')
            if policy_path is not None:
                from recovery_policy import authorize
                require(Path(policy_path)==g.root/'recovery-policy.json','invalid policy path')
                authorize(g,load(policy_path),state,route,pin,args)
            raw=subprocess.check_output([sys.executable,'-I','-B','-m','ctxvyr_service.cli','diagnose',*args],timeout=10)
            budgets=json.loads(raw)
            require(all(v['starts']<v['limit'] for v in budgets.values()),'budget exhausted')
            if policy_path is not None:authorize(g,load(policy_path),state,route,pin,args)
            # Durable one-shot reservation per admitted configuration, even if restart fails.
            marker=g.root/('recovery-'+hashlib.sha256(name.encode()).hexdigest())
            record=dict(config=name,config_sha256=approved_pin,head=state['head'],old=pin,epoch=epoch,coordinator=str(coordinator),limit=limit)
            mfd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            with os.fdopen(mfd,'wb') as f:
                f.write(json.dumps({'body':record,'mac':tag(g.key,b'recovery-r170',record)},sort_keys=True).encode());f.flush();os.fsync(f.fileno())
            dfd=os.open(g.root,os.O_RDONLY|os.O_DIRECTORY);os.fsync(dfd);os.close(dfd)
            with service_lock(directory) as dfd:
                _,st=endpoint(directory)
                require((st.st_dev,st.st_ino)==(pin['dev'],pin['ino']),'old endpoint replaced')
                require(reclaim(directory,dfd),'stale endpoint not reclaimed')
            p=subprocess.Popen([*prefix(),sys.executable,'-I','-B','-m','ctxvyr_service.cli','daemon',*args])
            try:
                end=time.monotonic()+12
                while time.monotonic()<end:
                    require(p.poll() is None,'recovery engine exited')
                    try:new=capture(directory,p.pid,approved_pin)
                    except FileNotFoundError:time.sleep(.025);continue
                    require(config_pin(config)==approved_pin,'configuration changed')
                    routes[name]=new;atomic(route_file,json.dumps(seal(g.key,routes),sort_keys=True).encode())
                    manager.engines[name]=(p,new);manager.failed=False
                    return new
                raise ValueError('recovery startup deadline')
            except BaseException:
                if p.poll() is None:p.terminate();p.wait(timeout=12)
                raise
        finally:os.close(fd)
