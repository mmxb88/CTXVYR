"""R185 supervised engine-failure recovery; no orphan broker adoption."""
import contextlib, fcntl, hmac, json, os, signal
from pathlib import Path
from clean_restart import State as CleanState, digest, hexhash, require, wrap, unwrap, identity, dead, Leases, service_lock, endpoint, reclaim, atomic
from ctxvyr_cognitive.gateway import load

FAULT=b'engine-fault-r185'
APPROVAL=b'fault-resume-r185'

def approve_fault(key,body,pin):
    require(hexhash(pin) and hmac.compare_digest(digest(body),pin),'approval digest mismatch')
    return wrap(key,APPROVAL,body)

class State(CleanState):
    def fault_path(self,b):return self.g.root/('engine-fault-'+digest(b))
    def record_fault(self,manager,broker,broker_path,failed):
        self._owned();g=self.g
        with g._lock():
            b=self.read();require(b['owner']==identity(),'owner mismatch')
            require(broker.returncode==0 and not os.path.lexists(broker_path),'broker not stopped')
            require(set(manager.engines)==set(b['engines']) and bool(failed) and set(failed)<=set(b['engines']),'engine set mismatch')
            require(not os.path.lexists(self.receipt_path(b)),'clean receipt already exists')
            with contextlib.ExitStack() as stack:
                for name,e in sorted(b['engines'].items()):
                    p,pin=manager.engines[name]
                    require(pin==e['pin'] and dead(pin) and p.returncode==(-signal.SIGKILL if name in failed else 0),'unexpected engine exit')
                    fd=Leases(self.cut)._open({'config':name});stack.callback(os.close,fd)
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    d=Path(pin['directory']);stack.enter_context(service_lock(d))
                    self.check_endpoint(pin,name in failed)
                path=self.fault_path(b);require(not os.path.lexists(path),'fault already recorded')
                atomic(path,json.dumps(wrap(g.key,FAULT,{'checkpoint':digest(b),'head':b['head'],'failed':sorted(failed)}),sort_keys=True).encode())
    @staticmethod
    def check_endpoint(pin,failed):
        d=Path(pin['directory'])
        if failed:
            _,st=endpoint(d);require((st.st_dev,st.st_ino)==(pin['dev'],pin['ino']),'fault endpoint replaced')
        else:require(not os.path.lexists(d/'mcp.sock'),'unexpected surviving endpoint')
    def fault_authorize(self,b,approval):
        require(not os.path.lexists(self.receipt_path(b)),'clean stop requires clean approval')
        receipt=load(self.fault_path(b));body=unwrap(self.g.key,FAULT,receipt)
        require(set(body)=={'checkpoint','head','failed'} and body['checkpoint']==digest(b) and body['head']==b['head'],'invalid fault receipt')
        failed=body['failed'];require(type(failed) is list and bool(failed) and len(set(failed))==len(failed) and set(failed)<=set(b['engines']),'invalid failed engines')
        a=unwrap(self.g.key,APPROVAL,approval)
        require(set(a)=={'checkpoint','head','receipt','valid_from','expires_at'} and a['receipt']==digest(receipt) and a['checkpoint']==digest(b) and a['head']==b['head'],'approval scope mismatch')
        return a,set(failed)
