"""Build or check the private a4 release bundle; no installation or network."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import zipfile

BASE = '09b09a970d04c051ef57088195aaf8de703fc47a'
PINNED = {
    'ai_context_optimizer-0.1.0a3-py3-none-any.whl': '088df94ba190e49befd49d3a9dfc8af0cd0cfbecbe1daaf5ebee04918362559c',
    'ai_context_optimizer-0.1.0a4-py3-none-any.whl': 'bfd5410dbf299b7554c9016e96247e4bdececca94db53fe15edf4240fedbf29c',
    'ACO-L18-F-source.log': 'c3d6e7004e3306d92b6cf9d3a2ebb276c4c16c4882df274ddd2d060a7a5ce865',
    'ACO-L18-F-installed.log': '59f0247c3c1c531021ec189cd669e2a721ffb9471cf0f762493de8002609f0fc',
    'ACO-L18-F-build.log': '855551cadad66a9610b729b971a366b3737f232aeedf5a380b25776a11ea352d',
}
DOCUMENTS = ('GUIDE.md', 'QUALIFICATION.md', 'bundle.py')
MANIFEST = 'manifest.json'
NAMES = set(PINNED) | set(DOCUMENTS)
CAP = 2 * 1024 * 1024


def read(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_size > CAP:
        raise ValueError('invalid file: ' + path.name)
    with path.open('rb') as f:
        raw = f.read(CAP + 1)
    if len(raw) != s.st_size or len(raw) > CAP:
        raise ValueError('file changed or too large')
    return raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def manifest(files):
    if set(files) != NAMES:
        raise ValueError('unexpected bundle files')
    if any(sha(files[k]) != v for k, v in PINNED.items()):
        raise ValueError('qualified artifact digest mismatch')
    return (json.dumps(dict(schema='aco-private-bundle-v1', version='0.1.0a4',
        trust_integration_commit=BASE, files={k: dict(bytes=len(v), sha256=sha(v))
            for k, v in sorted(files.items())}), sort_keys=True, indent=2) + '\n').encode('ascii')


def verify(root):
    root = Path(root)
    if {p.name for p in root.iterdir()} != NAMES | {MANIFEST}:
        raise ValueError('missing or unexpected bundle file')
    files = {k: read(root/k) for k in sorted(NAMES)}
    if read(root/MANIFEST) != manifest(files):
        raise ValueError('manifest mismatch')
    return sha(read(root/MANIFEST))


def build(artifacts, target):
    source = Path(__file__).resolve().parent.parent
    files = {k: read(Path(artifacts)/k) for k in PINNED}
    files.update({'GUIDE.md': read(source/'docs/DISTRIBUTION-A4.md'),
                  'QUALIFICATION.md': read(source/'docs/QUALIFICATION-L18-F.md'),
                  'bundle.py': read(Path(__file__))})
    files[MANIFEST] = manifest(files)
    with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(files.items()):
            item = zipfile.ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    v = sub.add_parser('verify'); v.add_argument('directory', type=Path)
    b = sub.add_parser('build'); b.add_argument('artifacts', type=Path); b.add_argument('target', type=Path)
    args = p.parse_args()
    try:
        if args.action == 'verify': print('OK manifest SHA-256:', verify(args.directory))
        else: build(args.artifacts, args.target)
    except (OSError, ValueError) as exc:
        p.exit(2, 'bundle refused: ' + str(exc) + '\n')


if __name__ == '__main__':
    main()
