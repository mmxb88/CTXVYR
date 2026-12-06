"""R171: operator-pinned, time-bounded authorization for one owned-engine recovery."""
import hashlib, hmac, os, signal, time
from ctxvyr_cognitive.admission import tag, number
from ctxvyr_cognitive.dependencies import digest, hexhash
from ctxvyr_cognitive.selector import require

DOMAIN=b'recovery-policy-r171'
FIELDS={'project','head','config','config_sha256','old','spec','valid_from','expires_at'}

def sign(key, body, approved_digest):
    require(hexhash(approved_digest) and hmac.compare_digest(digest(body),approved_digest),'approval digest mismatch')
    return {'body':body,'mac':tag(key,DOMAIN,body)}

def authorize(g, envelope, state, route, pin, spec):
    require(type(envelope) is dict and set(envelope)=={'body','mac'},'invalid recovery policy')
    body=envelope['body'];mac=envelope['mac']
    require(type(body) is dict and set(body)==FIELDS and hexhash(mac) and hmac.compare_digest(mac,tag(g.key,DOMAIN,body)),'recovery policy authentication failed')
    now=g._time(state)
    require(number(body['valid_from']) and number(body['expires_at']) and body['valid_from']<=now<body['expires_at'] and body['expires_at']-body['valid_from']<=600,'inactive recovery policy')
    require(body['project']==g.project and body['head']==state['head'] and body['config']==route['config'] and body['config_sha256']==route['config_sha256'],'recovery policy scope mismatch')
    require(body['old']==pin and body['spec']==list(spec),'recovery policy identity mismatch')

class AutoRecovery:
    """Foreground supervisor extension. Busy leases may be polled for at most 3s.
    Never retries a failed reserved recovery, and does not adopt orphan processes.
    """
    def __init__(self,manager):
        self.manager=manager;self.since=None;self.failed=False;self.status='idle'
    def step(self):
        from recovery import recover
        m=self.manager;g=m.cut.g
        require(not self.failed,'automatic recovery latched')
        try:
            with g._lock():route,_=m.cut._validate(g._read())
            name=route['config'];require(name in m.engines and name not in m.retired,'unknown active engine')
            p,pin=m.engines[name]
            if p.poll() is None:
                m.tick();self.since=None;self.status='healthy';return self.status
            require(p.poll()==-signal.SIGKILL and pin is not None,'unapproved engine exit')
            m.failed=True
            if self.since is None:self.since=time.monotonic()
            require(time.monotonic()-self.since<3,'recovery drain deadline')
            spec=m.specs[name]
            require(len(spec)==10 and tuple(spec[::2])==('--socket-dir','--config','--coordinator','--epoch','--limit'),'invalid launch specification')
            marker=g.root/('recovery-'+hashlib.sha256(name.encode()).hexdigest())
            try:
                recover(m,g.root/'routes.json',name,spec[5],spec[7],spec[1],route['config_sha256'],int(spec[9]),policy_path=g.root/'recovery-policy.json')
            except BlockingIOError:
                require(not os.path.lexists(marker),'reserved recovery failed')
                self.status='busy';return self.status
            self.since=None;self.status='recovered';return self.status
        except BaseException:
            self.failed=True;m.failed=True;self.status='failed';raise
    async def watch(self, stop):
        import asyncio
        while not stop.is_set():
            self.step()
            try:await asyncio.wait_for(stop.wait(),.05)
            except TimeoutError:pass
