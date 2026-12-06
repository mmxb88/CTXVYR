"""Operator-authenticated endpoint pins; kernel peer check on actual MCP stream.
Not remote attestation; trust service UID and provisioning operator.
"""
import hashlib,hmac,json,os,socket,stat,struct,sys,threading,argparse
from pathlib import Path

def require(ok,reason):
    if not ok: raise ValueError(reason)

def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def tag(key,body):return hmac.new(key,b'CTXVYR-R167-routes\0'+canonical(body),hashlib.sha256).hexdigest()
def seal(key,routes):return {'body':routes,'mac':tag(key,routes)}
def verify(key,env):
    require(type(env) is dict and set(env)=={'body','mac'} and type(env['mac']) is str,'invalid envelope')
    require(hmac.compare_digest(tag(key,env['body']),env['mac']),'route authentication failed')
    routes=env['body'];require(type(routes) is dict and 0<len(routes)<=32,'invalid routes')
    for config,p in routes.items():
        require(type(config) is str and Path(config).is_absolute(),'invalid config')
        require(type(p) is dict and set(p)=={'directory','pid','uid','start','boot','dev','ino','config_sha256'},'invalid peer pin')
        require(type(p['directory']) is str and Path(p['directory']).is_absolute(),'invalid socket directory')
        require(all(type(p[k]) is int and p[k]>=0 for k in ('pid','uid','start','dev','ino')) and p['pid']>0,'invalid numbers')
        require(type(p['boot']) is str and type(p['config_sha256']) is str and len(p['config_sha256'])==64,'invalid pin')
    require(len({p['directory'] for p in routes.values()})==len(routes),'duplicate directory')
    return routes

def boot():return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
def start(pid):return int(Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19])
def endpoint(directory):
    d=Path(directory);require(d.is_absolute() and d.resolve()==d,'noncanonical directory')
    st=d.lstat();require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)==0o700,'unsafe directory')
    path=d/'mcp.sock';st=path.lstat();require(stat.S_ISSOCK(st.st_mode) and st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)==0o600,'unsafe socket')
    return path,st

def capture(directory,pid,config_sha256):
    path,st=endpoint(directory)
    return dict(directory=str(path.parent),pid=pid,uid=os.geteuid(),start=start(pid),boot=boot(),dev=st.st_dev,ino=st.st_ino,config_sha256=config_sha256)

def connect(pin):
    path,st=endpoint(pin['directory'])
    require((st.st_dev,st.st_ino)==(pin['dev'],pin['ino']) and boot()==pin['boot'],'endpoint changed')
    s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        s.settimeout(5);s.connect(str(path))
        pid,uid,gid=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        require((pid,uid)==(pin['pid'],pin['uid']) and uid==os.geteuid(),'unexpected peer credentials')
        require(start(pid)==pin['start'],'process generation changed')
        _,after=endpoint(pin['directory']);require((after.st_dev,after.st_ino)==(pin['dev'],pin['ino']),'endpoint changed during connect')
        s.settimeout(None);return s
    except BaseException:s.close();raise

def bridge(pin):
    with connect(pin) as s:
        def forward():
            try:
                while data:=os.read(0,4096):s.sendall(data)
            except OSError:pass
            finally:
                try:s.shutdown(socket.SHUT_WR)
                except OSError:pass
        threading.Thread(target=forward,daemon=True).start()
        while data:=s.recv(4096):
            view=memoryview(data)
            while view:view=view[os.write(1,view):]
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pin');a=p.parse_args()
    try:bridge(json.loads(a.pin))
    except (OSError,ValueError) as e:print('R167 peer refused: '+str(e),file=sys.stderr);sys.exit(2)
