"""R187 launcher with explicitly approved clean, engine-fault or owner-loss recovery."""
import argparse, asyncio, os, signal, socket, stat, struct, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.gateway import load
from ctxvyr_cognitive.selector import require
from ctxvyr_merkle_mcp.audited_mcp import config
from ctxvyr_watchdog.watchdog import prefix
from promotion_gateway import Routed
from crash_restart import State
from clean_restart import config_pin
from supervisor import Supervisor

HERE=Path(__file__).resolve().parent


def directory(path, mode):
    p=Path(path);require(p.is_absolute() and p.resolve()==p,'canonical directory required')
    s=p.lstat();require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==mode,'unsafe directory')
    return p


def validate(manifest,fault=False,crash=False):
    require(os.geteuid()>0 and sys.platform=='linux','nonroot Linux service required')
    require(type(manifest) is dict and set(manifest)=={'gateway','endpoint','policy','engines'},'invalid launch fields')
    gateway=Path(manifest['gateway']);policy=Path(manifest['policy']);private=directory(gateway.parent,0o700)
    require(policy==private/'agents.json' and gateway==private/'gateway.json','unexpected private paths')
    endpoint=directory(manifest['endpoint'],0o755)
    require(endpoint==private.parent/'endpoint' and (crash or not os.path.lexists(endpoint/'cognitive.sock')),'unexpected or existing broker endpoint')
    routed=Routed(load(gateway));state=State(routed.cut,endpoint)
    require(state.g.root.parent==private,'registry outside project')
    engines=manifest['engines'];require(type(engines) is list and len(engines)==2,'two engines required')
    for e in engines:
        require(type(e) is dict and set(e)=={'config','coordinator','epoch','directory','pin'},'invalid engine fields')
        for field in ('config','coordinator','directory'):
            p=Path(e[field]);require(p.is_absolute() and p.resolve()==p and private in p.parents,'engine outside project')
        require(config_pin(e['config'])==e['pin'] and config(Path(e['config']))['project']==state.g.project,'engine pin or project mismatch')
        require(type(e['epoch']) is str and bool(e['epoch']),'invalid epoch')
        d=directory(e['directory'],0o700);require(fault or crash or not os.path.lexists(d/'mcp.sock'),'existing engine endpoint')
    for field in ('config','coordinator','directory','epoch'):
        require(len({e[field] for e in engines})==2,'duplicate engine identity')
    return state,endpoint,engines


def ready(path,proc):
    if proc.poll() is not None:raise ValueError('broker exited')
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(.2);s.connect(str(path))
            pid,uid,_=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            require(pid==proc.pid and uid==os.geteuid(),'unexpected broker peer')
            return True
    except (FileNotFoundError,ConnectionRefusedError,TimeoutError):return False


def shutdown(p, seconds, terminate=True):
    if p is None:return
    if terminate and p.poll() is None:p.terminate()
    try:p.wait(timeout=seconds)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)


async def serve(manifest,approval=None,fault=False,crash=False):
    require(not (fault and crash) and (not (fault or crash) or approval is not None),'explicit recovery approval required')
    state,endpoint,engines=validate(manifest,fault,crash);manager=Supervisor(state.cut);broker=None;stopping=False;clean=False;failed=set()
    def stop(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    with state.own():
        try:
            with state.g._lock():
                current=state.g._read();route,_=state.cut._validate(current)
                require(('supervisor' in current)==(approval is not None),'explicit restart approval required only for existing checkpoint')
                require(any(e['config']==route['config'] and e['pin']==route['config_sha256'] for e in engines),'active route not provisioned')
            if approval is None:
                for e in engines:
                    if stopping:return
                    await manager.start(e['config'],e['coordinator'],e['epoch'],e['directory'],e['pin'])
                if stopping:return
                state.checkpoint(manager)
            else:
                with state.g._lock():
                    b=state.read()
                    require({e['config']:e['pin'] for e in engines}=={n:e['pin']['config_sha256'] for n,e in b['engines'].items()},'restart manifest mismatch')
                    for e in engines:
                        require(b['engines'][e['config']]['spec'][1::2]==[e['directory'],e['config'],e['coordinator'],e['epoch'],'8'],'restart spec mismatch')
                children,new=state.resume(approval,fault,crash)
                manager.engines={n:(p,new[n]['pin']) for n,p in children.items()}
                manager.specs={n:tuple(e['spec']) for n,e in new.items()}
            if stopping:return
            broker=subprocess.Popen([*prefix(),sys.executable,'-I','-B',str(HERE/'broker_r180.py'),'serve','--config',manifest['gateway'],'--directory',str(endpoint),'--policy-file',manifest['policy']])
            end=time.monotonic()+12
            while not stopping and not ready(endpoint/'cognitive.sock',broker):
                require(time.monotonic()<end,'broker startup deadline');await asyncio.sleep(.05)
            if stopping:return
            state.record_ready(broker)
            print('READY',flush=True)
            while not stopping:
                failed={n for n,(p,_) in manager.engines.items() if p.poll()==-signal.SIGKILL}
                require(broker.poll() is None and all(p.poll() is None for p,_ in manager.engines.values()),'owned process exited')
                await asyncio.sleep(.05)
            clean=broker.poll() is None and all(p.poll() is None for p,_ in manager.engines.values())
        finally:
            # Close admission before terminating backends; never reset ledgers or checkpoints.
            try:shutdown(broker,8)
            finally:
                for p,_ in manager.engines.values():
                    if p.poll() is None:p.terminate()
                for p,_ in manager.engines.values():shutdown(p,12,terminate=False)
            if clean:state.record_stop(manager,broker,endpoint/'cognitive.sock')
            elif failed:state.record_fault(manager,broker,endpoint/'cognitive.sock',failed)


def main():
    p=argparse.ArgumentParser();p.add_argument('manifest');p.add_argument('--approval');p.add_argument('--fault-recovery',action='store_true');p.add_argument('--owner-recovery',action='store_true');a=p.parse_args()
    try:asyncio.run(serve(load(a.manifest,65536),load(a.approval,65536) if a.approval else None,a.fault_recovery,a.owner_recovery))
    except (OSError,ValueError,subprocess.SubprocessError) as e:print('launcher refused: '+str(e),file=sys.stderr);return 2
    return 0

if __name__=='__main__':sys.exit(main())
