"""R117 experimental request-driven audit gate for pinned frozen Merkle projections."""
import argparse,json,re,sys,time
from pathlib import Path
from datetime import datetime
from contextlib import ExitStack
from aco.mcp_stdio import WireCaps,_unique,_bad_constant
from ctxvyr_adaptive_mcp import CancellableSupervisor
from ctxvyr_local_mcp.protocol_cancel import CancelStdio
from ctxvyr_segmented_mcp.maintenance import reading
from disk_merkle import DiskIndex
from interruptible_audit import audit, AuditInterrupted
from merkle_map import manifest_pin


def read_json(path,limit):
    if path.is_symlink() or not path.is_file():raise ValueError('file type')
    with path.open('rb') as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('size')
    return json.loads(raw.decode('utf8'),object_pairs_hook=_unique,parse_constant=_bad_constant)


def config(path):
    c=read_json(path,8192)
    if type(c) is not dict or set(c)!={'index','source','project','as_of','audit_sha256','audit_interval_seconds'}:raise ValueError('config fields')
    if any(type(c[k]) is not str for k in ('index','source','project','as_of','audit_sha256')):raise ValueError('config types')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',c['project']) or not re.fullmatch(r'[0-9a-f]{64}',c['audit_sha256']):raise ValueError('scope')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z',c['as_of']):raise ValueError('date')
    datetime.strptime(c['as_of'],'%Y-%m-%dT%H:%M:%S.%fZ')
    if type(c['audit_interval_seconds']) is not int or not 1<=c['audit_interval_seconds']<=300:raise ValueError('interval')
    for k in ('index','source'):
        p=Path(c[k]);
        if not p.is_absolute() or not p.is_dir() or p.is_symlink():raise ValueError('directory')
        c[k]=p.resolve(strict=True)
    if c['index']==c['source'] or c['index'] in c['source'].parents or c['source'] in c['index'].parents:raise ValueError('separate roots required')
    return c


class Gate:
    def __init__(self,c,clock=time.monotonic):
        self.c=c.copy();self.clock=clock;self.failed=False;self.audits=0;self.deadline=0
        with reading(c['index']),reading(c['source']):
            self.receipt=read_json(c['index']/'audit.json',32768)
            if manifest_pin(self.receipt)!=c['audit_sha256']:raise ValueError('receipt pin')
            self.projection=self.receipt['projection'];self.pin=manifest_pin(self.projection)
            if self.projection['project']!=c['project'] or self.projection['as_of']!=c['as_of']:raise ValueError('projection scope')
            # Validate descriptor limits before a potentially expensive audit.
            with DiskIndex(c['index'],self.projection,self.pin):pass
            self.full_audit()

    def full_audit(self,check=lambda:None):
        try:
            if not audit(self.c['index'],self.receipt,self.c['audit_sha256'],self.c['source'],check):raise ValueError('audit refused')
        except AuditInterrupted:
            raise
        except Exception:
            self.failed=True
            raise
        self.audits+=1;self.deadline=self.clock()+self.c['audit_interval_seconds']

    def lookup(self,keys,check=lambda:None):
        denied=dict(status='unavailable',response=None,action_authorized=False,reason='verification')
        if self.failed:return denied
        try:
            with reading(self.c['index']),reading(self.c['source']):
                check()
                if self.clock()>=self.deadline:self.full_audit(check)
                check()
                # Fresh connections avoid retaining SQLite page caches across requests.
                with DiskIndex(self.c['index'],self.projection,self.pin) as d:
                    result=d.lookup(self.c['project'],self.c['as_of'],keys)
                if result['status']!='accepted':return denied
                check()
                if self.clock()>=self.deadline:self.full_audit(check)
                check()
                return result
        except Exception:return denied


def serve(c):
    gate=Gate(c)
    def lookup(keys):
        supervisor=CancellableSupervisor(24,25,1,server)
        return gate.lookup(list(keys),supervisor.check)
    server=CancelStdio(lookup,WireCaps(8192,8192,32))
    server.tool['description']='Read-only pinned Merkle projection; requested rows authenticated, full audits on demand at interval boundaries; no live freshness guarantee or action authorization.'
    server.serve(sys.stdin.buffer,sys.stdout.buffer)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);a=p.parse_args()
    try:serve(config(a.config))
    except Exception:
        print('CTXVYR projection admission or transport failed',file=sys.stderr);return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
