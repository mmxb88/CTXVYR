"""R189: operator-pinned renewal of unchanged constraints after clean shutdown."""
import contextlib, fcntl, hashlib, hmac, json, os, sys
from pathlib import Path
from ctxvyr_cognitive.admission import envelope, number
from ctxvyr_cognitive.gateway import load, private_read
from ctxvyr_cognitive.selector import require, unique_object
from ctxvyr_merkle_mcp.audited_mcp import config
from ctxvyr_service.stale_socket import service_lock
from ctxvyr_cognitive.dependencies import digest, hexhash
from clean_restart import STOP
from crash_restart import State
from promotion import DOMAIN, wrap, unwrap, dead
from promotion_gateway import Routed
from cutover import route
from generation_lease import Leases
from migration import verify_snapshot
from update_catalog import Publisher, atomic

MAX_EXTENSION=7*86400

def proposal(old, spec, now):
    require(type(spec) is dict and set(spec)=={'project','previous','expires_at'},'invalid renewal fields')
    body=old['update']['body']; end=spec['expires_at']
    require(spec['project']==body['project'] and spec['previous']==digest(body),'wrong project or head')
    require(number(now) and number(end) and body['valid_from']<=now<body['expires_at']<end<=now+MAX_EXTENSION,'invalid renewal validity')
    meta=old['metadata']; records=[]
    for r in meta['records']:
        require(r['valid_from']<=now<r['expires_at'] and r['expires_at']==body['expires_at'],'uniform active validity required')
        records.append(r|{'version':r['version']+1,'expires_at':end})
    return meta|{'records':records}

def renew(gateway,spec_path,pin,hook=lambda _:None):
    require(sys.platform=='linux' and os.geteuid()>0,'nonroot Linux required')
    gateway=Path(gateway); spec_path=Path(spec_path)
    require(spec_path==gateway.parent/'renew.json','private renewal path required')
    raw=private_read(spec_path,65536)
    require(hexhash(pin) and hmac.compare_digest(hashlib.sha256(raw).hexdigest(),pin),'spec pin mismatch')
    spec=json.loads(raw,object_pairs_hook=unique_object)
    routed=Routed(load(gateway)); g=routed.g; endpoint=gateway.parent.parent/'endpoint'; state=State(routed.cut,endpoint)
    with state.own(),g._lock(),contextlib.ExitStack() as stack:
        s=g._read(); r,_=state.cut._validate(s); b=state.read(); now=g._time(s)
        old=r['payload']; meta=proposal(old,spec,now); bundle=old['bundle']
        require(dead(b['owner']) and all(dead(e['pin']) for e in b['engines'].values()),'old process still alive')
        receipt=load(state.receipt_path(b)); require(unwrap(g.key,STOP,receipt)=={'checkpoint':digest(b),'head':b['head']},'invalid clean-stop receipt')
        require(not os.path.lexists(g.root/('group-recovery-'+digest(b))),'current checkpoint already reserved')
        require(not os.path.lexists(state.fault_path(b)),'fault receipt exists')
        stack.enter_context(state.broker_lock()); require(not os.path.lexists(endpoint/'cognitive.sock'),'broker endpoint remains')
        for name,e in sorted(b['engines'].items()):
            fd=Leases(state.cut)._open({'config':name});stack.callback(os.close,fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            d=Path(e['pin']['directory']);stack.enter_context(service_lock(d));require(not os.path.lexists(d/'mcp.sock'),'engine endpoint remains')
            c=config(Path(name)); verify_snapshot(Path(name),bundle|{'audit_sha256':c['audit_sha256']},bundle['allowed_keys'],g.project)
        now=g._time(s); require(proposal(old,spec,now)==meta,'renewal expired during audit')
        u=envelope(g.key,g.project,s['sequence']+1,s['head'],bundle,meta,old['update']['body']['valid_from'],spec['expires_at'])
        p=dict(update=u,bundle=bundle,metadata=meta); body,latest=g._check(u,bundle,meta,bundle['audit_sha256'],bundle['allowed_keys'],now)
        Publisher.validate_next(None,s,body,latest)
        new=route(p,r['config'],r['config_sha256']); candidate=dict(project=g.project,sequence=body['sequence'],head=digest(body),last_time=now,latest=latest,route=new)
        state.cut._validate(candidate); checkpoint=b|{'head':candidate['head'],'route':new}
        # Stage a receipt for the new checkpoint before the atomic registry commit. An orphan receipt cannot authorize the old head.
        dst=state.receipt_path(checkpoint); wrapped=wrap(g.key,STOP,{'checkpoint':digest(checkpoint),'head':candidate['head']})
        if os.path.lexists(dst):require(load(dst)==wrapped,'conflicting staged receipt')
        else:atomic(dst,json.dumps(wrapped,sort_keys=True).encode())
        hook('staged'); state.cut._validate(s)
        now=g._time(s); require(proposal(old,spec,now)==meta,'renewal expired before commit')
        candidate['last_time']=now; state.cut._validate(candidate)
        g._write(candidate|{'supervisor':wrap(g.key,DOMAIN,checkpoint)});hook('committed')
        return dict(sequence=body['sequence'],head=candidate['head'],expires_at=spec['expires_at'],checkpoint=digest(checkpoint),status='RENEWED_STOPPED')

if __name__=='__main__':
    try:
        if len(sys.argv)!=4:raise ValueError('usage: renew.py GATEWAY RENEW_JSON SHA256')
        print(json.dumps(renew(*sys.argv[1:])))
    except (ValueError,OSError,KeyError,TypeError):print('renewal refused',file=sys.stderr);sys.exit(2)
