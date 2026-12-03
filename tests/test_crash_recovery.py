"""L14-C: abrupt subprocess exits around actual SQLite commit boundaries."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aco import disk_index
from aco.chunked import ChunkedProjection, SliceCaps
from aco.journal import Conflict, Journal
from aco.relevance import IndexCaps, SearchCaps
from aco.retrieval import RetrievalCaps
from tests.test_journal import T, event, proof

EXIT = 73
IC = IndexCaps(100, 10000, 1000000, 10000)
SC = SearchCaps(1000, 20, 1000, 100, 100000)
RC = RetrievalCaps(100, 1000, 10000, 1000000, 1000000)
SLICE = SliceCaps(2, 10000, 100000, 100, 1000000)
OPTIONS = dict(source_epoch='fixture', as_of=T)


def batch():
    return [event('a2','alpha','fact',value='sapphire',version=2,
                  supersedes='a1',evidence=['p1']), event('b1','beta',value='cobalt')]


class Cut:
    def __init__(self, db, phase):
        self.db, self.phase = db, phase

    def __getattr__(self, name):
        return getattr(self.db, name)

    def execute(self, sql, *args):
        if sql == 'COMMIT':
            if self.phase == 'before':
                os._exit(EXIT)
            self.db.execute(sql, *args)
            os._exit(EXIT)
        return self.db.execute(sql, *args)


def worker(root, target, phase):
    # No sockets, nested children or external execution in this worker.
    def audit(name, args):
        if name.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn',
                            'os.posix_spawn', 'os.fork', 'os.system')):
            raise RuntimeError('external operation blocked')
    sys.addaudithook(audit)
    with Journal(root, 'A') as j:
        if target == 'journal':
            j._db = Cut(j._db, phase)
            j.commit('next', batch())
        elif target == 'index':
            connect = disk_index._connect
            with patch.object(disk_index, '_connect', side_effect=lambda *a: Cut(connect(*a), phase)):
                disk_index.advance(root/'index.sqlite', j, caps=IC, max_postings=10000, **OPTIONS)
        elif target == 'projection':
            p = ChunkedProjection(root/'projection.sqlite')
            p.db = Cut(p.db, phase)
            p.step(j, job='job', caps=SLICE, **OPTIONS)
        else:
            raise ValueError('unknown fixture target')
    raise AssertionError('cut was not reached')


def snapshot(path, tables):
    with sqlite3.connect(path) as db:
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise AssertionError('SQLite integrity check failed')
        return tuple(db.execute('SELECT * FROM '+table+' ORDER BY 1,2').fetchall() for table in tables)


class CrashRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        with Journal(self.root,'A') as j:
            j.commit('base',[proof(),event('a1','alpha','fact',value='quartz',evidence=['p1'])])
        self.source = next(self.root.glob('*.sqlite3'))

    def cut(self, target, phase):
        result = subprocess.run([sys.executable,'-B','-m','tests.test_crash_recovery',
            str(self.root),target,phase], capture_output=True, timeout=10, check=False)
        self.assertEqual(result.returncode, EXIT, (result.stdout,result.stderr))
        print('L14-C', target, phase, 'child_exit', result.returncode, flush=True)

    def journal_case(self, phase):
        tables = ('events','checkpoints'); before = snapshot(self.source,tables)
        self.cut('journal',phase)
        recovered = snapshot(self.source,tables)
        if phase == 'before':
            self.assertEqual(recovered,before)
        else:
            self.assertEqual(tuple(map(len,recovered)),(4,2))
        with Journal(self.root,'A') as j:
            self.assertEqual(j.commit('next',batch()),4)
            committed = snapshot(self.source,tables)
            if phase == 'after': self.assertEqual(committed,recovered)
            self.assertEqual(j.commit('next',batch()),4)
            self.assertEqual(snapshot(self.source,tables),committed)
            self.assertEqual({e['id'] for e in j.recover(as_of=T)['current']},{'p1','a2','b1'})

    def index_case(self, phase):
        path = self.root/'index.sqlite'; tables = ('disk_meta_v1','disk_post_v1')
        with Journal(self.root,'A') as j:
            disk_index.advance(path,j,caps=IC,max_postings=10000,**OPTIONS)
            j.commit('next',batch())
        before = snapshot(path,tables); source = snapshot(self.source,('events','checkpoints'))
        self.cut('index',phase)
        recovered = snapshot(path,tables)
        if phase == 'before': self.assertEqual(recovered,before)
        with Journal(self.root,'A') as j:
            def find(q): return disk_index.find(path,j,query=q,limit=10,caps=SC,retrieval_caps=RC,**OPTIONS)
            if phase == 'before':
                with self.assertRaises(Conflict): find('quartz')
            delta = disk_index.advance(path,j,caps=IC,max_postings=10000,**OPTIONS)
            self.assertEqual(delta['decoded_rows'],2 if phase == 'before' else 0)
            if phase == 'after': self.assertEqual(snapshot(path,tables),recovered)
            fresh = self.root/'fresh.sqlite'
            disk_index.advance(fresh,j,caps=IC,max_postings=10000,**OPTIONS)
            self.assertEqual(snapshot(path,tables),snapshot(fresh,tables))
            self.assertEqual(snapshot(self.source,('events','checkpoints')),source)

    def projection_case(self, phase):
        path = self.root/'projection.sqlite'; tables = ('slice_jobs_v1','slice_latest_v1')
        with Journal(self.root,'A') as j:
            j.commit('next',batch())
            p = ChunkedProjection(path)
            try: self.assertEqual(p.step(j,job='job',caps=SLICE,**OPTIONS)['cursor'],2)
            finally: p.close()
        before = snapshot(path,tables); source = snapshot(self.source,('events','checkpoints'))
        self.cut('projection',phase)
        recovered = snapshot(path,tables)
        if phase == 'before': self.assertEqual(recovered,before)
        with Journal(self.root,'A') as j:
            p = ChunkedProjection(path)
            try:
                if phase == 'before':
                    with self.assertRaises(Conflict): p.completed_view('A','job',max_entries=100,max_state_bytes=1000000)
                r = p.step(j,job='job',caps=SLICE,**OPTIONS)
                self.assertTrue(r['complete']); self.assertEqual(r['rows'],2 if phase == 'before' else 0)
                if phase == 'after': self.assertEqual(snapshot(path,tables),recovered)
                view = p.completed_view('A','job',max_entries=100,max_state_bytes=1000000)
                self.assertEqual(view['current'],j.recover(as_of=T)['current'])
            finally: p.close()
        self.assertEqual(snapshot(self.source,('events','checkpoints')),source)

    def test_journal_before(self): self.journal_case('before')
    def test_journal_after(self): self.journal_case('after')
    def test_index_before(self): self.index_case('before')
    def test_index_after(self): self.index_case('after')
    def test_projection_before(self): self.projection_case('before')
    def test_projection_after(self): self.projection_case('after')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('fixture worker only')
    worker(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
