"""R162: recoverable catalog publication for the unchanged R161 stack.
Run as service UID. Same snapshot and allowed scope only. No network.
"""
import argparse, contextlib, fcntl, hashlib, hmac, json, os, stat, sys, tempfile
from pathlib import Path
from ctxvyr_cognitive.admission import Gate,envelope
from ctxvyr_cognitive.dependencies import digest,hexhash
from ctxvyr_cognitive.gateway import configuration,private_read,load
from ctxvyr_cognitive.selector import canonical,require,unique_object
from ctxvyr_broker.provision import private_directory,syncdir

LIMIT=8*1024*1024
FIELDS={'sequence','previous','bundle','metadata','valid_from','expires_at'}

def atomic(path,raw):
    require(len(raw)<=LIMIT,'payload too large')
    fd,tmp=tempfile.mkstemp(prefix='.r162-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);syncdir(path.parent)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class Publisher:
    def __init__(self,config,clock=None):
        self.c=configuration(config);self.root=private_directory(Path(config).parent)
        require(Path(config)==self.root/'config.json','unexpected config path')
        self.catalog=self.root/'catalog.json';self.pending=self.root/'update.pending'
        require(Path(self.c['catalog_file'])==self.catalog and Path(self.c['registry'])==self.root/'registry' and Path(self.c['key_file'])==self.root/'key','unexpected state paths')
        self.key=private_read(self.c['key_file'],32);self.g=Gate(self.c['registry'],self.key,self.c['project'],clock)
    @contextlib.contextmanager
    def lock(self):
        fd=os.open(self.root/'update.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            self.g._private(os.fstat(fd),stat.S_ISREG);fcntl.flock(fd,fcntl.LOCK_EX);yield
        finally:os.close(fd)
    def args(self,p):return (p['update'],p['bundle'],p['metadata'],self.c['audit_sha256'],self.c['allowed_keys'])
    def validate_next(self,s,b,latest):
        require(b['sequence']==s['sequence']+1 and b['previous']==s['head'],'stale or forked update')
        for i,old in s['latest'].items():
            require(i in latest,'identity removed');new=latest[i]
            require(new['version']>=old['version'],'version rollback')
            require(new['slot']==old['slot'] and new['domain']==old['domain'],'identity changed')
            require(not old['mandatory'] or new['mandatory'],'mandatory downgrade')
            require(new['version']!=old['version'] or new['fingerprint']==old['fingerprint'],'same version changed')
    def run(self,spec,pin,hook=lambda _:None):
        raw=private_read(spec,LIMIT);require(hexhash(pin) and hmac.compare_digest(hashlib.sha256(raw).hexdigest(),pin),'spec pin mismatch')
        v=json.loads(raw,object_pairs_hook=unique_object);require(type(v) is dict and set(v)==FIELDS,'invalid update spec')
        u=envelope(self.key,self.c['project'],v['sequence'],v['previous'],v['bundle'],v['metadata'],v['valid_from'],v['expires_at'])
        p={'update':u,'bundle':v['bundle'],'metadata':v['metadata']};target=digest(u['body']);data=canonical(p).encode()
        with self.lock():
            # An already staged transaction must be resumed with the exact same approved payload.
            try: staged=private_read(self.pending,LIMIT)
            except FileNotFoundError:staged=None
            if staged is not None:require(hmac.compare_digest(staged,data),'different pending transaction')
            with self.g._lock():
                s=self.g._read();now=self.g._observe(s);b,latest=self.g._check(*self.args(p),now)
                if s['head']!=target:
                    self.validate_next(s,b,latest)
                    old=load(self.catalog);require(digest(old['update']['body'])==s['head'],'catalog and registry disagree')
                    # Validate old authentication and payload without requiring old validity window.
                    from ctxvyr_cognitive.admission import tag
                    require(hmac.compare_digest(old['update']['mac'],tag(self.key,b'update',old['update']['body'])) and digest(old['bundle'])==old['update']['body']['bundle_sha256'] and digest(old['metadata'])==old['update']['body']['metadata_sha256'],'invalid old catalog')
                    if staged is None:atomic(self.pending,data)
                    hook('staged')
                    # Same lock as Gate.advance, identical transition checks above.
                    self.g._write(dict(project=self.g.project,sequence=b['sequence'],head=target,last_time=now,latest=latest))
                    hook('committed')
                else:
                    if staged is None:
                        require(private_read(self.catalog,LIMIT)==data,'committed catalog missing')
                        return {'sequence':b['sequence'],'head':target,'status':'already-current'}
                # Readers cannot plan/render while registry and catalog are switched.
                atomic(self.catalog,data);hook('published')
                self.pending.unlink();syncdir(self.root)
                return {'sequence':b['sequence'],'head':target,'status':'published'}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for field in ('config','spec','spec-sha256'):p.add_argument('--'+field,required=True)
    a=p.parse_args()
    try:
        require(sys.platform=='linux' and os.geteuid()!=0,'nonroot Linux required');os.umask(0o077)
        print(json.dumps(Publisher(a.config).run(a.spec,a.spec_sha256)))
    except (ValueError,OSError,TypeError,KeyError):print('CTXVYR update refused',file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
