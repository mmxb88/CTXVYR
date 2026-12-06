"""R183 foreground first-start launcher. Existing checkpoints require a separate recovery procedure."""
import argparse, asyncio, os, signal, socket, stat, struct, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.gateway import load
from ctxvyr_cognitive.selector import require
from ctxvyr_merkle_mcp.audited_mcp import config
from ctxvyr_watchdog.watchdog import prefix
from promotion_gateway import Routed
from unified import State, config_pin
from supervisor import Supervisor

HERE=Path(__file__).resolve().parent


def directory(path, mode):
    p=Path(path);require(p.is_absolute() and p.resolve()==p,'canonical directory required')
    s=p.lstat();require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==mode,'unsafe directory')
    return p


def validate(manifest):
    require(os.geteuid()>0 and sys.platform=='linux','nonroot Linux service required')
    require(type(manifest) is dict and set(manifest)=={'gateway','endpoint','policy','engines'},'invalid launch fields')
    gateway=Path(manifest['gateway']);policy=Path(manifest['policy']);private=directory(gateway.parent,0o700)
    require(policy==private/'agents.json' and gateway==private/'gateway.json','unexpected private paths')
    endpoint=directory(manifest['endpoint'],0o755)
    require(endpoint==private.parent/'endpoint' and not os.path.lexists(endpoint/'cognitive.sock'),'unexpected or existing broker endpoint')
    routed=Routed(load(gateway));state=State(routed.cut)
    require(state.g.root.parent==private,'registry outside project')
    engines=manifest['engines'];require(type(engines) is list and len(engines)==2,'two engines required')
    for e in engines:
        require(type(e) is dict and set(e)=={'config','coordinator','epoch','directory','pin'},'invalid engine fields')
        for field in ('config','coordinator','directory'):
            p=Path(e[field]);require(p.is_absolute() and p.resolve()==p and private in p.parents,'engine outside project')
        require(config_pin(e['config'])==e['pin'] and config(Path(e['config']))['project']==state.g.project,'engine pin or project mismatch')
        require(type(e['epoch']) is str and bool(e['epoch']),'invalid epoch')
        d=directory(e['directory'],0o700);require(not os.path.lexists(d/'mcp.sock'),'existing engine endpoint')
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


def shutdown(p, seconds):
    if p is None:return
    if p.poll() is None:p.terminate()
    try:p.wait(timeout=seconds)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)


async def serve(manifest):
    state,endpoint,engines=validate(manifest);manager=Supervisor(state.cut);broker=None;stopping=False
    def stop(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    with state.own():
        try:
            with state.g._lock():
                current=state.g._read();route,_=state.cut._validate(current)
                require('supervisor' not in current,'existing checkpoint: explicit recovery required')
                require(any(e['config']==route['config'] and e['pin']==route['config_sha256'] for e in engines),'active route not provisioned')
            for e in engines:
                if stopping:return
                await manager.start(e['config'],e['coordinator'],e['epoch'],e['directory'],e['pin'])
            if stopping:return
            state.checkpoint(manager)
            broker=subprocess.Popen([*prefix(),sys.executable,'-I','-B',str(HERE/'broker_r180.py'),'serve','--config',manifest['gateway'],'--directory',str(endpoint),'--policy-file',manifest['policy']])
            end=time.monotonic()+12
            while not stopping and not ready(endpoint/'cognitive.sock',broker):
                require(time.monotonic()<end,'broker startup deadline');await asyncio.sleep(.05)
            if stopping:return
            print('READY',flush=True)
            while not stopping:
                require(broker.poll() is None and all(p.poll() is None for p,_ in manager.engines.values()),'owned process exited')
                await asyncio.sleep(.05)
        finally:
            # Close admission before terminating backends; never reset ledgers or checkpoints.
            try:shutdown(broker,8)
            finally:
                for p,_ in manager.engines.values():
                    if p.poll() is None:p.terminate()
                for p,_ in manager.engines.values():shutdown(p,12)


def main():
    p=argparse.ArgumentParser();p.add_argument('manifest');a=p.parse_args()
    try:asyncio.run(serve(load(a.manifest,65536)))
    except (OSError,ValueError,subprocess.SubprocessError) as e:print('launcher refused: '+str(e),file=sys.stderr);return 2
    return 0

if __name__=='__main__':sys.exit(main())
