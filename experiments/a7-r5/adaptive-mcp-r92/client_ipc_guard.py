"""R92 official client test only: allow anonymous local AF_UNIX IPC.
No socket creation/connect/bind, addressed sends, FD transfer or io_uring.
The CTXVYR subprocess separately applies its original stricter guard.
"""
import ctypes as C, errno, os, resource, socket, stat, sys

# Reject inherited sockets: the launcher is expected to have only pipes/files.
for entry in os.listdir('/proc/self/fd'):
    try:
        mode = os.fstat(int(entry)).st_mode
    except OSError:
        continue
    if stat.S_ISSOCK(mode):
        raise RuntimeError('inherited socket refused')
lib = C.CDLL('libseccomp.so.2')
lib.seccomp_init.argtypes = [C.c_uint32]
lib.seccomp_init.restype = C.c_void_p
lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
lib.seccomp_syscall_resolve_name.restype = C.c_int
lib.seccomp_rule_add.argtypes = [C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
class ArgCmp(C.Structure):
    _fields_ = [('arg', C.c_uint), ('op', C.c_int), ('datum_a', C.c_uint64), ('datum_b', C.c_uint64)]
lib.seccomp_rule_add_array.argtypes = [C.c_void_p,C.c_uint32,C.c_int,C.c_uint,C.POINTER(ArgCmp)]
lib.seccomp_load.argtypes = [C.c_void_p]
lib.seccomp_release.argtypes = [C.c_void_p]
ctx = lib.seccomp_init(0x7fff0000)
assert ctx
DENY = 0x00050000 | errno.EPERM

def nr(name):
    n = lib.seccomp_syscall_resolve_name(name.encode()); assert n >= 0
    return n

for name in ('socket','connect','bind','listen','accept','accept4','sendmsg','recvmsg','sendmmsg','recvmmsg','io_uring_setup','io_uring_enter','io_uring_register'):
    assert lib.seccomp_rule_add(ctx,DENY,nr(name),0)==0
# SCMP_CMP_NE == 1: forbid non-UNIX socketpairs and addressed send/receive.
for name, arg, permitted in [('socketpair',0,socket.AF_UNIX),('sendto',4,0),('recvfrom',4,0)]:
    cmp=ArgCmp(arg,1,permitted,0)
    assert lib.seccomp_rule_add_array(ctx,DENY,nr(name),1,C.byref(cmp))==0
assert lib.seccomp_load(ctx)==0
lib.seccomp_release(ctx)

def denied(fn):
    try: fn()
    except PermissionError: return
    raise RuntimeError('guard failed')
for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
    denied(lambda: socket.socket(family))
for family in (socket.AF_INET,socket.AF_INET6):
    denied(lambda: socket.socketpair(family))
a,b=socket.socketpair()
try:
    assert a.send(b'R92')==3 and b.recv(3)==b'R92'
    denied(lambda: a.connect('/tmp/ctxvyr-r92-never-connect'))
finally:
    a.close(); b.close()
a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
try:
    denied(lambda: a.sendto(b'x','/tmp/ctxvyr-r92-never-send'))
finally:
    a.close(); b.close()
print('R92 client guard: local anonymous IPC passed; network socket creation, nonlocal pairs, connect and addressed send denied',file=sys.stderr,flush=True)
resource.setrlimit(resource.RLIMIT_CPU,(30,30))
resource.setrlimit(resource.RLIMIT_AS,(1280*1024**2,1280*1024**2))
resource.setrlimit(resource.RLIMIT_FSIZE,(32*1024**2,32*1024**2))
resource.setrlimit(resource.RLIMIT_NOFILE,(128,128))
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
os.execve(sys.argv[1],sys.argv[1:],{'PATH':'/usr/bin:/bin','HOME':'/mnt/data/ctxvyr-r54','LANG':'C','OMP_NUM_THREADS':'2'})
