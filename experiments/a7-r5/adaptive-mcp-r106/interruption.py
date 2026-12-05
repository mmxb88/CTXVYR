"""R105 process-kill injection at real manifest publication boundaries.
Synthetic temporary fixtures only. No power-loss simulation.
"""
import hashlib, json, os, pathlib, signal, subprocess, sys, tempfile
from recovery import recover
from aco.journal import Journal, canonical
from ctxvyr_segmented_mcp.segmented import bucket, sha
from ctxvyr_segmented_mcp.streaming_snapshot import StreamingSnapshot, inspect_streaming
from ctxvyr_segmented_mcp.seal_snapshot import seal_snapshot
NOW='2026-02-10T00:00:00.000000Z'
STAGES=('before_file_fsync','after_file_fsync','after_link','before_directory_fsync','after_directory_fsync')

def child(root, stage):
    import ctxvyr_segmented_mcp.seal_snapshot as mod
    real_fsync, real_link = mod.os.fsync, mod.os.link
    count=0
    def kill():
        os.kill(os.getpid(),signal.SIGKILL)
    def fsync(fd):
        nonlocal count
        count+=1
        if (count==1 and stage=='before_file_fsync') or (count==2 and stage=='before_directory_fsync'):kill()
        real_fsync(fd)
        if (count==1 and stage=='after_file_fsync') or (count==2 and stage=='after_directory_fsync'):kill()
    def link(src,dst,**kw):
        real_link(src,dst,**kw)
        if stage=='after_link':kill()
    mod.os.fsync=fsync;mod.os.link=link
    seal_snapshot(root,'alpha',2)
    raise AssertionError('expected SIGKILL not reached')

def parent():
    results=[]
    for stage in STAGES:
        with tempfile.TemporaryDirectory(prefix='ctxvyr-r105-crash-') as tmp:
            root=pathlib.Path(tmp);keys=[]
            for i in range(2):
                k=next(f'k{n}' for n in range(100) if bucket(f'k{n}',2)==i);keys.append(k)
                e=dict(id=k+'-1',key=k,kind='constraint',version=1,at='2026-02-01T00:00:00.000000Z',source='r105-crash',value=k,supersedes=None,expires=None,evidence=[])
                with Journal(root/f'segment-{i:02d}','alpha') as j:j.commit('base',[e])
            files=sorted(root.glob('segment-*/*.sqlite3'));before=[sha(p) for p in files]
            expected=(canonical(inspect_streaming(root,'alpha',2))+'\n').encode('ascii')
            pin=hashlib.sha256(expected).hexdigest();target=root/'snapshot.json'
            p=subprocess.run([sys.executable,'-B',__file__,'child',str(root),stage],capture_output=True,timeout=10)
            assert p.returncode==-signal.SIGKILL,(stage,p.returncode,p.stderr)
            present=target.exists();assert present==(stage in STAGES[2:]),stage
            orphan_count=len(list(root.glob('.snapshot-*')))
            assert orphan_count==int(stage in STAGES[:3]),(stage,orphan_count)
            if present:
                assert target.read_bytes()==expected
                try:seal_snapshot(root,'alpha',2)
                except FileExistsError:pass
                else:raise AssertionError('overwrite accepted')
            else:
                assert seal_snapshot(root,'alpha',2)==pin
            assert target.read_bytes()==expected
            out=StreamingSnapshot(root,'alpha',pin).lookup(NOW,keys)
            assert out==dict(status='accepted',response=dict(results=[dict(key=k,status='available',value=k) for k in keys],action_authorized=False),action_authorized=False)
            assert [sha(p) for p in files]==before
            removed=[]
            for orphan in root.glob('.snapshot-*'):
                assert recover(root,'alpha',pin,orphan.name)['status']=='eligible'
                removed.append(recover(root,'alpha',pin,orphan.name,apply=True,offline_confirmed=True))
            assert not list(root.glob('.snapshot-*'))
            assert sha(target)==pin and [sha(p) for p in files]==before
            results.append(dict(removed=len(removed),stage=stage,child_exit=p.returncode,manifest_visible_after_kill=present,orphan_count=orphan_count,complete_manifest=True,retry_without_overwrite=True,exact_rows=2,sqlite_unchanged=True))
    print(json.dumps(dict(cases=results,passed=len(results),power_loss_tested=False),indent=2))
if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='child':child(pathlib.Path(sys.argv[2]),sys.argv[3])
    else:parent()
