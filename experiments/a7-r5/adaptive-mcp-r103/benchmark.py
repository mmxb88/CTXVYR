"""R102 paired separate-process admission measurement, unchanged lookup."""
import argparse, json, pathlib, resource, statistics, time
from four_worker_snapshot import FourWorkerSnapshot
from streaming_snapshot import StreamingSnapshot

p=argparse.ArgumentParser();p.add_argument('mode',choices=['baseline','streaming']);p.add_argument('root',type=pathlib.Path);a=p.parse_args()
c=json.loads((a.root/'config.json').read_text());expected=json.loads((a.root/'expected.json').read_text())
cls=StreamingSnapshot if a.mode=='baseline' else FourWorkerSnapshot
start=time.perf_counter();s=cls(a.root,c['project'],c['manifest_sha256']);admit=time.perf_counter()-start
admit_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
rows=[]
for n in (4,8,16):
    for rep in range(2):
        subset=expected[:n] if rep==0 else expected[:n-1]+[dict(key='missing',status='missing',value=None)]
        start=time.perf_counter();result=s.lookup(c['as_of'],[x['key'] for x in subset]);ms=(time.perf_counter()-start)*1000
        assert result==dict(status='accepted',response=dict(results=subset,action_authorized=False),action_authorized=False),result
        rows.append(dict(keys=n,rep=rep+1,ms=ms,exact=True))
print(json.dumps(dict(mode=a.mode,events=sum(x['events'] for x in s.manifest['segments']),segments=len(s.paths),admission_seconds=admit,admission_maxrss_kib=admit_rss,final_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,requests=len(rows),returned_rows=sum(x['keys'] for x in rows),median_ms=statistics.median(x['ms'] for x in rows),rows=rows),indent=2))
