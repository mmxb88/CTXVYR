"""L10-C1: persistent, bounded slices of a pinned current-knowledge snapshot.

Trusted append-only source and local staging DB. No task/loop diagnostics or
freshness assertion. New target or clock requires a new job identifier.
"""
import json
import sqlite3
from dataclasses import dataclass

from .anti_loop import _prefix
from .bounded import LimitExceeded, _positive
from .incremental import _source
from .journal import Conflict, canonical, digest, instant, nonempty, normalize


@dataclass(frozen=True)
class SliceCaps:
    rows: int
    row_bytes: int
    input_bytes: int
    state_entries: int
    state_bytes: int

    def __post_init__(self):
        for name in ('rows', 'row_bytes', 'input_bytes', 'state_entries', 'state_bytes'):
            _positive(name, getattr(self, name))


class ChunkedProjection:
    """Independent staging jobs; only complete historical views are exposed."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('''CREATE TABLE IF NOT EXISTS slice_jobs_v1 (
            project TEXT, job TEXT, source TEXT NOT NULL, at TEXT NOT NULL,
            ordinal INTEGER NOT NULL, checkpoint TEXT, target INTEGER NOT NULL,
            target_anchor TEXT, cursor INTEGER NOT NULL, anchor TEXT,
            entries INTEGER NOT NULL, bytes INTEGER NOT NULL,
            PRIMARY KEY(project,job))''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS slice_latest_v1 (
            project TEXT, job TEXT, key TEXT, seq INTEGER NOT NULL,
            body TEXT NOT NULL, sha TEXT NOT NULL, bytes INTEGER NOT NULL,
            PRIMARY KEY(project,job,key), FOREIGN KEY(project,job)
                REFERENCES slice_jobs_v1(project,job) ON DELETE CASCADE)''')

    def close(self):
        self.db.close()

    def _job(self, project, job):
        return self.db.execute('SELECT source,at,ordinal,checkpoint,target,target_anchor,cursor,anchor,entries,bytes FROM slice_jobs_v1 WHERE project=? AND job=?', (project, job)).fetchone()

    def step(self, journal, *, job, source_epoch, as_of, caps):
        nonempty(job)
        instant(as_of)
        if type(caps) is not SliceCaps:
            raise ValueError('explicit slice caps required')
        source = canonical(_source(journal, source_epoch))
        db = journal._db
        if db.in_transaction or self.db.in_transaction or db is self.db:
            raise Conflict('caller transaction active')
        key = (journal.project, job)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('BEGIN')
            state = self._job(*key)
            if state is None:
                cp = db.execute('SELECT ordinal,id,cursor FROM checkpoints ORDER BY ordinal DESC LIMIT 1').fetchone()
                ordinal, checkpoint, target = cp or (0, None, 0)
                target_anchor = self._anchor(db, target)
                cursor, anchor, entries, size = 0, None, 0, 0
                self.db.execute('INSERT INTO slice_jobs_v1 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', (*key, source, as_of, ordinal, checkpoint, target, target_anchor, cursor, anchor, entries, size))
            else:
                src, at, ordinal, checkpoint, target, target_anchor, cursor, anchor, entries, size = state
                if (src, at) != (source, as_of):
                    raise Conflict('job source or clock mismatch; use new job')
            if ordinal and db.execute('SELECT 1 FROM checkpoints WHERE ordinal=? AND id=? AND cursor=?', (ordinal, checkpoint, target)).fetchone() is None:
                raise Conflict('pinned checkpoint missing')
            if self._anchor(db, target) != target_anchor or self._anchor(db, cursor) != anchor:
                raise Conflict('pinned source boundary changed')
            if not (0 <= cursor <= target and 0 <= entries <= cursor and size >= 0):
                raise Conflict('invalid staging counters')
            if entries > caps.state_entries or size > caps.state_bytes:
                raise LimitExceeded('stored state budget exceeded')
            rows = total = 0
            while cursor < target and rows < caps.rows:
                meta = db.execute('SELECT seq,length(CAST(id AS BLOB))+length(CAST(business_key AS BLOB))+length(CAST(body AS BLOB))+length(CAST(sha256 AS BLOB)) FROM events WHERE seq>? AND seq<=? ORDER BY seq LIMIT 1', (cursor, target)).fetchone()
                if meta is None or meta[0] != cursor + 1:
                    raise Conflict('gap in pinned journal')
                seq, cost = meta
                if cost > caps.row_bytes or cost > caps.input_bytes:
                    raise LimitExceeded('single event exceeds slice budget')
                if cost > caps.input_bytes - total:
                    break
                raw = db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events WHERE seq=?', (seq,)).fetchone()
                decoded_seq, event = journal._decode(raw)
                if decoded_seq != seq:
                    raise Conflict('decoded sequence mismatch')
                if event['at'] <= as_of:
                    previous = self.db.execute('SELECT bytes FROM slice_latest_v1 WHERE project=? AND job=? AND key=?', (*key, event['key'])).fetchone()
                    # Account for key, body and checksum bytes (not SQLite overhead).
                    new_size = sum(len(s.encode('utf-8')) for s in (event['key'], raw[4], raw[5]))
                    next_entries = entries + (previous is None)
                    next_size = size - (previous[0] if previous else 0) + new_size
                    if next_entries > caps.state_entries or next_size > caps.state_bytes:
                        raise LimitExceeded('staging state budget exceeded')
                    self.db.execute('INSERT INTO slice_latest_v1 VALUES (?,?,?,?,?,?,?) ON CONFLICT(project,job,key) DO UPDATE SET seq=excluded.seq,body=excluded.body,sha=excluded.sha,bytes=excluded.bytes', (*key, event['key'], seq, raw[4], raw[5], new_size))
                    entries, size = next_entries, next_size
                cursor, anchor = seq, raw[5]
                rows += 1
                total += cost
            if canonical(_source(journal, source_epoch)) != source:
                raise Conflict('source identity changed')
            self.db.execute('UPDATE slice_jobs_v1 SET cursor=?,anchor=?,entries=?,bytes=? WHERE project=? AND job=?', (cursor, anchor, entries, size, *key))
            db.execute('COMMIT')
            self.db.execute('COMMIT')
            return dict(project=key[0], job=job, checkpoint=checkpoint, target=target,
                        cursor=cursor, rows=rows, input_bytes=total, entries=entries,
                        state_bytes=size, complete=cursor == target, action_authorized=False)
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    @staticmethod
    def _anchor(db, seq):
        if not seq:
            return None
        row = db.execute('SELECT sha256 FROM events WHERE seq=?', (seq,)).fetchone()
        if row is None:
            raise Conflict('pinned source boundary missing')
        return row[0]

    def completed_view(self, project, job, *, max_entries, max_state_bytes):
        """Materialize a completed, historical current view; separate output caps."""
        _positive('max_entries', max_entries)
        _positive('max_state_bytes', max_state_bytes)
        self.db.execute('BEGIN')
        try:
            state = self._job(project, job)
            if state is None or state[4] != state[6]:
                raise Conflict('job incomplete')
            _, at, _, cp, target, _, _, _, entries, size = state
            if entries > max_entries or size > max_state_bytes:
                raise LimitExceeded('view state budget exceeded')
            compact = []
            actual = 0
            for key, seq, body, sha, cost in self.db.execute('SELECT key,seq,body,sha,bytes FROM slice_latest_v1 WHERE project=? AND job=? ORDER BY seq', (project, job)):
                actual += sum(len(s.encode('utf-8')) for s in (key, body, sha))
                if actual > max_state_bytes or len(compact) >= max_entries:
                    raise LimitExceeded('view state budget exceeded')
                e = normalize(json.loads(body))
                if e['key'] != key or canonical(e) != body or digest(e) != sha or not 1 <= seq <= target or e['at'] > at:
                    raise Conflict('staged row integrity mismatch')
                if cost != sum(len(s.encode('utf-8')) for s in (key, body, sha)):
                    raise Conflict('staged byte count mismatch')
                compact.append(e)
            if (len(compact), actual) != (entries, size):
                raise Conflict('staging totals mismatch')
            view, _ = _prefix({'project': project}, compact, at)
            result = dict(project=project, checkpoint=cp, cursor=target, as_of=at,
                          current=view['current'], unsupported_fact_ids=view['unsupported_fact_ids'],
                          historical=True, action_authorized=False, truth_verified=False)
            self.db.execute('COMMIT')
            return result
        except BaseException:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise
