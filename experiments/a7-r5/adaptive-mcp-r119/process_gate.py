"""R119: cooperative cross-process audit epoch on a trusted local Linux FS.
No network, no autonomous audit, no protection against a writer of state.json.
"""
import argparse, fcntl, json, os, re, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path
from audited_mcp import config as base_config, read_json
from disk_merkle import DiskIndex
from interruptible_audit import audit, AuditInterrupted
from merkle_map import canonical, manifest_pin
from ctxvyr_segmented_mcp.maintenance import reading
from aco.mcp_stdio import WireCaps
from ctxvyr_adaptive_mcp import CancellableSupervisor
from ctxvyr_local_mcp.protocol_cancel import CancelStdio


def scope(c):
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    def identity(p):
        s=p.stat();return [str(p),s.st_dev,s.st_ino]
    return manifest_pin(dict(boot=boot,index=identity(c['index']),source=identity(c['source']),
        project=c['project'],as_of=c['as_of'],audit_sha256=c['audit_sha256'],
        interval=c['audit_interval_seconds']))


def directory(path,c):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink():raise ValueError('coordinator path')
    p=p.resolve(strict=False)
    for root in (c['index'],c['source']):
        if p==root or p in root.parents or root in p.parents:raise ValueError('separate coordinator required')
    return p


@contextmanager
def exclusive(root,check):
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        while True:
            check()
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:time.sleep(.002)
        yield
    finally:os.close(fd)


def store(root,state):
    fd,name=tempfile.mkstemp(prefix='.pending-',dir=root)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(canonical(state));f.flush();os.fsync(f.fileno())
        os.replace(name,root/'state.json')
        d=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        try:os.unlink(name)
        except FileNotFoundError:pass


def initialize(c,root,epoch):
    root=directory(root,c)
    if not re.fullmatch('[0-9a-f]{32}',epoch):raise ValueError('epoch')
    root.mkdir(mode=0o700)  # never reuse or reset an existing epoch
    store(root,dict(schema='r119-epoch-v1',scope=scope(c),epoch=epoch,status='stale',count=0,completed_ns=0))


class ProcessGate:
    def __init__(self,c,root,epoch,clock=time.monotonic_ns):
        self.c=c.copy();self.root=directory(root,c);self.epoch=epoch;self.clock=clock
        if not re.fullmatch('[0-9a-f]{32}',epoch):raise ValueError('epoch')
        self.scope=scope(c)
        with reading(c['index']),reading(c['source']):
            self.receipt=read_json(c['index']/'audit.json',32768)
            if manifest_pin(self.receipt)!=c['audit_sha256']:raise ValueError('receipt pin')
            self.projection=self.receipt['projection'];self.pin=manifest_pin(self.projection)
            if self.projection['project']!=c['project'] or self.projection['as_of']!=c['as_of']:raise ValueError('projection scope')
            with DiskIndex(c['index'],self.projection,self.pin):pass
            self.ensure()

    def state(self):
        # A leftover temp file means publication did not complete. Fail closed.
        if {p.name for p in self.root.iterdir()}!={'state.json'}:raise ValueError('coordinator inventory')
        s=read_json(self.root/'state.json',4096)
        if type(s) is not dict or set(s)!={'schema','scope','epoch','status','count','completed_ns'}:raise ValueError('state structure')
        if s['schema']!='r119-epoch-v1' or s['scope']!=self.scope or s['epoch']!=self.epoch:raise ValueError('state scope')
        if s['status'] not in ('stale','ready','running','failed') or type(s['count']) is not int or s['count']<0 or type(s['completed_ns']) is not int or not 0<=s['completed_ns']<=self.clock():raise ValueError('state value')
        if s['status']=='ready' and not s['count']:raise ValueError('state counter')
        return s

    def ensure(self,check=lambda:None):
        with exclusive(self.root,check):
            s=self.state()
            if s['status']=='failed':raise ValueError('audit latched')
            if s['status']=='running':
                # Acquiring the exclusive lock proves the prior owner no longer holds it.
                store(self.root,s|dict(status='failed'));raise ValueError('abandoned audit')
            if s['status']=='ready' and self.clock()-s['completed_ns']<self.c['audit_interval_seconds']*10**9:return
            store(self.root,s|dict(status='running'))
            try:
                if not audit(self.c['index'],self.receipt,self.c['audit_sha256'],self.c['source'],check):raise ValueError('audit refused')
            except AuditInterrupted:
                store(self.root,s|dict(status='stale'));raise
            except BaseException:
                store(self.root,s|dict(status='failed'));raise
            store(self.root,s|dict(status='ready',count=s['count']+1,completed_ns=self.clock()))

    def lookup(self,keys,check=lambda:None):
        denied=dict(status='unavailable',response=None,action_authorized=False,reason='verification')
        try:
            with reading(self.c['index']),reading(self.c['source']):
                self.ensure(check)
                with DiskIndex(self.c['index'],self.projection,self.pin) as d:
                    result=d.lookup(self.c['project'],self.c['as_of'],keys)
                if result['status']!='accepted':return denied
                check();self.ensure(check);check()
                return result
        except Exception:return denied


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);p.add_argument('--coordinator',type=Path,required=True);p.add_argument('--epoch',required=True);p.add_argument('--initialize',action='store_true');a=p.parse_args()
    try:
        c=base_config(a.config)
        if a.initialize:initialize(c,a.coordinator,a.epoch);return 0
        gate=ProcessGate(c,a.coordinator,a.epoch)
        def lookup(keys):
            return gate.lookup(list(keys),CancellableSupervisor(24,25,1,server).check)
        server=CancelStdio(lookup,WireCaps(8192,8192,32))
        server.tool['description']='Read-only pinned Merkle projection with shared request-driven audit epoch; no live freshness or action authorization.'
        server.serve(sys.stdin.buffer,sys.stdout.buffer);return 0
    except Exception:
        print('CTXVYR shared audit admission or transport failed',file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
