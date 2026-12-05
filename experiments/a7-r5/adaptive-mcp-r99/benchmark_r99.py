"""Paired sequential/parallel full-digest checks against the same frozen fixture."""
import json, pathlib, tempfile, time, statistics, argparse
from aco.journal import Journal
from segmented import Snapshot, seal, bucket, sha
from parallel_snapshot import ParallelSnapshot
from test_segmented import event, NOW, LATER


def run(n, count):
    with tempfile.TemporaryDirectory(prefix='ctxvyr-r99-') as tmp:
        root=pathlib.Path(tmp); start=time.perf_counter()
        groups=[[] for _ in range(count)]
        for i in range(n):
            k=f'k{i:06d}'; groups[bucket(k,count)].append(event(k,value=f'Valeur {i} — Québec 東京'))
        selected=[g[0]['key'] for g in groups]
        for i,g in enumerate(groups):
            with Journal(root/f'segment-{i:02d}','alpha') as j:
                for first in range(0,len(g),2048):j.commit(f'b-{first}',g[first:first+2048])
                j.commit('revision',[event(selected[i],2,at=NOW,value=f'更新 {i}',expires=LATER if i==1 else None)])
        creation=time.perf_counter()-start
        t=time.perf_counter(); pin=seal(root,'alpha',count); baseline=Snapshot(root,'alpha',pin); candidate=ParallelSnapshot(root,'alpha',pin); admission=time.perf_counter()-t
        before=[sha(p) for p in baseline.paths]; rows=[]
        for i,date in enumerate((NOW,LATER)):
            for size in (1,8,16):
                keys=(selected+[g[1]['key'] for g in groups])[:size]
                if size==16: keys[-1]='missing'
                expected=[]
                for k in keys:
                    if k=='missing': status,value='missing',None
                    elif k in selected:
                        idx=selected.index(k); status='expired' if idx==1 and date==LATER else 'available';value=None if status=='expired' else f'更新 {idx}'
                    else:status,value='available',f'Valeur {int(k[1:])} — Québec 東京'
                    expected.append(dict(key=k,status=status,value=value))
                for label,s in ([('serial',baseline),('parallel',candidate)] if (i+size)%2 else [('parallel',candidate),('serial',baseline)]):
                    t=time.perf_counter(); result=s.lookup(date,keys); ms=(time.perf_counter()-t)*1000
                    assert result==dict(status='accepted',response=dict(results=expected,action_authorized=False),action_authorized=False),result
                    rows.append(dict(mode=label,as_of=date,keys=size,ms=ms,exact=True))
        assert before==[sha(p) for p in baseline.paths]
        return dict(events=sum(x['events'] for x in baseline.manifest['segments']),segment_events=[x['events'] for x in baseline.manifest['segments']],segment_bytes=[p.stat().st_size for p in baseline.paths],fixture_seconds=creation,seal_and_two_admissions_seconds=admission,requests=len(rows),returned_rows=sum(x['keys'] for x in rows),median_ms={m:statistics.median(r['ms'] for r in rows if r['mode']==m) for m in ('serial','parallel')},sqlite_unchanged=True,model_calls=0,rows=rows)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('events',type=int,choices=[250000]); a=p.parse_args()
    print(json.dumps(run(a.events,8),indent=2))
