import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from aco.journal import Journal, Conflict, digest

T = '2026-01-01T00:00:00.000000Z'
LATER = '2026-01-02T00:00:00.000000Z'


def event(ident='h1', key='claim', kind='hypothesis', value='synthetic', **kw):
    return dict(id=ident, key=key, kind=kind, value=value, **(dict(version=1, at=T, source='fixture', supersedes=None, expires=None, evidence=[]) | kw))


def proof():
    return event('p1', 'proof', 'evidence', {'content': 'sample', 'sha256': digest('sample')})


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_isolation(self):
        with Journal(self.root, 'A') as a, Journal(self.root, 'B') as b:
            a.commit('c1', [proof(), event(kind='fact', evidence=['p1'])])
            with self.assertRaises(Conflict):
                b.commit('c1', [event(kind='fact', evidence=['p1'])])
            self.assertIsNone(b.recover(as_of=T)['checkpoint'])
            b.commit('c1', [event(value='B')])
            self.assertEqual(b.recover(as_of=T)['history'][0]['value'], 'B')
            self.assertEqual(len(a.recover(as_of=T)['history']), 2)

    def test_idempotence(self):
        with Journal(self.root, 'A') as j:
            self.assertEqual(j.commit('c1', [event()]), 1)
            j.commit('c2', [event()])
            self.assertEqual(j.commit('c1', [event()]), 1)
            self.assertEqual(j.recover(as_of=T)['checkpoint'], 'c2')
            self.assertEqual(len(j.recover(as_of=T)['history']), 1)
            with self.assertRaises(Conflict):
                j.commit('c1', [event(value='changed')])
            with self.assertRaises(Conflict):
                j.commit('c3', [event(value='changed')])

    def test_rollback_on_conflict(self):
        with Journal(self.root, 'A') as j:
            j.commit('c1', [event()])
            before = j.recover(as_of=T)
            with self.assertRaises(Conflict):
                j.commit('c2', [proof(), event(value='changed')])
            self.assertEqual(j.recover(as_of=T), before)

    def test_fact_requires_evidence(self):
        with Journal(self.root, 'A') as j:
            with self.assertRaises(ValueError):
                j.commit('c1', [event(kind='fact')])
            with self.assertRaises(ValueError):
                j.commit('c1', [event('p1', 'proof', 'evidence', {'content': 'sample', 'sha256': 'bad'})])
            self.assertIsNone(j.recover(as_of=T)['checkpoint'])
            j.commit('c1', [event()])
            self.assertEqual(j.recover(as_of=T)['current'][0]['kind'], 'hypothesis')

    def test_revision_expiry_and_provenance(self):
        with Journal(self.root, 'A') as j:
            j.commit('c1', [event(), proof()])
            j.commit('c2', [event('f2', kind='fact', version=2, supersedes='h1', evidence=['p1'], expires=LATER)])
            state = j.recover(as_of=T)
            self.assertEqual([e['id'] for e in state['current']], ['f2', 'p1'])
            self.assertEqual(state['history'][0]['source'], 'fixture')
            self.assertEqual([e['id'] for e in j.recover(as_of=LATER)['current']], ['p1'])
            with self.assertRaises(Conflict):
                j.commit('c3', [event('f3', version=3, supersedes='h1')])

    def test_superseded_evidence_excludes_fact(self):
        with Journal(self.root, 'A') as j:
            j.commit('c1', [proof(), event(kind='fact', evidence=['p1'])])
            j.commit('c2', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
            s = j.recover(as_of=T)
            self.assertEqual(s['unsupported_fact_ids'], ['h1'])
            self.assertEqual([e['id'] for e in s['current']], ['p2'])

    def test_process_interruption_before_commit(self):
        with Journal(self.root, 'A') as j:
            j.commit('c1', [event()])
            before = j.recover(as_of=T)
        child = '''
import os, sys
from aco.journal import Journal
from tests.test_journal import proof
with Journal(sys.argv[1], 'A') as j:
    j._db.set_trace_callback(lambda sql: os._exit(73) if sql.strip().upper() == 'COMMIT' else None)
    j.commit('c2', [proof()])
'''
        result = subprocess.run([sys.executable, '-B', '-c', child, self.root], cwd=Path(__file__).resolve().parents[1], timeout=15, capture_output=True)
        self.assertEqual(result.returncode, 73, result.stderr)
        with Journal(self.root, 'A') as j:
            self.assertEqual(j.recover(as_of=T), before)
            j.commit('c2', [proof()])
            self.assertEqual(j.recover(as_of=T)['checkpoint'], 'c2')
            self.assertEqual(len(j.recover(as_of=T)['history']), 2)
