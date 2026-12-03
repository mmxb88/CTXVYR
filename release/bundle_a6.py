"""Build and verify an unsigned, pinned a6 candidate bundle; local only."""
import argparse, hashlib, json, stat, zipfile
from pathlib import Path
PINNED = {'ACO-a6-build.log': 'cff913184eb9b4ab8d0d585084808c050a470f21459e93da3480866063cf4441', 'ACO-a6-candidate-SHA256.txt': '3ab3420491a6520e6a63dbf95fa5f226b4d8e6875a8df3d7443dfa85fd416035', 'ACO-a6-installed.log': 'a8f4c6828e70fb33e46330548931b3ec6309469e5a4dcfb3ee4f4245b420dfc2', 'ACO-a6-phase2-SHA256.txt': '366e6e54fa52b32743bf1fc49bcb46032e97861caedb008a1f19381ed1e7d8fe', 'ACO-a6-phase2-evidence.zip': '8db263f5bdd06e44ce5d2a1ed466dca581be33475a141708f8e69c87f4e86b69', 'ACO-a6-phase3-sources.zip': '9e4538825af0158a8decf892f5e27d4abd2be653acd42a46cbf47e69e51a520c', 'ACO-a6-phase3-suite.log': '78e9ddc0d9d732d2f84478b587d0943e3ee178b74d7f5bd70c5d6df8c9f5226a', 'ACO-a6-recovered-suite.log': 'e8191a31ab7ae84c74ba0fcbae006cb70896eed876123aabc1b6d26814173005', 'ACO-a6-recovered-tests.zip': '1091d39f0ab4bc6893c4acd7358303c222b048c4d8e1dfac2d40055c69ca3b97', 'ACO-a6-rollback.log': '7bea073f79378d48a48bcf7c77d7c97ddcd72ad878bb2861a1cf921b85b5acaf', 'GUIDE.md': '748ca86aaadf49ea7d77ca89980924785a12411bd7e2f4606d23f813b62ba568', 'QUALIFICATION.md': 'd6e0be5839b38a854cad8e0f452618f7db521588e3657f5cbd375274cd8a60b1', 'ai_context_optimizer-0.1.0a5-py3-none-any.whl': '04779b0c810d8898083ca9f537b9ea2b793072196dbdd3181ee28eb8b5eb19b3', 'ai_context_optimizer-0.1.0a6-py3-none-any.whl': '395d821c680efd70cd9460378e94a8a5cb7589e749ae1e0ae39e753ff420b9be'}
NAMES = set(PINNED) | {'bundle.py'}
MANIFEST = 'manifest.json'
CAP = 2 * 1024 * 1024

def sha(raw): return hashlib.sha256(raw).hexdigest()

def read(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_size > CAP: raise ValueError('invalid file: '+p.name)
    with p.open('rb') as f: raw=f.read(CAP+1)
    if len(raw)!=s.st_size or len(raw)>CAP: raise ValueError('file changed or too large')
    return raw

def manifest(files):
    if set(files)!=NAMES or any(sha(files[k])!=v for k,v in PINNED.items()): raise ValueError('pinned artifact mismatch')
    return (json.dumps(dict(schema='aco-private-bundle-v1',version='0.1.0a6',status='private-candidate-unsigned',runtime_commit='9e3d946f85b49e645381795672ea37ee13178c6b',files={k:dict(bytes=len(v),sha256=sha(v)) for k,v in sorted(files.items())}),sort_keys=True,indent=2)+'\n').encode('ascii')

def verify(root):
    root=Path(root)
    if {p.name for p in root.iterdir()}!=NAMES|{MANIFEST}: raise ValueError('missing or unexpected bundle file')
    files={k:read(root/k) for k in NAMES}
    if read(root/MANIFEST)!=manifest(files): raise ValueError('manifest mismatch')
    return sha(read(root/MANIFEST))

def build(root,target):
    root=Path(root)
    files={k:read(root/k) for k in NAMES}
    files[MANIFEST]=manifest(files)
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_STORED) as z:
        for name,data in sorted(files.items()):
            item=zipfile.ZipInfo(name,date_time=(2026,12,3,0,0,0)); item.create_system=3; item.external_attr=0o100644<<16
            z.writestr(item,data)

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='action',required=True)
    v=s.add_parser('verify'); v.add_argument('directory',type=Path)
    b=s.add_parser('build'); b.add_argument('directory',type=Path); b.add_argument('target',type=Path)
    a=p.parse_args()
    try:
        if a.action=='verify': print('OK manifest SHA-256:',verify(a.directory))
        else: build(a.directory,a.target)
    except (OSError,ValueError) as exc: p.exit(2,'bundle refused: '+str(exc)+'\n')

if __name__=='__main__': main()
