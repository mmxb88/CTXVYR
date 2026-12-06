"""R177: bounded admission for the R176 qualification suite, not runtime capacity.
Never retries failed scenarios or changes the candidate's timeout/budget policy.
"""
import argparse, concurrent.futures, hashlib, json, os, signal, subprocess, time
from pathlib import Path

CASES = {'pre': (21,1984), 'post': (23,2976), 'before': (22,992), 'after': (22,992), 'second': (22,992)}

def receipt_valid(data, mode):
    checks, rows = CASES[mode]
    labels=data.get('checks')
    return (isinstance(labels,list) and len(labels)==checks and len(set(labels))==checks
            and data.get('exact_rows')==rows and data.get('files')==16
            and all(x in labels for x in ('supervisor SIGKILL observed','snapshot integrity unchanged','no separate route manifest')))

def snapshot():
    result={}
    for name in ('cpu.max','cpu.stat','memory.max','memory.events','pids.max'):
        try:result[name]=(Path('/sys/fs/cgroup')/name).read_text().strip()
        except OSError:result[name]=None
    return result

def run_case(mode, python, source, output):
    started=time.monotonic(); dst=output/(mode+'.json'); log=output/(mode+'.log')
    script="import sys,asyncio;sys.path[:0]=sys.argv[1:3];import unified_integration as i;asyncio.run(i.main(sys.argv[3]))"
    command=[python,'-B',str(source/'unix_guard.py'),python,'-B','-c',script,str(source),str(source/'tests'),mode]
    timed_out=False
    with dst.open('xb') as out, log.open('xb') as err:
        proc=subprocess.Popen(command,cwd=source,stdout=out,stderr=err,start_new_session=True)
        try:rc=proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            timed_out=True
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            rc=proc.wait(timeout=5)
    valid=False; checks=rows=0
    if rc==0 and not timed_out:
        try:
            data=json.loads(dst.read_text());valid=receipt_valid(data,mode)
            if valid:checks=len(data['checks']);rows=data['exact_rows']
        except (ValueError,TypeError,KeyError):pass
    return dict(mode=mode,returncode=rc,timed_out=timed_out,valid=valid,checks=checks,rows=rows,
                started=started,finished=time.monotonic(),receipt_sha256=hashlib.sha256(dst.read_bytes()).hexdigest(),log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())

def main():
    p=argparse.ArgumentParser();p.add_argument('--python',required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--width',type=int,choices=(1,2,3,4,5),default=2);a=p.parse_args()
    source=a.source.resolve(strict=True);output=a.output.resolve();output.mkdir(exist_ok=False)
    before=snapshot();start=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.width) as pool:
        futures=[pool.submit(run_case,mode,a.python,source,output) for mode in CASES]
        results=[f.result() for f in futures]
    peak=max(sum(r['started']<=t<r['finished'] for r in results) for t in [r['started'] for r in results])
    report=dict(status='PASS' if all(r['valid'] for r in results) and peak<=a.width else 'FAIL',width=a.width,peak_admitted=peak,elapsed=time.monotonic()-start,checks=sum(r['checks'] for r in results),rows=sum(r['rows'] for r in results),before=before,after=snapshot(),cases=results)
    (output/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));return 0 if report['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
