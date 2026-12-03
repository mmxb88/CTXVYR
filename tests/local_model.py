"""L14-E3A: opt-in offline GGUF text-completion backend for the paired runner."""
import hashlib
import importlib
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from aco.journal import canonical


@dataclass(frozen=True)
class LocalSpec:
    model: str
    sha256: str
    runtime_version: str
    weight_bytes: int
    context_tokens: int
    output_tokens: int
    threads: int
    seed: int
    request_bytes: int
    response_bytes: int


class LocalBackend:
    """Trusted immutable local artifacts; no download, credentials or transport."""
    def __init__(self, path, spec):
        if type(spec) is not LocalSpec:
            raise ValueError('explicit local specification required')
        if (any(type(v) is not str or not v.strip() for v in
                (spec.model, spec.sha256, spec.runtime_version)) or
                len(spec.sha256) != 64 or any(c not in '0123456789abcdef' for c in spec.sha256)):
            raise ValueError('invalid model identity')
        for name in ('weight_bytes','context_tokens','output_tokens','threads','request_bytes','response_bytes'):
            v = getattr(spec, name)
            if type(v) is not int or v < 1:
                raise ValueError('positive integer required: '+name)
        if (spec.output_tokens >= spec.context_tokens or spec.response_bytes > 10000 or
                type(spec.seed) is not int or not 0 <= spec.seed < 2**32-1):
            raise ValueError('invalid generation limits')
        self.spec = spec
        self.path = Path(path).resolve(strict=True)
        self.identity = self._stat()
        h = hashlib.sha256()
        with self.path.open('rb') as f:
            head = f.read(4)
            if head != b'GGUF':
                raise ValueError('single GGUF file required')
            h.update(head); total = len(head)
            while block := f.read(1024*1024):
                total += len(block)
                if total > spec.weight_bytes:
                    raise ValueError('weight byte cap exceeded')
                h.update(block)
        self._check()
        if total != self.identity[2] or h.hexdigest() != spec.sha256:
            raise ValueError('weight digest mismatch')
        self.runtime = importlib.import_module('llama_cpp')
        if getattr(self.runtime, '__version__', None) != spec.runtime_version:
            raise ValueError('runtime version mismatch')

    def _stat(self):
        s = self.path.stat()
        if not stat.S_ISREG(s.st_mode) or not 4 <= s.st_size <= self.spec.weight_bytes:
            raise ValueError('invalid weight file or size')
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns

    def _check(self):
        if self._stat() != self.identity:
            raise ValueError('weight file changed after admission')

    def provenance(self):
        settings = asdict(self.spec)
        for k in ('model','sha256'):
            del settings[k]
        return dict(kind='local_model', model=self.spec.model, artifact_sha256=self.spec.sha256,
                    settings=dict(settings, framing='canonical-messages-v1', temperature=0.0,
                                  n_gpu_layers=0, n_batch=min(128,self.spec.context_tokens)))

    def _prompt(self, messages):
        if (type(messages) is not list or len(messages) != 2 or any(
                type(m) is not dict or set(m) != {'role','content'} or m['role'] != role or
                type(m['content']) is not str for m,role in zip(messages,('system','user')))):
            raise ValueError('expected system and user messages')
        raw = (canonical(messages)+'\nAssistant JSON response:\n').encode('ascii')
        if len(raw) > self.spec.request_bytes:
            raise ValueError('request byte cap exceeded')
        return raw

    def _load(self):
        self._check()
        s = self.spec
        return self.runtime.Llama(model_path=str(self.path), n_ctx=s.context_tokens,
            n_threads=s.threads, n_threads_batch=s.threads, n_gpu_layers=0,
            n_batch=min(128,s.context_tokens), seed=s.seed, verbose=False)

    def _tokens(self, model, raw):
        self._check()
        if model.n_ctx() != self.spec.context_tokens:
            raise ValueError('runtime context differs from requested context')
        return model.tokenize(raw, add_bos=True, special=False)

    def preflight(self, messages):
        raw = self._prompt(messages)
        model = self._load()
        try:
            n = len(self._tokens(model,raw))
            return dict(prompt_tokens=n, fits=n+self.spec.output_tokens <= self.spec.context_tokens)
        finally:
            model.close(); self._check()

    def __call__(self, messages):
        raw = self._prompt(messages)
        model = self._load()
        try:
            tokens = self._tokens(model,raw)
            s = self.spec
            if len(tokens)+s.output_tokens > s.context_tokens:
                raise ValueError('context overflow; no truncation')
            result = model.create_completion(prompt=tokens, max_tokens=s.output_tokens,
                                             temperature=0.0, seed=s.seed, stream=False)
            choices = result['choices']
            if len(choices) != 1 or choices[0]['finish_reason'] != 'stop':
                raise ValueError('incomplete model response')
            if result['usage']['prompt_tokens'] != len(tokens):
                raise ValueError('runtime token accounting mismatch')
            text = choices[0]['text']
            if type(text) is not str:
                raise ValueError('text response required')
            out = text.encode('utf-8')
            if len(out) > s.response_bytes:
                raise ValueError('response byte cap exceeded')
            return out
        finally:
            model.close(); self._check()
