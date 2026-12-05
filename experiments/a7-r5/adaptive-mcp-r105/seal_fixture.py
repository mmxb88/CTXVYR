"""R105: use installed companion's no-replace seal on synthetic fixture."""
import json,pathlib,sys,time
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
t=time.perf_counter();pin=seal_snapshot(root,'alpha',32);elapsed=time.perf_counter()-t
(root/'config.json').write_text(json.dumps(dict(root=str(root),project='alpha',as_of='2026-02-10T00:00:00.000000Z',manifest_sha256=pin)))
m=json.loads((root/'snapshot.json').read_text());sizes=[p.stat().st_size for p in sorted(root.glob('segment-*/*.sqlite3'))]
print(json.dumps(dict(events=sum(x['events'] for x in m['segments']),segments=32,seal_seconds=elapsed,pin=pin,segment_bytes=sizes)))
