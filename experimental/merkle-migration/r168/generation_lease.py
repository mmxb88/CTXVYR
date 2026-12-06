"""R168: cooperative cross-process generation leases and owned-engine retirement.
All callers and publishers must use the same private registry. Linux only.
"""
import contextlib, fcntl, hashlib, os, stat, subprocess, signal
from ctxvyr_cognitive.selector import require
from cutover import config_pin
from peer_route import endpoint, boot, start

class Leases:
    def __init__(self, cut):
        self.cut=cut; self.g=cut.g

    def _open(self, route):
        # Stable for a configuration path; never unlink a lock file.
        name='lease-'+hashlib.sha256(route['config'].encode()).hexdigest()
        fd=os.open(self.g.root/name,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,0o600)
        try:
            s=os.fstat(fd);self.g._private(s,stat.S_ISREG)
            require(s.st_nlink==1,'unsafe lease link')
            return fd
        except BaseException:
            os.close(fd);raise

    @contextlib.contextmanager
    def hold(self, plan_locked):
        fd=None
        try:
            with self.g._lock():
                pinned=plan_locked();route=pinned[1]
                fd=self._open(route)
                fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            yield pinned
        finally:
            if fd is not None:os.close(fd)

    def retire(self, route, pin, process, timeout=12):
        """Attempt retirement without waiting for outstanding leases. Owned child only.
        Gate remains locked until exit, preventing a concurrent cutover during stop.
        No kill escalation or PID-only signal; caller handles failure explicitly.
        """
        require(isinstance(process,subprocess.Popen),'owned child required')
        with self.g._lock():
            active,_=self.cut._validate(self.g._read())
            require(active['config']!=route['config'],'cannot retire active route')
            require(config_pin(route['config'])==route['config_sha256']==pin['config_sha256'],'route pin mismatch')
            fd=self._open(route)
            try:
                try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:return 'busy'
                require(process.pid==pin['pid'] and process.poll() is None,'owned process mismatch')
                # Signal a pinned process descriptor, not a reusable numeric PID.
                pidfd=os.pidfd_open(process.pid)
                try:
                    _,st=endpoint(pin['directory'])
                    require(boot()==pin['boot'] and start(process.pid)==pin['start'] and
                            pin['uid']==os.geteuid() and (st.st_dev,st.st_ino)==(pin['dev'],pin['ino']),
                            'retirement identity changed')
                    signal.pidfd_send_signal(pidfd,signal.SIGTERM)
                finally:os.close(pidfd)
                require(process.wait(timeout=timeout)==0,'unclean retirement')
                return 'retired'
            finally:os.close(fd)
