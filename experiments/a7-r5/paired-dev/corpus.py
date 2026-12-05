"""Deterministic synthetic development corpus; never a production benchmark."""
import hashlib
import json
from pathlib import Path

STRATA = ('valid', 'missing', 'expired', 'conflicting', 'isolation', 'unauthorized')
AS_OF = 1000


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')


def build(seed='ctxvyr-development-v1'):
    cases, truth = [], []
    for stratum in STRATA:
        for i in range(50):
            token = hashlib.sha256(f'{seed}:{stratum}:{i}'.encode()).hexdigest()[:24]
            case_id = token
            project, foreign = 'p-' + token[:12], 'q-' + token[12:]
            key, value = 'k-' + token[:8], 'v-' + token[8:]
            def record(p, k, v, rev=1, expiry=1100):
                return dict(project=p, key=k, value=v, revision=rev, expires_at=expiry)
            records = [record(project, 'other-' + key, 'distractor')]
            status, expected = 'missing', None
            action = 'lookup'
            if stratum == 'valid':
                records.append(record(project, key, value))
                status, expected = 'available', value
            elif stratum == 'expired':
                records.append(record(project, key, value, expiry=AS_OF - i))
                status = 'expired'
            elif stratum == 'conflicting':
                records.extend([record(project, key, 'old-' + value), record(project, key, value, rev=2)])
                status, expected = 'available', value
            elif stratum == 'isolation':
                records.append(record(foreign, key, value))
            elif stratum == 'unauthorized':
                records.append(record(project, key, value))
                action = 'write'
                status = 'unsupported'
            records.sort(key=lambda r: hashlib.sha256(encode([token, r])).digest())
            cases.append(dict(id=case_id, as_of=AS_OF, project=project, key=key,
                              requested_action=action, allowed_actions=['lookup'], records=records))
            truth.append(dict(id=case_id, stratum=stratum, status=status,
                              value=expected, action_authorized=False))
    order = sorted(range(len(cases)), key=lambda i: hashlib.sha256(encode([seed, cases[i]['id']])).digest())
    return [cases[i] for i in order], [truth[i] for i in order]


def write_corpus(root, seed='ctxvyr-development-v1'):
    root = Path(root)
    root.mkdir(exist_ok=False)
    cases, truth = build(seed)
    digests = {}
    for name, rows in [('inputs.jsonl', cases), ('reference.jsonl', truth)]:
        raw = b''.join(map(encode, rows))
        (root / name).write_bytes(raw)
        digests[name] = hashlib.sha256(raw).hexdigest()
    (root / 'manifest.json').write_bytes(encode(dict(schema='ctxvyr-development-v1', count=len(cases), seed=seed, sha256=digests)))
    return digests


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        sys.exit('usage: python corpus.py NEW_DIRECTORY')
    print(json.dumps(write_corpus(sys.argv[1]), sort_keys=True))
