"""R169: bounded foreground ownership of preprovisioned engines; no automatic re-pin."""
import asyncio, os, subprocess, sys, time
from pathlib import Path
from ctxvyr_cognitive.selector import require
from ctxvyr_watchdog.watchdog import prefix
from cutover import config_pin
from generation_lease import Leases
from peer_route import capture, endpoint

class Supervisor:
    def __init__(self, cut):
        self.cut=cut; self.leases=Leases(cut); self.engines={}; self.previous=None
        self.specs={}; self.pending={}; self.retired=set(); self.failed=False

    async def start(self, config, coordinator, epoch, directory, approved_pin, limit=8):
        require(not self.failed and len(self.engines)<2,'supervisor unavailable')
        config=Path(config); directory=Path(directory)
        require(config.is_absolute() and config.resolve()==config and str(config) not in self.engines,'invalid or duplicate configuration')
        require(config_pin(config)==approved_pin,'configuration approval mismatch')
        require(directory.is_absolute() and directory.resolve()==directory,'invalid directory')
        require(not os.path.lexists(directory/'mcp.sock'),'existing endpoint refused')
        args=['--socket-dir',str(directory),'--config',str(config),'--coordinator',str(coordinator),'--epoch',epoch,'--limit',str(limit)]
        p=subprocess.Popen([*prefix(),sys.executable,'-I','-B','-m','ctxvyr_service.cli','daemon',*args])
        self.engines[str(config)]=(p,None)
        self.specs[str(config)]=tuple(args)
        try:
            end=time.monotonic()+12
            while time.monotonic()<end:
                require(p.poll() is None,'engine exited during startup')
                try:endpoint(directory)
                except FileNotFoundError:await asyncio.sleep(.025);continue
                pin=capture(directory,p.pid,approved_pin)
                require(config_pin(config)==approved_pin,'configuration changed during startup')
                self.engines[str(config)]=(p,pin);return pin
            raise ValueError('startup deadline')
        except BaseException:
            self.failed=True;raise

    def tick(self):
        require(not self.failed,'supervisor latched')
        try:
            with self.cut.g._lock():route,_=self.cut._validate(self.cut.g._read())
            active=route['config']
            require(active in self.engines and active not in self.retired,'unknown active engine')
            for k,(p,pin) in self.engines.items():
                if k not in self.retired:require(pin is not None and p.poll() is None,'engine unavailable')
            if self.previous is not None and self.previous['config']!=active:
                self.pending[self.previous['config']]=self.previous
            self.previous=route
            for k,old in list(self.pending.items()):
                p,pin=self.engines[k]
                if self.leases.retire(old,pin,p)=='retired':
                    self.retired.add(k);del self.pending[k]
            return active
        except BaseException:
            self.failed=True;raise

    async def watch(self, stop):
        while not stop.is_set():
            self.tick()
            try:await asyncio.wait_for(stop.wait(),.05)
            except TimeoutError:pass

    def close(self):
        # Operator shutdown after clients disconnect. No restart or budget reset.
        for p,_ in self.engines.values():
            if p.poll() is None:p.terminate()
        for p,_ in self.engines.values():
            if p.poll() is None:p.wait(timeout=12)
