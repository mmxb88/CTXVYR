import tempfile
import unittest

from aco.journal import Conflict, Journal
from aco.progress import project_progress
from tests.test_journal import T, LATER, event, proof


def task(ident='a1', key='task:a', status='pending', deps=(), pins=None,
         critical=('o1',), objective='o1', evidence=(), **kw):
    return event(ident, key, 'decision', {
        'objective': objective, 'critical_ids': sorted(critical),
        'status': status, 'depends_on': sorted(deps), 'pins': pins or {},
    }, evidence=sorted(evidence), **kw)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [event('o1', 'goal', 'objective'), proof()])

    def projection(self, at=T):
        return project_progress(self.j, as_of=at)

    def rows(self, at=T):
        return {r['key']: r for r in self.projection(at)['tasks']}

    def test_pending_and_verified_completion(self):
        self.j.commit('one', [task(), task('b1', 'task:b', deps=['task:a'])])
        rows = self.rows()
        self.assertTrue(rows['task:a']['ready_for_review'])
        self.assertEqual(rows['task:b']['effective'], 'blocked')
        self.j.commit('two', [task('a2', status='complete', evidence=['p1'],
                                    version=2, supersedes='a1')])
        rows = self.rows()
        self.assertEqual(rows['task:a']['effective'], 'complete')
        self.assertEqual(rows['task:b']['effective'], 'pending')

    def test_completion_without_proof_fails_closed(self):
        self.j.commit('one', [task(status='complete')])
        with self.assertRaises(Conflict):
            self.projection()

    def test_proof_replacement_invalidates_transitively(self):
        self.j.commit('one', [task(status='complete', evidence=['p1']),
            task('b1', 'task:b', 'complete', deps=['task:a'],
                 pins={'task:a': 'a1'}, evidence=['p1'])])
        self.assertEqual(self.rows()['task:b']['effective'], 'complete')
        self.j.commit('two', [event('p2', 'proof', 'evidence', proof()['value'],
                                    version=2, supersedes='p1')])
        self.assertEqual({r['effective'] for r in self.rows().values()}, {'review_required'})

    def test_transitive_proof_chain(self):
        self.j.commit('one', [event('q1', 'q', 'evidence', proof()['value'], evidence=['p1']),
                              task(status='complete', evidence=['q1'])])
        self.assertEqual(self.rows()['task:a']['effective'], 'complete')
        self.j.commit('two', [event('p2', 'proof', 'evidence', proof()['value'],
                                    version=2, supersedes='p1')])
        self.assertEqual(self.rows()['task:a']['effective'], 'review_required')

    def test_new_constraint_and_objective_revision(self):
        self.j.commit('one', [task(status='complete', evidence=['p1'])])
        self.j.commit('two', [event('c1', 'rule', 'constraint', at=LATER),
                             event('o2', 'goal', 'objective', version=2, supersedes='o1', at=LATER)])
        self.assertEqual(self.rows(T)['task:a']['effective'], 'complete')
        self.assertEqual(self.rows(LATER)['task:a']['effective'], 'review_required')
        self.j.commit('three', [task('a2', status='complete', evidence=['p1'],
            version=2, supersedes='a1', at=LATER, critical=['c1', 'o2'], objective='o2')])
        self.assertEqual(self.rows(LATER)['task:a']['effective'], 'complete')

    def test_dependency_revision_requires_review(self):
        self.j.commit('one', [task(status='complete', evidence=['p1']),
            task('b1', 'task:b', 'complete', deps=['task:a'],
                 pins={'task:a': 'a1'}, evidence=['p1'])])
        self.j.commit('two', [task('a2', status='complete', evidence=['p1'],
                                    version=2, supersedes='a1')])
        self.assertEqual(self.rows()['task:a']['effective'], 'complete')
        self.assertEqual(self.rows()['task:b']['effective'], 'review_required')

    def test_missing_dependency_never_ready(self):
        self.j.commit('one', [task(deps=['task:missing'])])
        r = self.rows()['task:a']
        self.assertEqual(r['effective'], 'blocked')
        self.assertFalse(r['ready_for_review'])

    def test_cycle_and_self_cycle(self):
        for project, entries in [('cycle', [task(deps=['task:b']), task('b1', 'task:b', deps=['task:a'])]),
                                 ('self', [task(deps=['task:a'])])]:
            with self.subTest(project=project), Journal(self.root, project) as j:
                j.commit('base', [event('o1', 'goal', 'objective'), *entries])
                with self.assertRaises(Conflict):
                    project_progress(j, as_of=T)

    def test_expired_task_does_not_fall_back(self):
        self.j.commit('one', [task()])
        self.j.commit('two', [task('a2', status='complete', evidence=['p1'],
                                    version=2, supersedes='a1', expires=LATER)])
        r = self.rows(LATER)['task:a']
        self.assertEqual((r['id'], r['effective']), ('a2', 'review_required'))

    def test_critical_expiry_blocks_projection(self):
        self.j.commit('one', [task(), event('o2', 'goal', 'objective', version=2,
                                           supersedes='o1', expires=LATER)])
        with self.assertRaises(Conflict):
            self.projection(LATER)

    def test_read_only_determinism_and_isolation(self):
        self.j.commit('one', [task()])
        before = self.j.recover(as_of=T)
        self.assertEqual(self.projection(), self.projection())
        self.assertEqual(self.j.recover(as_of=T), before)
        with Journal(self.root, 'B') as b:
            b.commit('base', [event('o1', 'goal', 'objective'), task(status='blocked')])
            self.assertEqual(project_progress(b, as_of=T)['tasks'][0]['effective'], 'blocked')
        self.assertEqual(self.rows()['task:a']['effective'], 'pending')

    def test_malformed_reserved_key(self):
        self.j.commit('one', [event('bad', 'task:bad', 'hypothesis')])
        with self.assertRaises(Conflict):
            self.projection()
