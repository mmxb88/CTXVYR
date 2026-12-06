"""R117 full audit with cooperative cancellation, not a freshness shortcut."""
import json
from pathlib import Path
from ctxvyr_segmented_mcp.interruptible import all_digests
from ctxvyr_segmented_mcp.segmented import inventory
from disk_merkle import files
from merkle_map import canonical, manifest_pin

class AuditInterrupted(RuntimeError):
    """Only the request-owner checkpoint can interrupt an audit without latching."""


def audit(root, receipt, pin, source, check=lambda: None):
    # Caller holds both shared directory locks for the complete audit.
    def checkpoint():
        try:
            check()
        except Exception as exc:
            raise AuditInterrupted('request interrupted') from exc
    def regular(p):
        if p.is_symlink() or not p.is_file():
            raise ValueError('file type')
    checkpoint()
    if manifest_pin(receipt)!=pin or receipt.get('schema')!='r115-disk-audit-v1':
        raise ValueError('audit pin')
    root=Path(root).resolve(strict=True)
    source=Path(source).resolve(strict=True)
    expected=receipt['files']
    paths=[p for i in range(len(receipt['projection']['segments'])) for p in files(root,i)]
    m=root/'audit.json'; sm=source/'snapshot.json'
    def index_layout():
        checkpoint()
        if set(expected)!={p.name for p in paths} or {p.name for p in root.iterdir()}!=set(expected)|{'audit.json'}:
            raise ValueError('index inventory')
        regular(m)
        with m.open('rb') as f:
            if f.read(32769)!=canonical(receipt):raise ValueError('stored receipt')
        for p in paths:regular(p)
    index_layout();regular(sm)
    # Bound manifest size as in the original segmented admission.
    with sm.open('rb') as f:raw=f.read(16385)
    from hashlib import sha256
    if len(raw)>16384 or sha256(raw).hexdigest()!=receipt['projection']['source_manifest_sha256']:
        raise ValueError('source pin')
    data=json.loads(raw)
    source_paths=inventory(source,data['project'],data['count'])
    hashes=all_digests(paths+source_paths,checkpoint)
    if hashes!=[expected[p.name] for p in paths]+[x['sha256'] for x in data['segments']]:
        raise ValueError('audit digest mismatch')
    index_layout();regular(sm)
    with sm.open('rb') as f:
        if f.read(16385)!=raw:raise ValueError('source manifest changed')
    if inventory(source,data['project'],data['count'])!=source_paths:raise ValueError('source inventory changed')
    checkpoint()
    return True
