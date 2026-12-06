"""R188 offline experimental installer. No account creation or service launch."""
import argparse, base64, csv, hashlib, importlib.util, os, platform, re, shutil, stat, subprocess, sys
from pathlib import Path

OLD='1a9e553c0df3b1f1bb38b79e22e002c406139607351f32a64cc7c405928ca90b'
NEW='feabdcd59e8d6c20c25dc142825328c06cbb0f155722c0d89885400c93cbfaa8'

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(kit):
    expected={}
    for line in (kit/'SHA256SUMS.txt').read_text().splitlines():
        digest, name=line.split('  ',1); rel=Path(name)
        if not re.fullmatch('[0-9a-f]{64}',digest) or rel.is_absolute() or '..' in rel.parts or str(rel)!=name or name in expected:
            raise ValueError('invalid manifest entry')
        expected[name]=digest
    actual=set()
    for p in kit.rglob('*'):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):raise ValueError('nonregular kit entry')
        if p.is_file() and p!=kit/'SHA256SUMS.txt':actual.add(p.relative_to(kit).as_posix())
    if actual!=set(expected):raise ValueError('kit inventory mismatch')
    for name,digest in expected.items():
        if sha(kit/name)!=digest:raise ValueError('kit digest mismatch: '+name)
    if sha(kit/'watchdog-r178.py')!=NEW:raise ValueError('watchdog pin mismatch')
    return len(actual)

def target_path(target):
    target=Path(target)
    if not target.is_absolute() or target.resolve()!=target:raise ValueError('canonical absolute target required')
    for p in target.parents:
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=0 or (s.st_mode&0o022 and not s.st_mode&stat.S_ISVTX):raise ValueError('untrusted target ancestor')
    if os.path.lexists(target):raise FileExistsError('existing installation refused')
    return target

def install(kit,target):
    if sys.platform!='linux' or platform.machine()!='x86_64' or sys.version_info[:2]!=(3,13) or os.geteuid()!=0:raise ValueError('Linux x86_64 CPython 3.13 root required')
    count=verify(kit);target=target_path(target)
    os.umask(0o022);target.mkdir(mode=0o700);target.chmod(0o700)
    # A partial installation remains root-only. Never remove or replace existing data.
    def run(*cmd): subprocess.run(list(map(str,cmd)),check=True,env={'PATH':'/usr/bin:/bin','LANG':'C','PIP_CONFIG_FILE':os.devnull,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1'})
    run(sys.executable,'-I','-B','-m','venv',target/'venv')
    py=target/'venv/bin/python'
    run(py,'-I','-B','-m','pip','--isolated','install','--no-index','--only-binary=:all:','--require-hashes','--find-links',kit/'wheels','--find-links',kit/'sdk-wheels','-r',kit/'requirements.lock','-r',kit/'sdk-requirements.lock')
    site=target/'venv/lib/python3.13/site-packages'; watchdog=site/'ctxvyr_watchdog/watchdog.py'
    if sha(watchdog)!=OLD:raise ValueError('original watchdog mismatch')
    shutil.copyfile(kit/'watchdog-r178.py',watchdog)
    if sha(watchdog)!=NEW:raise ValueError('installed watchdog mismatch')
    # Keep local installed RECORD accurate; original wheel remains unchanged.
    record=site/'ctxvyr_watchdog-0.1.0a1.dist-info/RECORD'
    with record.open(newline='') as f:rows=list(csv.reader(f))
    matches=[r for r in rows if r[0]=='ctxvyr_watchdog/watchdog.py']
    if len(matches)!=1:raise ValueError('unexpected watchdog RECORD')
    matches[0][1:] = ['sha256='+base64.urlsafe_b64encode(bytes.fromhex(NEW)).decode().rstrip('='),str(watchdog.stat().st_size)]
    with record.open('w',newline='') as f:csv.writer(f).writerows(rows)
    cache=watchdog.parent/'__pycache__'
    if cache.exists():
        for p in cache.glob('watchdog.*.pyc'):p.unlink()
    shutil.copytree(kit/'app',target/'app')
    # Normalize copied code modes; all code is owned by the installing root.
    for p in (target/'app').rglob('*'):p.chmod(0o755 if p.is_dir() else 0o644)
    run(py,'-I','-B','-m','pip','--isolated','check')
    (target/'INSTALLATION.txt').write_text(f'R188 experimental offline install\nverified kit files={count}\nwatchdog original={OLD}\nwatchdog overlay={NEW}\n')
    target.chmod(0o755)
    print('R188 installed:',target,'verified kit files:',count,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('target',type=Path);a=p.parse_args()
    install(Path(__file__).resolve().parent,a.target)
if __name__=='__main__':main()
