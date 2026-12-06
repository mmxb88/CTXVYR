"""R175 forward-only promotion of an owned standby, with one atomic registry commit.
Fresh experimental setup; trusted service UID and cooperative callers only.
"""
import contextlib, fcntl, hmac, os, signal
from pathlib import Path
from ctxvyr_cognitive.admission import number
from ctxvyr_cognitive.dependencies import digest, hexhash
from ctxvyr_cognitive.selector import require
from cutover import Cutover as PreviousCutover, config_pin, route
from migration import _preflight_locked
from generation_lease import Leases
from peer_route import capture
from supervisor_state import State as PreviousState, identity, dead, wrap, unwrap, approve as old_approve, FLAGS

DOMAIN=b'supervisor-state-r175'
APPROVAL=b'standby-promotion-r175'

def approve(key,body,pin):
    require(hexhash(pin) and hmac.compare_digest(digest(body),pin),'approval digest mismatch')
    return wrap(key,APPROVAL,body)

class Cutover(PreviousCutover):
    def _validate(self,s):
        return super()._validate({k:v for k,v in s.items() if k!='supervisor'})
    def activate(self,*args,**kwargs):
        raise ValueError('legacy cutover disabled')

class State(PreviousState):
    def __init__(self,cut):
        super().__init__(cut);self.path=self.g.root/'state.json'
    def read(self):
        s=self.g._read();r,_=self.cut._validate(s)
        require('supervisor' in s,'supervisor not checkpointed')
        b=unwrap(self.g.key,DOMAIN,s['supervisor'])
        require(set(b)=={'project','head','owner','route','engines'} and b['project']==self.g.project and b['head']==s['head'] and b['route']==r,'checkpoint mismatch')
        require(type(b['owner']) is dict and set(b['owner'])=={'pid','start','boot','uid'},'invalid owner')
        engines=b['engines'];require(type(engines) is dict and 1<=len(engines)<=2 and r['config'] in engines,'invalid engines')
        for name,e in engines.items():
            pin,spec=e['pin'],e['spec']
            require(set(e)=={'pin','spec'} and type(spec) is list and len(spec)==10 and tuple(spec[::2])==FLAGS,'invalid spec')
            require(spec[1]==pin['directory'] and spec[3]==name and config_pin(name)==pin['config_sha256'],'checkpoint mismatch')
        require(len({e['pin']['directory'] for e in engines.values()})==len(engines) and len({e['pin']['pid'] for e in engines.values()})==len(engines) and len({e['spec'][5] for e in engines.values()})==len(engines),'duplicate engine identity')
        require(engines[r['config']]['pin']['config_sha256']==r['config_sha256'],'active pin mismatch')
        return b
    def checkpoint(self,manager):
        self._owned();g=self.g
        with g._lock():
            s=g._read();r,_=self.cut._validate(s)
            require('supervisor' not in s,'checkpoint already exists')
            require(not os.path.lexists(g.root/'supervisor.json') and not os.path.lexists(g.root/'routes.json'),'legacy state refused')
            require(r['config'] in manager.engines and len(manager.engines)==2 and not manager.failed and not manager.retired,'two owned engines required')
            engines={}
            for n,(p,pin) in manager.engines.items():
                spec=list(manager.specs[n]);require(p.poll() is None and pin['pid']==p.pid and capture(pin['directory'],p.pid,config_pin(n))==pin,'engine identity changed')
                require(len(spec)==10 and tuple(spec[::2])==FLAGS and spec[1]==pin['directory'] and spec[3]==n,'invalid spec')
                engines[n]=dict(pin=pin,spec=spec)
            require(all(len({e['pin'][k] for e in engines.values()})==2 for k in ('pid','directory')) and len({e['spec'][5] for e in engines.values()})==2,'duplicate engine identity')
            require(engines[r['config']]['pin']['config_sha256']==r['config_sha256'],'active pin mismatch')
            b=dict(project=g.project,head=s['head'],owner=identity(),route=r,engines=engines)
            g._write(s|{'supervisor':wrap(g.key,DOMAIN,b)});return b
    def resume(self,*args,**kwargs):
        raise ValueError('R175 owner restart not qualified')
    def promote(self,manager,payload,approval,hook=lambda stage:None):
        self._owned();g=self.g
        with g._lock():
            s=g._read();old,_=self.cut._validate(s);b=self.read();now=g._time(s)
            a=unwrap(g.key,APPROVAL,approval)
            require(set(a)=={'checkpoint','head','target','payload','valid_from','expires_at'} and a['checkpoint']==digest(b) and a['head']==s['head'],'approval scope mismatch')
            def valid(t):return number(a['valid_from']) and number(a['expires_at']) and a['valid_from']<=t<a['expires_at'] and a['expires_at']-a['valid_from']<=600
            require(valid(now) and a['payload']==digest(payload),'inactive or changed approval')
            require(b['owner']==identity() and len(b['engines'])==2 and set(manager.engines)==set(b['engines']),'owner or engines mismatch')
            target=a['target'];current=old['config'];require(target in b['engines'] and target!=current,'not a standby')
            def owned(name):
                p,pin=manager.engines[name];e=b['engines'][name]
                require(pin==e['pin'] and list(manager.specs[name])==e['spec'] and p.pid==pin['pid'],'owned identity mismatch');return p,pin
            oldp,oldpin=owned(current);p,pin=owned(target)
            require(oldp.poll()==-signal.SIGKILL and dead(oldpin),'active engine not killed')
            def live():require(p.poll() is None and not dead(pin) and capture(pin['directory'],p.pid,config_pin(target))==pin,'standby unavailable or changed')
            live()
            with contextlib.ExitStack() as stack:
                for name in sorted((current,target)):
                    fd=Leases(self.cut)._open({'config':name});stack.callback(os.close,fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                receipt=_preflight_locked(g,old['payload'],Path(current),payload,Path(target),a['payload'])
                live();now=g._time(s);require(valid(now),'approval expired during audit')
                update,latest=g._check(payload['update'],payload['bundle'],payload['metadata'],payload['bundle']['audit_sha256'],payload['bundle']['allowed_keys'],now)
                new=route(payload,target,pin['config_sha256'])
                candidate=dict(project=g.project,sequence=update['sequence'],head=digest(update),last_time=now,latest=latest,route=new)
                self.cut._validate(candidate)
                checkpoint=b|{'head':candidate['head'],'route':new,'engines':{target:b['engines'][target]}}
                hook('before-commit');g._write(candidate|{'supervisor':wrap(g.key,DOMAIN,checkpoint)});hook('after-commit')
                return receipt|{'status':'PROMOTED'}
