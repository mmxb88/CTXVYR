"""Separate read-only admission phase for synthetic R101 fixture."""
import json,pathlib,sys,time
from segmented import seal
from test_segmented import NOW
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
t=time.perf_counter();pin=seal(root,'alpha',32);elapsed=time.perf_counter()-t
(root/'config.json').write_text(json.dumps(dict(root=str(root),project='alpha',as_of=NOW,manifest_sha256=pin)))
manifest=json.loads((root/'snapshot.json').read_text())
print(json.dumps(dict(events=sum(x['events'] for x in manifest['segments']),segment_events=[x['events'] for x in manifest['segments']],segment_bytes=[p.stat().st_size for p in sorted(root.glob('segment-*/*.sqlite3'))],seal_seconds=elapsed,pin=pin),indent=2))
