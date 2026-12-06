"""R190 operator CLI. Never automatically authorize or start a recovery."""
import argparse, json, os, sys, asyncio
from pathlib import Path
from ctxvyr_cognitive.dependencies import digest
from ctxvyr_cognitive.gateway import load
from ctxvyr_cognitive.selector import require
from promotion_gateway import Routed
from crash_restart import State
from clean_restart import STOP, approve_resume
from promotion import unwrap, dead
from onboard import onboard
from renew import renew
from launch_project import serve, directory


def access(private):
    require(sys.platform=='linux' and os.geteuid()>0,'nonroot Linux service required')
    private=directory(private,0o700);require(private.name=='private','private project directory required')
    r=Routed(load(private/'gateway.json'));require(r.g.root.parent==private and r.g.project==private.parent.name,'project mismatch')
    return r,State(r.cut,private.parent/'endpoint')


def status(private):
    r,state=access(private);g=r.g
    with g._lock():
        s=g._read();route,_=r.cut._validate(s);body=route['payload']['update']['body'];now=g._time(s)
        result=dict(project=g.project,sequence=s['sequence'],head=s['head'],expires_at=body['expires_at'],catalog_valid=body['valid_from']<=now<body['expires_at'],constraints=len(route['payload']['bundle']['allowed_keys']),state='NOT_STARTED')
        if 'supervisor' in s:
            b=state.read();result['checkpoint']=digest(b)
            result['state']='OWNER_PRESENT' if not dead(b['owner']) else 'OWNER_ABSENT'
            if result['state']=='OWNER_ABSENT' and os.path.lexists(state.receipt_path(b)):
                receipt=load(state.receipt_path(b));require(unwrap(g.key,STOP,receipt)=={'checkpoint':digest(b),'head':b['head']},'invalid stop receipt')
                result['state']='CLEAN_STOP_RECORDED'
            result['reserved']=os.path.lexists(g.root/('group-recovery-'+digest(b)))
        return result


def clean_plan(state, start, end):
    g=state.g;s=g._read();r,_=state.cut._validate(s);b=state.read();now=g._time(s);cat=r['payload']['update']['body']
    require(cat['valid_from']<=now<cat['expires_at'],'catalog inactive')
    require(type(start) is int and type(end) is int and start<=now<end<=min(start+600,cat['expires_at']),'invalid approval window')
    require(dead(b['owner']) and all(dead(e['pin']) for e in b['engines'].values()),'old process still alive')
    require(not os.path.lexists(g.root/('group-recovery-'+digest(b))),'checkpoint reserved')
    receipt=load(state.receipt_path(b));require(unwrap(g.key,STOP,receipt)=={'checkpoint':digest(b),'head':b['head']},'invalid stop receipt')
    return dict(checkpoint=digest(b),head=b['head'],receipt=digest(receipt),valid_from=start,expires_at=end)


def plan(private,start,end,pin=None):
    r,state=access(private);g=r.g
    with state.own(),g._lock():
        b=clean_plan(state,start,end)
        if pin is None:return dict(mode='clean',request=b,sha256=digest(b))
        return approve_resume(g.key,b,pin)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('private',type=Path);sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('status')
    for name in ('onboard','renew'):
        a=sub.add_parser(name);a.add_argument('sha256')
    for name in ('plan-clean','approve-clean'):
        a=sub.add_parser(name);a.add_argument('valid_from',type=int);a.add_argument('expires_at',type=int)
        if name=='approve-clean':a.add_argument('sha256')
    a=sub.add_parser('start');a.add_argument('--approval',action='store_true')
    a=p.parse_args();d=a.private
    try:
        if a.command=='status':out=status(d)
        elif a.command=='onboard':out=onboard(d,d/'import.json',a.sha256)
        elif a.command=='renew':out=renew(d/'gateway.json',d/'renew.json',a.sha256)
        elif a.command in ('plan-clean','approve-clean'):out=plan(d,a.valid_from,a.expires_at,getattr(a,'sha256',None))
        else:
            access(d);asyncio.run(serve(load(d/'launch.json',65536),load(d/'approval.json',65536) if a.approval else None));return 0
        print(json.dumps(out,sort_keys=True));return 0
    except (OSError,ValueError,TypeError,KeyError):print('operation refused',file=sys.stderr);return 2

if __name__=='__main__':sys.exit(main())
