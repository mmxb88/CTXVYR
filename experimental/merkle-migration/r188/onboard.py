"""Fresh, explicitly pinned JSON catalog onboarding; no fixture or network dependency."""
import argparse, hashlib, hmac, json, os, re, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from aco.journal import Journal
from ctxvyr_segmented_mcp.segmented import bucket
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
from ctxvyr_merkle_mcp.disk_merkle import persist
from ctxvyr_merkle_mcp.merkle_map import Tree, canonical, manifest_pin
from ctxvyr_merkle_mcp.projection import rows_for
from ctxvyr_cognitive.admission import Gate, envelope
from ctxvyr_cognitive.dependencies import digest, hexhash
from ctxvyr_cognitive.selector import require, unique_object
from ctxvyr_cognitive.gateway import private_read
from ctxvyr_cognitive.versioned import resolve
from ctxvyr_broker.provision import private_directory, write_new, syncdir
from cutover import Cutover, config_pin
from migration import verify_snapshot
from launch_project import directory


def catalog(spec, now, audit='0'*64):
    require(type(spec) is dict and set(spec)=={'project','valid_from','expires_at','constraints'},'invalid spec')
    require(type(spec['project']) is str and re.fullmatch('[a-z][a-z0-9-]{0,31}',spec['project']),'invalid project')
    start,end=spec['valid_from'],spec['expires_at']
    require(type(start) is int and type(end) is int and 0<=start<=now<end<=now+86400,'invalid catalog validity')
    rows=spec['constraints'];require(type(rows) is list and 2<=len(rows)<=512,'invalid constraint count')
    keys=[]; entries=[]; records=[]
    for r in rows:
        require(type(r) is dict and set(r)=={'key','value','domain','mandatory','requires','priority'},'invalid constraint fields')
        k=r['key'];v=r['value']
        require(type(k) is str and re.fullmatch('[a-z][a-z0-9_.-]{0,79}',k) and k not in keys,'invalid or duplicate key')
        require(type(v) is str and 0<len(v.encode('utf-8'))<=4096,'invalid value')
        keys.append(k);entries.append(dict(key=k,domain=r['domain'],mandatory=r['mandatory'],requires=r['requires'],value_sha256=digest(v)))
        records.append(dict(key=k,id=k,slot=k,version=1,priority=r['priority'],valid_from=start,expires_at=end))
    require({bucket(k,2) for k in keys}=={0,1},'both segments required')
    b=dict(schema='r155-v1',audit_sha256=audit,allowed_keys=keys,entries=entries)
    m=dict(schema='r157-v1',bundle_sha256=digest(b),records=records)
    resolve('all context',b,digest(b),audit,keys,m,digest(m),now)
    return b,m


def build(root,spec,at):
    root.mkdir(mode=0o700);source=root/'source';index=root/'index';source.mkdir(mode=0o700);index.mkdir(mode=0o700)
    for i in range(2):
        with Journal(source/f'segment-{i:02d}',spec['project']) as j:
            rows=[dict(id=r['key']+'-1',key=r['key'],kind='constraint',version=1,at=at,source='operator-import',value=r['value'],supersedes=None,expires=None,evidence=[]) for r in spec['constraints'] if bucket(r['key'],2)==i]
            for offset in range(0,len(rows),128):j.commit(f'import-{offset}',rows[offset:offset+128])
    pin=seal_snapshot(source,spec['project'],2);descs=[];hashes={}
    for i in range(2):
        p=next((source/f'segment-{i:02d}').glob('*.sqlite3'));tree=Tree(rows_for(p,spec['project'],at));descs.append(tree.descriptor());hashes.update(persist(index,i,tree))
    receipt=dict(schema='r115-disk-audit-v1',projection=dict(schema='r114-projection-v1',project=spec['project'],as_of=at,source_manifest_sha256=pin,segments=descs),files=hashes)
    write_new(index/'audit.json',canonical(receipt));audit=manifest_pin(receipt);cfg=root/'config.json'
    write_new(cfg,canonical(dict(index=str(index),source=str(source),project=spec['project'],as_of=at,audit_sha256=audit,audit_interval_seconds=2)))
    b,m=catalog(spec,int(time.time()),audit);verify_snapshot(cfg,b,b['allowed_keys'],spec['project'])
    d=root/'sock';d.mkdir(mode=0o700);coord=root/'coord';epoch=uuid.uuid4().hex
    args=['--config',str(cfg),'--coordinator',str(coord),'--epoch',epoch]
    def run(module,*args):subprocess.run([sys.executable,'-I','-B','-m',module,*args],check=True,stdout=subprocess.DEVNULL,timeout=20)
    run('ctxvyr_merkle_mcp.autonomous',*args,'--role','initialize');run('ctxvyr_watchdog.cli','provision',*args,'--limit','8')
    return dict(config=str(cfg),coordinator=str(coord),epoch=epoch,directory=str(d),pin=config_pin(cfg)),b,m


def onboard(private,spec_path,pin):
    require(sys.platform=='linux' and os.geteuid()>0,'nonroot Linux required');os.umask(0o077)
    private=private_directory(private);endpoint=directory(private.parent/'endpoint',0o755)
    require(private.name=='private' and not list(endpoint.iterdir()),'fresh layout required')
    spec_path=Path(spec_path);require(spec_path==private/'import.json','private import.json required')
    raw=private_read(spec_path,2*1024*1024);require(hexhash(pin) and hmac.compare_digest(hashlib.sha256(raw).hexdigest(),pin),'import pin mismatch')
    spec=json.loads(raw,object_pairs_hook=unique_object);catalog(spec,int(time.time()))
    require(spec['project']==private.parent.name,'project mismatch')
    require({p.name for p in private.iterdir()}=={'agents.json','import.json'},'existing or partial onboarding refused')
    from access_policy import read_agents
    require(bool(read_agents(private/'agents.json',os.geteuid())),'no authorized agent')
    # Exclusive persistent reservation precedes any state creation; partial builds are terminal.
    write_new(private/'onboarding.reserved',pin.encode());syncdir(private)
    at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
    e1,b,m=build(private/'engine-a',spec,at);e2,_,_=build(private/'engine-b',spec,at)
    key=os.urandom(32);write_new(private/'key',key);g=Gate(private/'registry',key,spec['project']);p=dict(update=envelope(key,g.project,1,'0'*64,b,m,spec['valid_from'],spec['expires_at']),bundle=b,metadata=m)
    g.provision(p['update'],b,m,b['audit_sha256'],b['allowed_keys']);Cutover(g).bind(p,e1['config'],e1['pin'],digest(p))
    cfg=private/'gateway.json';write_new(cfg,canonical(dict(registry=str(g.root),key_file=str(private/'key'),project=g.project,supervisor_file=str(g.root/'state.json'))))
    manifest=private/'launch.json';write_new(manifest,canonical(dict(gateway=str(cfg),endpoint=str(endpoint),policy=str(private/'agents.json'),engines=[e1,e2])));syncdir(private)
    return dict(project=g.project,sequence=1,constraints=len(b['allowed_keys']),manifest=str(manifest),spec_sha256=pin)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('private');p.add_argument('spec');p.add_argument('sha256');a=p.parse_args()
    try:print(json.dumps(onboard(a.private,a.spec,a.sha256)))
    except (ValueError,OSError,TypeError,KeyError,subprocess.SubprocessError):print('onboarding refused',file=sys.stderr);sys.exit(2)
