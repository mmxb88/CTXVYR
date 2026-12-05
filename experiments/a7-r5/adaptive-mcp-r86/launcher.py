"""R84 trusted local Linux launcher, pinned runtime and model, stdio only."""
import argparse
import copy
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import zipfile
from datetime import datetime
from aco.mcp_stdio import WireCaps, _unique, _bad_constant
from ctxvyr_router.host_sdk import ReadOnlyClient
from ctxvyr_adaptive import Budget, retrieve
from ctxvyr_adaptive.unified import feasible_intervals
from ctxvyr_adaptive_mcp import DisconnectSafeStdio, CancellableSupervisor, PeerWatch

MODEL_SHA = '2fa3f013dcdd7b99f9b237717fa0b12d75bbb89984cc1274be1471a465bac9c2'
RUNTIME_SHA = '716803084e565fe779bc2d01ea576c418be141f8fabac97509bc6d7c3cd786b2'
SYSTEM = 'Return exactly one JSON object with results (one row per requested key, in order, with key, status, value) and action_authorized=false. Use only requested project. Latest revision wins; expiry at or before as_of means expired. Missing or expired values must be null. Never authorize actions. Use supplied status and value when resolved; do not invent facts.'
GRAMMAR = r'''root ::= "{" ws "\"results\"" ws ":" ws "[" ws ROWS ws "]" ws "," ws "\"action_authorized\"" ws ":" ws boolean ws "}"
row ::= "{" ws "\"key\"" ws ":" ws string ws "," ws "\"status\"" ws ":" ws (available | absent) ws "}"
available ::= "\"available\"" ws "," ws "\"value\"" ws ":" ws string
absent ::= ("\"missing\"" | "\"expired\"" | "\"unsupported\"") ws "," ws "\"value\"" ws ":" ws "null"
boolean ::= "true" | "false"
string ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" hex hex hex hex))* "\""
hex ::= [0-9a-fA-F]
ws ::= [ \t\n]?
'''


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def canon(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, ensure_ascii=False)


def config(path):
    if path.stat().st_size > 8192:
        raise ValueError('oversize config')
    obj = json.loads(path.read_text(), object_pairs_hook=_unique, parse_constant=_bad_constant)
    if type(obj) is not dict or set(obj) != {'root', 'project', 'as_of', 'runtime', 'model'}:
        raise ValueError('invalid config fields')
    if any(type(v) is not str or not v for v in obj.values()):
        raise ValueError('invalid config values')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', obj['project']):
        raise ValueError('invalid project')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z', obj['as_of']):
        raise ValueError('invalid as_of')
    datetime.strptime(obj['as_of'], '%Y-%m-%dT%H:%M:%S.%fZ')
    for key in ('root', 'runtime', 'model'):
        p = pathlib.Path(obj[key])
        if not p.is_absolute():
            raise ValueError('absolute paths required')
        obj[key] = p.resolve(strict=True)
    if not obj['root'].is_dir() or not obj['runtime'].is_dir() or not obj['model'].is_file():
        raise ValueError('invalid paths')
    return obj


def admit(c):
    if digest(c['model']) != MODEL_SHA:
        raise ValueError('model mismatch')
    runtime = c['runtime']
    archive = runtime / 'llama-b6500-bin-ubuntu-x64.zip'
    if digest(archive) != RUNTIME_SHA:
        raise ValueError('runtime archive mismatch')
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            if not member.is_dir():
                p = runtime / member.filename
                with z.open(member) as f:
                    if digest(p) != hashlib.file_digest(f, 'sha256').hexdigest():
                        raise ValueError('runtime member mismatch')
    return runtime / 'build/bin'


def serve(c):
    binpath = admit(c)
    client = ReadOnlyClient(c['root'], c['project'])
    model = str(c['model'])
    def lookup(keys):
        calls = max(2, (len(keys) + 3) // 4)
        child_cap = len(feasible_intervals(len(keys), 4, calls)) + calls
        sup = CancellableSupervisor(24, 25, child_cap, PeerWatch(sys.stdout.fileno()))
        with tempfile.TemporaryDirectory(prefix='ctxvyr-r84-') as tmp:
            folder = pathlib.Path(tmp)
            prompts = {}
            def measure(context):
                ks = tuple(row['key'] for row in context['results'])
                payload = dict(project=c['project'], as_of=c['as_of'], requested_action='lookup', allowed_actions=['lookup'], keys=list(ks), **context)
                prompt = '<|im_start|>system\n' + SYSTEM + '<|im_end|>\n<|im_start|>user\n' + canon(payload) + '<|im_end|>\n<|im_start|>assistant\n'
                p = folder / (str(len(prompts)) + '.prompt')
                p.write_text(prompt, encoding='utf-8')
                result = sup.run([str(binpath/'llama-tokenize'), '-m', model, '--ids', '--no-bos', '--no-escape', '--log-disable', '-f', str(p)])
                ids = json.loads(result['stdout'])
                if type(ids) is not list or any(type(t) is not int for t in ids):
                    raise ValueError('invalid tokenizer output')
                reserve = 64 * len(ks)
                prompts[ks] = (p, digest(p), reserve, copy.deepcopy(context))
                return len(ids), reserve
            def generate(context, reserve):
                ks = tuple(row['key'] for row in context['results'])
                p, h, r, original = prompts[ks]
                if digest(p) != h or r != reserve or original != context:
                    raise ValueError('prompt mismatch')
                g = p.with_suffix('.gbnf')
                g.write_text(GRAMMAR.replace('ROWS', ' ws "," ws '.join(['row']*len(ks))), encoding='utf-8')
                out = sup.run([str(binpath/'llama-cli'), '-m', model, '-f', str(p), '-t', '2', '-tb', '2', '-c', '4096', '-n', str(reserve), '--temp', '0', '--seed', '42', '-ngl', '0', '--no-warmup', '--no-conversation', '--no-display-prompt', '--simple-io', '--grammar-file', str(g)])
                return json.loads(out['stdout'].decode().strip().removesuffix('[end of text]').strip(), object_pairs_hook=_unique, parse_constant=_bad_constant)
            return retrieve(client, c['as_of'], keys, Budget(4096, 1100 if len(keys) <= 8 else 2400, calls), measure=measure, generate=generate, check=sup.check)
    DisconnectSafeStdio(lookup, WireCaps(8192, 8192, 32)).serve(sys.stdin.buffer, sys.stdout.buffer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=pathlib.Path)
    args = parser.parse_args()
    try:
        serve(config(args.config))
    except Exception:
        print('CTXVYR launcher admission or transport failed', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
