"""Persistent frozen Merkle projection with separate full audit."""
from contextlib import ExitStack
from pathlib import Path
import hashlib, json, os, sqlite3
from merkle_map import lookup, manifest_pin, canonical


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def files(root,i):
    return root/f'rows-{i:02d}.sqlite3',root/f'nodes-{i:02d}.bin'


def persist(root,i,tree):
    db,nodes=files(root,i)
    if db.exists() or nodes.exists():raise FileExistsError('segment exists')
    conn=sqlite3.connect(db)
    try:
        conn.execute('PRAGMA journal_mode=DELETE')
        conn.execute('CREATE TABLE rows(i INTEGER PRIMARY KEY,k TEXT NOT NULL UNIQUE COLLATE BINARY,status TEXT NOT NULL,value TEXT)')
        conn.executemany('INSERT INTO rows VALUES(?,?,?,?)',((i,*r) for i,r in enumerate(tree.rows)))
        conn.commit()
    finally:conn.close()
    with nodes.open('xb') as f:
        for level in tree.levels:f.write(b''.join(level))
    return {p.name:digest(p) for p in (db,nodes)}


class DiskIndex:
    def __init__(self,root,manifest,pin):
        if manifest_pin(manifest)!=pin or manifest.get('schema')!='r114-projection-v1':raise ValueError('projection pin')
        seg=manifest['segments']
        if type(seg) is not list or not 1<=len(seg)<=32:raise ValueError('segment count')
        for d in seg:
            if type(d['count']) is not int or not 0<=d['count']<=1000000 or len(bytes.fromhex(d['root']))!=32:raise ValueError('descriptor')
        self.root=Path(root).resolve(strict=True);self.manifest=json.loads(canonical(manifest));self.pin=pin;self.stack=ExitStack();self.opened={}
    def __enter__(self):return self
    def __exit__(self,*exc):self.stack.close();self.opened.clear()
    def segment(self,i):
        if i not in self.opened:
            db,nodes=files(self.root,i)
            if any(p.is_symlink() or not p.is_file() for p in (db,nodes)):raise ValueError('file type')
            n=self.manifest['segments'][i]['count'];width=1<<max(0,(n-1).bit_length()) if n else 1
            with ExitStack() as local:
                f=local.enter_context(nodes.open('rb'))
                if os.fstat(f.fileno()).st_size!=(2*width-1)*32:raise ValueError('node extent')
                conn=sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)
                local.callback(conn.close);conn.execute('PRAGMA trusted_schema=OFF');conn.execute('PRAGMA query_only=ON');conn.execute('PRAGMA cache_size=-128')
                self.opened[i]=(conn,f,width,n)
                self.stack.enter_context(local.pop_all())
        return self.opened[i]
    def prove(self,i,key):
        conn,f,width,n=self.segment(i)
        def row_at(pos):
            r=conn.execute('SELECT i,k,status,value FROM rows WHERE i=?',(pos,)).fetchone()
            if r is None:raise ValueError('missing index row')
            return r
        def member(r):
            pos=r[0];path=[];w=width;offset=0
            if type(pos) is not int or not 0<=pos<n:raise ValueError('rank')
            while w>1:
                h=os.pread(f.fileno(),32,(offset+(pos^1))*32)
                if len(h)!=32:raise ValueError('short node')
                path.append(h);offset+=w;pos//=2;w//=2
            return (r[0],tuple(r[1:]),tuple(path))
        right=conn.execute('SELECT i,k,status,value FROM rows WHERE k>=? COLLATE BINARY ORDER BY k COLLATE BINARY LIMIT 1',(key,)).fetchone()
        if right is not None and right[1]==key:return ('member',member(right))
        pos=right[0] if right is not None else n
        return ('absent',member(row_at(pos-1)) if pos else None,member(right) if right is not None else None)
    def lookup(self,project,date,keys):
        return lookup(self.manifest,self.pin,project,date,keys,self.prove)


def audit(root,receipt,pin,source=None):
    """Full explicit scan; trusted receipt pin and quiescent directories required."""
    if manifest_pin(receipt)!=pin or receipt.get('schema')!='r115-disk-audit-v1':raise ValueError('audit pin')
    root=Path(root).resolve(strict=True);expected=receipt['files'];paths=[p for i in range(len(receipt['projection']['segments'])) for p in files(root,i)]
    if set(expected)!={p.name for p in paths}:raise ValueError('inventory')
    if {p.name for p in root.iterdir()}!=set(expected)|{'audit.json'}:raise ValueError('unexpected inventory')
    m=root/'audit.json'
    if m.is_symlink() or not m.is_file() or m.read_bytes()!=canonical(receipt):raise ValueError('stored receipt')
    for p in paths:
        if p.is_symlink() or not p.is_file() or digest(p)!=expected[p.name]:raise ValueError('index digest mismatch')
    if source is not None:
        from ctxvyr_segmented_mcp.segmented import inventory
        from ctxvyr_segmented_mcp.maintenance import reading
        with reading(source) as s:
            m=s/'snapshot.json'
            if digest(m)!=receipt['projection']['source_manifest_sha256']:raise ValueError('source pin')
            data=json.loads(m.read_text());paths=inventory(s,data['project'],data['count'])
            if [digest(p) for p in paths]!=[x['sha256'] for x in data['segments']]:raise ValueError('source digest')
    return True
