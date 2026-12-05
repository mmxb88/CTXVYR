"""R105: synthetic million-event fixture, no real project writes."""
import json, pathlib, sys, time
from aco.journal import Journal
from ctxvyr_segmented_mcp.segmented import bucket
N=1000000; COUNT=32
NOW='2026-02-10T00:00:00.000000Z'
def event(key, version=1, **kw):
    return dict(id=f'{key}-{version}',key=key,kind='constraint',version=version,at='2026-02-01T00:00:00.000000Z',source='r105-synthetic',value=f'{key} — Québec 東京',supersedes=None if version==1 else f'{key}-{version-1}',expires=None,evidence=[])|kw
root=pathlib.Path(sys.argv[1]).resolve();root.mkdir(exist_ok=False)
t=time.perf_counter();groups=[[] for _ in range(COUNT)]
for i in range(N):
    k=f'k{i:06d}';groups[bucket(k,COUNT)].append(k)
expected=[]
for i,g in enumerate(groups):
    k=g[0]
    with Journal(root/f'segment-{i:02d}','alpha') as j:
        for first in range(0,len(g),2048):j.commit(f'b-{first}',[event(x) for x in g[first:first+2048]])
        j.commit('revision',[event(k,2,at='2026-02-05T00:00:00.000000Z',value=f'更新 {i}',expires=NOW if i==1 else None)])
    expected.append(dict(key=k,status='expired' if i==1 else 'available',value=None if i==1 else f'更新 {i}'))
(root/'expected.json').write_text(json.dumps(expected,ensure_ascii=False))
print(json.dumps(dict(events=N+COUNT,segments=COUNT,creation_seconds=time.perf_counter()-t)))
