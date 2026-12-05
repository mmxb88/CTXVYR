"""R98 synthetic same-project frozen snapshot benchmark."""
import json,pathlib,tempfile,time,statistics
from aco.journal import Journal
from segmented import Snapshot,seal,bucket,sha
from test_segmented import event,NOW,LATER

N=100000
COUNT=4
with tempfile.TemporaryDirectory(prefix='ctxvyr-r98-') as tmp:
    root=pathlib.Path(tmp)
    start=time.perf_counter(); groups=[[] for _ in range(COUNT)]
    for i in range(N):
        k=f'k{i:06d}';groups[bucket(k,COUNT)].append(event(k,value=f'Valeur {i} — Québec 東京'))
    selected=[group[0]['key'] for group in groups]
    for i,g in enumerate(groups):
        k=selected[i]
        with Journal(root/f'segment-{i:02d}','alpha') as j:
            for first in range(0,len(g),2048):j.commit(f'b-{first}',g[first:first+2048])
            j.commit('revision',[event(k,2,at=NOW,value=f'更新 {i}',expires=LATER if i==1 else None)])
    creation=time.perf_counter()-start
    t=time.perf_counter();pin=seal(root,'alpha',COUNT);s=Snapshot(root,'alpha',pin);admission=time.perf_counter()-t
    before=[sha(p) for p in s.paths];rows=[]
    for date in (NOW,LATER):
        for count in (4,8,16):
            keys=selected+[g[j]['key'] for j in range(1,count//4) for g in groups]
            if count==16:keys[-1]='missing'
            expected=[]
            for k in keys:
                if k=='missing':status,value='missing',None
                elif k in selected:
                    i=selected.index(k);status='expired' if i==1 and date==LATER else 'available';value=None if status=='expired' else f'更新 {i}'
                else:status,value='available',f'Valeur {int(k[1:])} — Québec 東京'
                expected.append(dict(key=k,status=status,value=value))
            for rep in range(3):
                t=time.perf_counter();out=s.lookup(date,keys);ms=(time.perf_counter()-t)*1000
                assert out==dict(status='accepted',response=dict(results=expected,action_authorized=False),action_authorized=False),out
                rows.append(dict(as_of=date,keys=count,ms=ms,exact=True))
    assert before==[sha(p) for p in s.paths]
    print(json.dumps(dict(schema='r98-benchmark-v1',project='alpha',segments=COUNT,events=sum(x['events'] for x in s.manifest['segments']),segment_events=[x['events'] for x in s.manifest['segments']],segment_bytes=[p.stat().st_size for p in s.paths],fixture_seconds=creation,seal_and_admit_seconds=admission,requests=len(rows),returned_rows=sum(x['keys'] for x in rows),median_ms=statistics.median(x['ms'] for x in rows),max_ms=max(x['ms'] for x in rows),sqlite_unchanged=True,model_calls=0,rows=rows),indent=2))
