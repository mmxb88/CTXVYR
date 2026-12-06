"""Resume a disposable synthetic fixture using original exact Journal commits.
Run on a copy only; validate every prior checkpoint by exact replay. No seal here.
"""
import json,pathlib,sys,time
from aco.journal import Journal
from ctxvyr_segmented_mcp.segmented import bucket
from ctxvyr_segmented_mcp.maintenance import maintenance
N=1000000; COUNT=32; NOW='2026-02-10T00:00:00.000000Z'
def event(key,version=1,**kw):
    return dict(id=f'{key}-{version}',key=key,kind='constraint',version=version,at='2026-02-01T00:00:00.000000Z',source='r105-synthetic',value=f'{key} — Québec 東京',supersedes=None if version==1 else f'{key}-{version-1}',expires=None,evidence=[])|kw
root=pathlib.Path(sys.argv[1]).resolve(strict=True);start,end=map(int,sys.argv[2:]);assert 0<=start<end<=COUNT
groups=[[] for _ in range(COUNT)]
for i in range(N):
    k=f'k{i:06d}';groups[bucket(k,COUNT)].append(k)
results=[];t=time.perf_counter()
with maintenance(root):
    if (root/'snapshot.json').exists():raise ValueError('sealed fixture')
    for i in range(start,end):
        g=groups[i];k=g[0];seg=root/f'segment-{i:02d}'
        with Journal(seg,'alpha') as j:
            before=j._db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            for first in range(0,len(g),2048):j.commit(f'b-{first}',[event(x) for x in g[first:first+2048]])
            j.commit('revision',[event(k,2,at='2026-02-05T00:00:00.000000Z',value=f'更新 {i}',expires=NOW if i==1 else None)])
            after=j._db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            assert after==len(g)+1
            assert j._db.execute('PRAGMA quick_check').fetchall()==[('ok',)]
            assert j._db.execute('SELECT COUNT(*) FROM checkpoints').fetchone()[0]==(len(g)+2047)//2048+1
        results.append(dict(segment=i,before=before,after=after))
    if end==COUNT:
        expected=[dict(key=g[0],status='expired' if i==1 else 'available',value=None if i==1 else f'更新 {i}') for i,g in enumerate(groups)]
        (root/'expected.json').write_text(json.dumps(expected,ensure_ascii=False))
print(json.dumps(dict(segments=results,seconds=time.perf_counter()-t)))
