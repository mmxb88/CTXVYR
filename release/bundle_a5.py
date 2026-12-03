"""Build or check the private a5 release bundle; no installation or network."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import zipfile

BASE = '5bac3b5faa199047e7b44b3b12f92eae55fe2576'
PINNED = {
    'ai_context_optimizer-0.1.0a4-py3-none-any.whl': 'bfd5410dbf299b7554c9016e96247e4bdececca94db53fe15edf4240fedbf29c',
    'ai_context_optimizer-0.1.0a5-py3-none-any.whl': '04779b0c810d8898083ca9f537b9ea2b793072196dbdd3181ee28eb8b5eb19b3',
    'ACO-L19-E-source.log': '6d3bddeea3d0fb6a4bab65192c9aa8efbd3027efe5afbe0e718e943392e2f8bb',
    'ACO-L19-E-installed.log': '4baee45631a8cf18e1ac72bb193047ba4b7d144de3caaf265c77e4a192de24d4',
    'ACO-L19-E-build.log': '69e16267e253d9afcd826c709b8df7cc70624794f4364fa2704ab2da12ea6166',
    'ACO-L19-D-sandbox.log': '61896b97aca427ffcbe026aa1aa714b36a7df15ab36b2b4366fdf694df94655c',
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
    return (json.dumps(dict(schema='aco-private-bundle-v1', version='0.1.0a5',
        optimization_qualification_commit=BASE, files={k: dict(bytes=len(v), sha256=sha(v))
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
    files.update({'GUIDE.md': read(source/'docs/DISTRIBUTION-A5.md'),
                  'QUALIFICATION.md': read(source/'docs/QUALIFICATION-L19-E.md'),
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
