"""Check exact release inventory before installation (trusted manifest required)."""
import hashlib
from pathlib import Path
import re
import sys


def verify(root):
    root = Path(root).resolve(strict=True)
    manifest = root / 'SHA256SUMS.txt'
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 65536:
        raise ValueError('invalid manifest')
    expected = {}
    for line in manifest.read_text(encoding='ascii').splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.\-/]+)', line)
        if match is None:
            raise ValueError('invalid manifest line')
        digest, name = match.groups()
        if any(part in ('', '.', '..') for part in name.split('/')) or name in expected or name == manifest.name:
            raise ValueError('invalid manifest path')
        expected[name] = digest
    if not expected:
        raise ValueError('empty manifest')
    actual = set()
    for p in root.rglob('*'):
        if p.is_symlink():
            raise ValueError('symlink refused')
        if p.is_dir():
            continue
        if not p.is_file():
            raise ValueError('nonregular file')
        actual.add(p.relative_to(root).as_posix())
    if actual != set(expected) | {manifest.name}:
        raise ValueError('inventory mismatch')
    for name, digest in expected.items():
        with (root / name).open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                raise ValueError('digest mismatch: ' + name)
    return len(expected)


if __name__ == '__main__':
    try:
        print('Verified files:', verify(Path(__file__).resolve().parent))
    except (OSError, ValueError) as exc:
        print('Verification failed:', exc, file=sys.stderr)
        raise SystemExit(2)
