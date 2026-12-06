"""R122 bounded, cancellable wait for a completed autonomous audit."""
import argparse, fcntl, os, sys, time
from contextlib import contextmanager
from pathlib import Path
from autonomous import ReaderGate
from process_gate import base_config
from disk_merkle import DiskIndex
from ctxvyr_segmented_mcp.maintenance import reading
from aco.mcp_stdio import WireCaps
from ctxvyr_adaptive_mcp import CancellableSupervisor
from ctxvyr_local_mcp.protocol_cancel import CancelStdio

@contextmanager
def wait_shared(root, check, seconds=.75):
    if not 0 < seconds <= .75:raise ValueError('wait bound')
    deadline=time.monotonic()+seconds
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        while True:
            check()
            if time.monotonic()>=deadline:raise TimeoutError('audit busy')
            try:fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB);break
            except BlockingIOError:time.sleep(min(.002,max(0,deadline-time.monotonic())))
        check()
        if time.monotonic()>=deadline:raise TimeoutError('audit busy')
        yield
    finally:os.close(fd)

class WaitingReader(ReaderGate):
    def lookup(self,keys,check=lambda:None):
        denied=dict(status='unavailable',response=None,action_authorized=False,reason='verification')
        try:
            with reading(self.c['index']),reading(self.c['source']),wait_shared(self.root,check):
                self.ready()
                with DiskIndex(self.c['index'],self.projection,self.pin) as d:
                    result=d.lookup(self.c['project'],self.c['as_of'],keys)
                if result['status']!='accepted':return denied
                check();self.ready()
                return result
        except Exception:return denied

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path);p.add_argument('--coordinator',required=True,type=Path);p.add_argument('--epoch',required=True);p.add_argument('--role',choices=('read',),required=True);a=p.parse_args()
    try:
        gate=WaitingReader(base_config(a.config),a.coordinator,a.epoch)
        def lookup(keys):return gate.lookup(list(keys),CancellableSupervisor(24,25,1,server).check)
        server=CancelStdio(lookup,WireCaps(8192,8192,32))
        server.tool['description']='Pinned Merkle projection; bounded cancellable audit wait; no live freshness or action authorization.'
        server.serve(sys.stdin.buffer,sys.stdout.buffer);return 0
    except Exception:
        print('CTXVYR waiting reader refused',file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
