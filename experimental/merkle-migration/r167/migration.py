"""R164 offline migration preflight. No state write, no live cutover or approval.
Run in the trusted service context with quiescent, separate snapshots.
"""
import hashlib,hmac,json
from pathlib import Path
from ctxvyr_cognitive.admission import Gate,envelope,tag
from ctxvyr_cognitive.dependencies import digest,hexhash
from ctxvyr_cognitive.selector import require,unique_object
from ctxvyr_merkle_mcp.disk_merkle import DiskIndex
from ctxvyr_merkle_mcp.interruptible_audit import audit
from ctxvyr_merkle_mcp.merkle_map import manifest_pin
from ctxvyr_merkle_mcp.audited_mcp import config,read_json
from ctxvyr_segmented_mcp.maintenance import reading
from update_catalog import Publisher

def verify_snapshot(path,bundle,keys,project):
    c=config(path);require(c['project']==project,'snapshot project mismatch')
    require(c['audit_sha256']==bundle['audit_sha256'],'snapshot pin mismatch')
    receipt=read_json(c['index']/'audit.json',32768)
    projection=receipt['projection'];expected={e['key']:e['value_sha256'] for e in bundle['entries']}
    require(projection['project']==project and projection['as_of']==c['as_of'],'projection identity mismatch')
    with reading(c['index']),reading(c['source']):
        require(audit(c['index'],receipt,c['audit_sha256'],c['source']),'audit failure')
        with DiskIndex(c['index'],projection,manifest_pin(projection)) as d:
            for i in range(0,len(keys),16):
                batch=keys[i:i+16];r=d.lookup(project,c['as_of'],batch)
                require(r['status']=='accepted','lookup refused');rows=r['response']['results']
                require([r['key'] for r in rows]==batch,'lookup order mismatch')
                for row in rows:
                    require(row['status']=='available' and digest(row['value'])==expected[row['key']],'snapshot value mismatch')
        require(audit(c['index'],receipt,c['audit_sha256'],c['source']),'post audit failure')
    return c,len(keys)

def preflight(gate,old_payload,old_config,new_payload,new_config,approved_pin):
    """Read-only with respect to admission state; independent pin covers proposed payload.
    Receipt is diagnostic only, not a capability to activate a snapshot later.
    """
    with gate._lock():
        return _preflight_locked(gate,old_payload,old_config,new_payload,new_config,approved_pin)

def _preflight_locked(gate,old_payload,old_config,new_payload,new_config,approved_pin):
    require(hexhash(approved_pin) and hmac.compare_digest(digest(new_payload),approved_pin),'approval pin mismatch')
    s=gate._read();now=gate._time(s)
    old=old_payload;new=new_payload
    require(set(old)==set(new)=={'update','bundle','metadata'},'invalid migration payload')
    for p in (old,new):
        require(type(p['bundle']['allowed_keys']) is list,'invalid scope')
    ob,ol=gate._check(old['update'],old['bundle'],old['metadata'],old['bundle']['audit_sha256'],old['bundle']['allowed_keys'],now)
    require(s['head']==digest(ob) and s['sequence']==ob['sequence'] and s['latest']==ol,'old catalog not current')
    nb,nl=gate._check(new['update'],new['bundle'],new['metadata'],new['bundle']['audit_sha256'],new['bundle']['allowed_keys'],now)
    Publisher.validate_next(None,s,nb,nl)
    # Scope expansion needs a separate access-control migration; no silent new keys.
    require(new['bundle']['allowed_keys']==old['bundle']['allowed_keys'],'scope changed')
    require(old['bundle']['audit_sha256']!=new['bundle']['audit_sha256'],'same snapshot')
    oc=config(old_config);nc=config(new_config)
    require(nc['as_of']>=oc['as_of'],'projection date rollback')
    for a in (oc['source'],oc['index']):
        for b in (nc['source'],nc['index']):
            a,b=Path(a).resolve(),Path(b).resolve()
            require(a!=b and a not in b.parents and b not in a.parents,'snapshot paths overlap')
    _,nold=verify_snapshot(old_config,old['bundle'],old['bundle']['allowed_keys'],gate.project)
    _,nnew=verify_snapshot(new_config,new['bundle'],new['bundle']['allowed_keys'],gate.project)
    end=gate._time(s)
    require(end>=now and end<min(ob['expires_at'],nb['expires_at']),'update expired during check')
    # Revalidate individual constraint validity at the end, not just envelopes.
    for p in (old,new):
        gate._check(p['update'],p['bundle'],p['metadata'],p['bundle']['audit_sha256'],p['bundle']['allowed_keys'],end)
    return dict(status='PREFLIGHT_ONLY',old_head=s['head'],candidate_head=digest(nb),old_audit=old['bundle']['audit_sha256'],new_audit=new['bundle']['audit_sha256'],old_rows=nold,new_rows=nnew,sequence=nb['sequence'],changed_ids=sorted(i for i in nl if nl[i]!=ol.get(i)),approved_pin=approved_pin)
