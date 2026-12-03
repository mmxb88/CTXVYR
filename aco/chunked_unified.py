"""L10-C4: advisory, pinned integration of the two resumable replay paths."""
import json
from pathlib import Path

from .graph_checks import checkpoint as _graph_checkpoint
from .anti_loop import _prefix, _Snapshot
from .bounded import LimitExceeded, _positive
from .chunked import ChunkedProjection, SliceCaps
from .chunked_loops import ChunkedLoops
from .context import build_context
from .contradictions import project_contradictions
from .incremental import _source
from .journal import Conflict, canonical, digest, instant, normalize, nonempty
from .progress import project_progress
from .reflection import PREFIX, _review, plan_reflection
from .single_scan import SingleScanLoops
from .unified import _combine


class _CheckedSource:
    def __init__(self, journal, at):
        self._db, self.project = journal._db, journal.project
        self.journal, self.at = journal, at

    def _decode(self, row):
        seq, event = self.journal._decode(row)
        # Invalid historical receipts must not disappear through compaction.
        if event['at'] <= self.at and event['key'].startswith(PREFIX):
            _review(event)
        return seq, event


class ChunkedUnified:
    """Use a dedicated trusted directory and serialized cooperating caller.

    Each step admits one slice per child, not one shared physical quota.
    Children may commit independently. A mismatched pin requires a fresh job.
    No report is returned until both finish. Reports describe historical pins.
    The caller chooses general replay or single scan; no silent fallback.
    """
    def __init__(self, root, *, mode):
        if mode not in ('general', 'single'):
            raise ValueError('explicit replay mode required')
        self.mode = mode
        root = Path(root) / mode
        root.mkdir(parents=True, exist_ok=True)
        self.current = ChunkedProjection(root / 'checked-current.sqlite')
        try:
            self.loops = (ChunkedLoops if mode == 'general' else SingleScanLoops)(root / 'loops.sqlite')
        except BaseException:
            self.current.close()
            raise

    def close(self):
        self.current.close()
        self.loops.close()

    def step(self, journal, *, job, source_epoch, as_of, current_caps, loop_caps,
             loop_limits, context_bytes, report_bytes, max_attempts_per_issue,
             max_proposals):
        nonempty(job)
        instant(as_of)
        _positive('report_bytes', report_bytes)
        _positive('max_attempts_per_issue', max_attempts_per_issue)
        for n in (context_bytes, max_proposals):
            _graph_checkpoint()
            if type(n) is not int or n < 0:
                raise ValueError('nonnegative integer required')
        if type(current_caps) is not SliceCaps or type(loop_caps) is not SliceCaps:
            raise ValueError('explicit slice caps required')
        if type(loop_limits) is not dict or set(loop_limits) != {
                'max_attempts', 'max_stagnant', 'max_cycle_period', 'max_receipts'}:
            raise ValueError('invalid loop limits')
        for k, v in loop_limits.items():
            _graph_checkpoint()
            _positive(k, v)
        source = _source(journal, source_epoch)
        key = (journal.project, job)
        common = dict(job=job, source_epoch=source_epoch, as_of=as_of)
        a = self.current.step(_CheckedSource(journal, as_of), caps=current_caps, **common)
        b = self.loops.step(journal, caps=loop_caps, **common, **loop_limits)
        state = self.current._job(*key)
        replay = self.loops._load(key, loop_caps)
        if state is None or replay is None:
            raise Conflict('missing child pin')
        pin = (canonical(source), as_of, replay['ordinal'], replay['checkpoint'],
               replay['cursor'], replay['target_anchor'])
        if state[:6] != pin or replay['source'] != source or replay['as_of'] != as_of:
            raise Conflict('child pins differ; use new job')
        if (a['checkpoint'], a['target']) != (b['checkpoint'], b['target']):
            raise Conflict('child result mismatch')
        complete = a['complete'] and b['complete']
        report = None
        if complete:
            snapshot = self._snapshot(key, state, current_caps)
            view = _Snapshot(snapshot, as_of)
            current = dict(project=key[0], checkpoint=state[3], cursor=state[4], as_of=as_of,
                context=json.loads(build_context(view, as_of=as_of, budget_bytes=context_bytes)),
                progress=project_progress(view, as_of=as_of),
                contradictions=project_contradictions(view, as_of=as_of),
                reflection=plan_reflection(view, as_of=as_of,
                    max_attempts_per_issue=max_attempts_per_issue, max_proposals=max_proposals))
            result = _combine(current, b['report'])
            result.update(schema='aco-chunked-unified-v1', historical=True)
            report = canonical(result).encode('ascii')
            if len(report) > report_bytes:
                raise LimitExceeded('unified report exceeds output budget')
        if _source(journal, source_epoch) != source:
            raise Conflict('source identity changed')
        return dict(project=key[0], job=job, checkpoint=state[3], target=state[4],
                    complete=complete, report=report, historical=True, action_authorized=False,
                    rows=a['rows']+b['rows'], input_bytes=a['input_bytes']+b['input_bytes'])

    def _snapshot(self, key, state, caps):
        db = self.current.db
        db.execute('BEGIN')
        try:
            if self.current._job(*key) != state or state[4] != state[6]:
                raise Conflict('current pin changed or incomplete')
            _, at, _, cp, target, _, _, _, entries, size = state
            compact, total = [], 0
            for k, seq, body, sha, cost in db.execute('SELECT key,seq,body,sha,bytes FROM slice_latest_v1 WHERE project=? AND job=? ORDER BY seq', key):
                _graph_checkpoint()
                total += sum(len(s.encode('utf-8')) for s in (k, body, sha))
                if total > caps.state_bytes or len(compact) >= caps.state_entries:
                    raise LimitExceeded('compact view exceeds budget')
                event = normalize(json.loads(body))
                if event['key'] != k or canonical(event) != body or digest(event) != sha or not 1 <= seq <= target or event['at'] > at:
                    raise Conflict('staged row integrity mismatch')
                if cost != sum(len(s.encode('utf-8')) for s in (k, body, sha)):
                    raise Conflict('staged byte count mismatch')
                compact.append(event)
            if (len(compact), total) != (entries, size):
                raise Conflict('staging totals mismatch')
            view, _ = _prefix({'project': key[0]}, compact, at)
            view.update(checkpoint=cp, cursor=target)
            db.execute('COMMIT')
            return view
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
