"""R120 autonomous local audit service and read-only MCP consumers.
Trusted stable local directories and R119 epoch; no continuous integrity claim.
"""
import argparse, fcntl, os, signal, sys, time
from contextlib import contextmanager
from pathlib import Path
from process_gate import ProcessGate, exclusive, store, base_config, initialize
from interruptible_audit import audit, AuditInterrupted
from disk_merkle import DiskIndex
from ctxvyr_segmented_mcp.maintenance import reading
from aco.mcp_stdio import WireCaps
from ctxvyr_adaptive_mcp import CancellableSupervisor
from ctxvyr_local_mcp.protocol_cancel import CancelStdio


@contextmanager
def shared_state(root):
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)


class ReaderGate(ProcessGate):
    def ready(self):
        s=self.state()
        if s['status']!='ready' or self.clock()-s['completed_ns']>=self.c['audit_interval_seconds']*10**9:
            raise ValueError('audit not fresh')

    def ensure(self,check=lambda:None):
        with shared_state(self.root):
            check();self.ready()

    def lookup(self,keys,check=lambda:None):
        denied=dict(status='unavailable',response=None,action_authorized=False,reason='verification')
        try:
            with reading(self.c['index']),reading(self.c['source']),shared_state(self.root):
                check();self.ready()
                with DiskIndex(self.c['index'],self.projection,self.pin) as d:
                    result=d.lookup(self.c['project'],self.c['as_of'],keys)
                if result['status']!='accepted':return denied
                check();self.ready()
                return result
        except Exception:return denied


class Auditor(ProcessGate):
    def __init__(self,c,root,epoch,check=lambda:None,clock=time.monotonic_ns):
        self.stop=check
        super().__init__(c,root,epoch,clock)

    def ensure(self,check=lambda:None):
        def checkpoint():
            self.stop();check()
        with exclusive(self.root,checkpoint):
            s=self.state()
            if s['status']=='failed':raise ValueError('audit latched')
            if s['status']=='running':
                store(self.root,s|dict(status='failed'));raise ValueError('abandoned audit')
            # Renew before expiration; a reader never starts a full audit.
            if s['status']=='ready' and self.clock()-s['completed_ns']<self.c['audit_interval_seconds']*500_000_000:return
            store(self.root,s|dict(status='running'))
            try:
                if not audit(self.c['index'],self.receipt,self.c['audit_sha256'],self.c['source'],checkpoint):raise ValueError('audit refused')
                checkpoint()
            except AuditInterrupted:
                store(self.root,s|dict(status='stale'));raise
            except BaseException:
                store(self.root,s|dict(status='failed'));raise
            store(self.root,s|dict(status='ready',count=s['count']+1,completed_ns=self.clock()))

    def tick(self):
        # Cheap shared probe; exclusive acquisition only when refresh is needed.
        # Recheck under exclusive lock inside ensure, never trust probe alone.
        try:
            with shared_state(self.root):
                s=self.state()
                if s['status']=='ready' and self.clock()-s['completed_ns']<self.c['audit_interval_seconds']*500_000_000:return
        except BlockingIOError:return
        with reading(self.c['index']),reading(self.c['source']):self.ensure()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path);p.add_argument('--coordinator',required=True,type=Path);p.add_argument('--epoch',required=True)
    p.add_argument('--role',required=True,choices=('initialize','audit','read'));a=p.parse_args()
    stopping=False
    def stop(*_):
        nonlocal stopping
        stopping=True
    def check():
        if stopping:raise AuditInterrupted('service stopping')
    try:
        c=base_config(a.config)
        if a.role=='initialize':initialize(c,a.coordinator,a.epoch);return 0
        if a.role=='audit':
            signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
            g=Auditor(c,a.coordinator,a.epoch,check)
            while not stopping:
                time.sleep(.05)
                if not stopping:g.tick()
            return 0
        g=ReaderGate(c,a.coordinator,a.epoch)
        def lookup(keys):return g.lookup(list(keys),CancellableSupervisor(24,25,1,server).check)
        server=CancelStdio(lookup,WireCaps(8192,8192,32))
        server.tool['description']='Pinned Merkle projection; autonomous local audits, refuses expired/busy audit state; no live freshness or action authorization.'
        server.serve(sys.stdin.buffer,sys.stdout.buffer);return 0
    except AuditInterrupted:
        return 0 if stopping else 2
    except Exception:
        print('CTXVYR autonomous audit or reader refused',file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
