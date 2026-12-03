"""L14-E2: durable, serial, offline evaluation runner with an injected backend."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager

from aco.journal import canonical, digest
from tests.cognitive_pairs import summarize


class RunConflict(ValueError):
    pass


class Runner:
    """Trusted host supplies a fresh-session callable; no transport implemented.

    A durable claim precedes every invocation. An ambiguous interruption is
    never retried automatically. Separate fixture and actual-model run identities.
    """
    def __init__(self, path, prompts, *, provenance, response_bytes=10000):
        if (type(provenance) is not dict or set(provenance) !=
                {'kind', 'model', 'artifact_sha256', 'settings'}
                or provenance['kind'] not in ('fixture', 'local_model')
                or type(provenance['model']) is not str or not provenance['model'].strip()
                or type(provenance['artifact_sha256']) is not str
                or len(provenance['artifact_sha256']) != 64
                or any(c not in '0123456789abcdef' for c in provenance['artifact_sha256'])
                or type(provenance['settings']) is not dict
                or type(response_bytes) is not int or not 1 <= response_bytes <= 10000):
            raise ValueError('explicit provenance and bounded response required')
        self.prompts = {}
        for p in prompts:
            if type(p) is not dict or set(p) != {'trial', 'messages'} or p['trial'] in self.prompts:
                raise ValueError('invalid or duplicate prompt')
            self.prompts[p['trial']] = canonical(p)
        if not self.prompts:
            raise ValueError('empty experiment')
        self.response_bytes = response_bytes
        self.identity = canonical(dict(schema='aco-cognitive-run-v1', provenance=provenance,
            response_bytes=response_bytes, prompts=digest(sorted(self.prompts.values()))))
        self.db = sqlite3.connect(path, isolation_level=None)
        try:
            with self.tx():
                self.db.execute('CREATE TABLE IF NOT EXISTS run (id INTEGER PRIMARY KEY CHECK(id=1), identity TEXT NOT NULL)')
                self.db.execute('CREATE TABLE IF NOT EXISTS trials (id TEXT PRIMARY KEY, state TEXT NOT NULL, raw BLOB, sha TEXT)')
                old = self.db.execute('SELECT identity FROM run WHERE id=1').fetchone()
                if old is None:
                    self.db.execute('INSERT INTO run VALUES (1,?)', (self.identity,))
                elif old[0] != self.identity:
                    raise RunConflict('experiment or provenance changed')
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    def close(self):
        self.db.close()

    def run(self, backend, *, max_calls):
        if type(max_calls) is not int or max_calls < 1 or not callable(backend):
            raise ValueError('positive call budget and backend required')
        calls = 0
        for ident, prompt in sorted(self.prompts.items()):
            if calls == max_calls:
                break
            with self.tx():
                claimed = self.db.execute('INSERT OR IGNORE INTO trials VALUES (?,\'claimed\',NULL,NULL)', (ident,)).rowcount
            if not claimed:
                continue
            calls += 1
            try:
                raw = backend(json.loads(prompt)['messages'])
            except Exception:
                self.finish(ident, 'failed', None)
                continue
            if type(raw) is not bytes or len(raw) > self.response_bytes:
                self.finish(ident, 'rejected', None)
            else:
                self.finish(ident, 'returned', raw)
        return calls

    def finish(self, ident, state, raw):
        sha = hashlib.sha256(raw).hexdigest() if raw is not None else None
        with self.tx():
            if self.db.execute('UPDATE trials SET state=?,raw=?,sha=? WHERE id=? AND state=\'claimed\'',
                               (state, raw, sha, ident)).rowcount != 1:
                raise RunConflict('claim lost')

    def report(self, manifest):
        if {m['trial'] for m in manifest} != set(self.prompts):
            raise RunConflict('manifest does not match prompt IDs')
        for m in manifest:
            p = json.loads(self.prompts[m['trial']])
            if json.loads(p['messages'][1]['content'])['request_id'] != m['request_id']:
                raise RunConflict('manifest request mismatch')
        responses, states = {}, {k: 'pending' for k in self.prompts}
        for ident, state, raw, sha in self.db.execute('SELECT id,state,raw,sha FROM trials'):
            if ident not in states or state not in ('claimed','failed','rejected','returned'):
                raise RunConflict('invalid stored trial')
            if state == 'returned':
                if type(raw) is not bytes or len(raw) > self.response_bytes or hashlib.sha256(raw).hexdigest() != sha:
                    raise RunConflict('stored response integrity mismatch')
                responses[ident] = raw
            elif raw is not None or sha is not None:
                raise RunConflict('invalid non-returned receipt')
            states[ident] = state
        return dict(identity=json.loads(self.identity), states=states,
                    scores=summarize(manifest, responses), returned=len(responses))
