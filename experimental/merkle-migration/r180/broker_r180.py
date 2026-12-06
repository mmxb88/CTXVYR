"""R180 Linux broker: fixed routed gateway, per-UID admission, no raw backend exposure."""
import argparse, fcntl, os, signal, socket, subprocess, sys, time
from pathlib import Path
from ctxvyr_broker.broker import directory, uid, bridge
from ctxvyr_watchdog.watchdog import prefix

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from access_policy import read_agents

def policy(agents, service):
    if service<=0 or not 1<=len(agents)<=2 or len(set(agents))!=len(agents) or any(a<=0 or a==service for a in agents):
        raise ValueError('distinct nonroot identities required')
    return frozenset(agents)

def serve(a):
    service=os.geteuid()
    if service<=0:raise ValueError("nonroot service required")
    sys.path.insert(0,str(HERE))
    from promotion_gateway import Routed, load
    Routed(load(a.config))  # validate private configuration before listening
    d=directory(a.directory,os.geteuid());path=d/'cognitive.sock';os.umask(0o077)
    fd=os.open(d/'broker.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    children={};stopping=False
    def refresh():
        agents=read_agents(a.policy_file,service)
        now=time.monotonic()
        for child,(who,start) in list(children.items()):
            if child.poll() is not None:del children[child]
            elif who not in agents or now-start>120:
                child.kill();child.wait(timeout=3);del children[child]
        return agents
    def stop(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
            listener.bind(str(path));identity=path.lstat()
            try:
                path.chmod(0o666);listener.listen(8);listener.settimeout(.1)
                while not stopping:
                    refresh()
                    try:c,_=listener.accept()
                    except TimeoutError:continue
                    with c:
                        agents=refresh()
                        who=uid(c)
                        if who not in agents or len(children)>=4 or sum(v[0]==who for v in children.values())>=2:continue
                        # The client never chooses a command, path, identity or registry.
                        code='import sys,runpy;sys.argv.pop(0);sys.path.insert(0,sys.argv.pop(0));runpy.run_path(sys.argv[0],run_name="__main__")'
                        gateway=str(HERE/'promotion_gateway.py')
                        child=subprocess.Popen([*prefix(),sys.executable,'-I','-B','-c',code,str(HERE),gateway,'--config',a.config],stdin=c,stdout=c,close_fds=True)
                        children[child]=(who,time.monotonic())
            finally:
                for child in children:
                    if child.poll() is None:child.terminate()
                for child in children:
                    try:child.wait(timeout=3)
                    except subprocess.TimeoutExpired:child.kill();child.wait()
                st=path.lstat()
                if (st.st_dev,st.st_ino)==(identity.st_dev,identity.st_ino):path.unlink()
    finally:os.close(fd)

def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('serve');a.add_argument('--config',required=True);a.add_argument('--directory',required=True);a.add_argument('--policy-file',required=True)
    a=sub.add_parser('bridge');a.add_argument('--directory',required=True);a.add_argument('--service-uid',type=int,required=True)
    a=p.parse_args()
    try:
        if sys.platform!='linux':raise ValueError('Linux required')
        (serve if a.command=='serve' else bridge)(a)
    except (OSError,ValueError) as e:print('broker refused: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
