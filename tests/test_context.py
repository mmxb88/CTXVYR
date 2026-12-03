import json
import tempfile
import unittest
from aco.context import BudgetExceeded, build_context
from aco.journal import Conflict, Journal
from tests.test_journal import T, LATER, event, proof


class ContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(tmp.name, 'A')
        self.addCleanup(self.j.close)

    def build(self, budget=100000, at=T):
        return build_context(self.j, as_of=at, budget_bytes=budget)

    def test_critical_boundary(self):
        self.j.commit('c1', [event('o', 'goal', 'objective'),
                             event('c', 'rule', 'constraint', 'é')])
        full = self.build()
        self.assertEqual(self.build(len(full)), full)
        with self.assertRaises(BudgetExceeded) as exc:
            self.build(len(full) - 1)
        self.assertEqual(exc.exception.required, len(full))
        self.assertEqual([e['id'] for e in json.loads(full)['entries']], ['o', 'c'])
        self.assertEqual(self.j.recover(as_of=T)['checkpoint'], 'c1')

    def test_optional_budget_and_determinism(self):
        self.j.commit('c1', [event('o', 'goal', 'objective'),
                             event('h', 'claim', 'hypothesis', 'x' * 4096)])
        with self.assertRaises(BudgetExceeded) as exc:
            self.build(0)
        budget = exc.exception.required
        payload = self.build(budget)
        self.assertEqual(payload, self.build(budget))
        self.assertLessEqual(len(payload), budget)
        result = json.loads(payload)
        self.assertEqual(result['omitted_count'], 1)
        self.assertEqual([e['id'] for e in result['entries']], ['o'])
        self.assertEqual(json.loads(self.build())['entries'][1]['kind'], 'hypothesis')

    def test_dependency_atomicity(self):
        self.j.commit('c1', [event('o', 'goal', 'objective'), proof(),
                             event('f', 'claim', 'fact', 'x' * 4096, evidence=['p1'])])
        with self.assertRaises(BudgetExceeded) as exc:
            self.build(0)
        result = json.loads(self.build(exc.exception.required))
        self.assertEqual([e['id'] for e in result['entries']], ['o'])
        self.assertEqual(result['omitted_count'], 2)
        self.assertEqual([e['id'] for e in json.loads(self.build())['entries']], ['o', 'f', 'p1'])

    def test_critical_transitive_evidence(self):
        p = proof()
        p2 = event('p2', 'proof2', 'evidence', p['value'], evidence=['p1'])
        self.j.commit('c1', [p, p2, event('c', 'rule', 'constraint', evidence=['p2'])])
        full = self.build()
        self.assertEqual([e['id'] for e in json.loads(full)['entries']], ['c', 'p1', 'p2'])
        with self.assertRaises(BudgetExceeded):
            self.build(len(full) - 1)
        self.j.commit('c2', [event('p3', 'proof', 'evidence', p['value'], version=2, supersedes='p1')])
        with self.assertRaises(Conflict):
            self.build()

    def test_expired_critical_no_fallback(self):
        self.j.commit('c1', [event('o', 'goal', 'objective')])
        self.j.commit('c2', [event('o2', 'goal', 'objective', version=2, supersedes='o', expires=LATER)])
        with self.assertRaises(Conflict):
            self.build(at=LATER)
        self.assertEqual(json.loads(self.build())['entries'][0]['id'], 'o2')

    def test_superseded_fact_and_hypothesis(self):
        self.j.commit('c1', [proof(), event('f', 'claim', 'fact', evidence=['p1']),
                             event('h', 'guess', 'hypothesis')])
        self.j.commit('c2', [event('p2', 'proof', 'evidence', proof()['value'], version=2, supersedes='p1')])
        result = json.loads(self.build())
        self.assertEqual(result['unsupported_count'], 1)
        self.assertEqual([(e['id'], e['kind']) for e in result['entries']], [('h', 'hypothesis'), ('p2', 'evidence')])

    def test_revision_and_future(self):
        self.j.commit('c1', [event('o', 'goal', 'objective')])
        self.j.commit('c2', [event('o2', 'goal', 'objective', version=2, supersedes='o', at=LATER)])
        self.assertEqual(json.loads(self.build())['entries'][0]['id'], 'o')
        self.assertEqual(json.loads(self.build(at=LATER))['entries'][0]['id'], 'o2')

    def test_empty_and_invalid_budget(self):
        result = json.loads(self.build())
        self.assertEqual((result['checkpoint'], result['cursor'], result['entries']), (None, 0, []))
        for budget in (-1, True, 1.5, '100'):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                self.build(budget)

    def test_project_isolation(self):
        self.j.commit('c1', [event('o', 'goal', 'objective', 'A only')])
        with Journal(self.root, 'B') as b:
            b.commit('c1', [event('o', 'goal', 'objective', 'B only')])
            payload = build_context(b, as_of=T, budget_bytes=100000)
            self.assertEqual(json.loads(payload)['project'], 'B')
            self.assertNotIn(b'A only', payload)
        self.assertEqual(json.loads(self.build())['entries'][0]['value'], 'A only')
