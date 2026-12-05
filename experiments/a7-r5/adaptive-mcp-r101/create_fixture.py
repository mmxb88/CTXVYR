"""Create a new synthetic one-million-event frozen snapshot, not a production migration."""
import json, pathlib, sys, time
from aco.journal import Journal
from segmented import bucket, seal
from test_segmented import event, NOW

N=1000000
COUNT=32
root=pathlib.Path(sys.argv[1]).resolve()
root.mkdir(exist_ok=False)
t=time.perf_counter()
groups=[[] for _ in range(COUNT)]
for i in range(N):
    k=f'k{i:06d}'
    groups[bucket(k,COUNT)].append(i)
selected=[]
for i,g in enumerate(groups):
    key=f'k{g[0]:06d}';selected.append(key)
    with Journal(root/f'segment-{i:02d}','alpha') as j:
        for first in range(0,len(g),2048):
            j.commit(f'b-{first}',[event(f'k{v:06d}',value=f'Valeur {v} — Québec 東京') for v in g[first:first+2048]])
        j.commit('revision',[event(key,2,at='2026-02-05T00:00:00.000000Z',value=f'更新 {i}',expires=NOW if i==1 else None)])
creation=time.perf_counter()-t


(root/'expected.json').write_text(json.dumps([dict(key=k,status='expired' if i==1 else 'available',value=None if i==1 else f'更新 {i}') for i,k in enumerate(selected)],ensure_ascii=False))
print(json.dumps(dict(events=N+COUNT,creation_seconds=creation),indent=2))
