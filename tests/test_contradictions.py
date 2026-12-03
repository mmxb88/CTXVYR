import tempfile
import unittest

from aco.contradictions import project_contradictions
from aco.journal import Conflict, Journal
from tests.test_journal import T, LATER, event, proof


def claim(ident, value, kind='fact', *, scope='snapshot-1', subject='service',
          predicate='state', key=None, evidence=None, **kw):
    return event(ident, key or 'claim:' + ident, kind,
                 {'scope': scope, 'subject': subject, 'predicate': predicate,
                  'value': value},
                 evidence=['p1'] if evidence is None and kind == 'fact' else
                 ([] if evidence is None else evidence), **kw)


class ContradictionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [proof()])

    def report(self, at=T):
        return project_contradictions(self.j, as_of=at)

    def test_fact_conflict_preserves_both(self):
        self.j.commit('one', [claim('a', 'up'), claim('b', 'down', source='other')])
        r = self.report()['disagreements'][0]
        self.assertEqual(r['category'], 'fact_conflict')
        self.assertEqual(r['resolution'], 'unresolved')
        self.assertEqual({c['id'] for b in r['alternatives'] for c in b['claims']}, {'a', 'b'})
        self.assertEqual({c['source'] for b in r['alternatives'] for c in b['claims']}, {'fixture', 'other'})

    def test_fact_hypothesis_disagreement(self):
        self.j.commit('one', [claim('a', 1), claim('b', 2, 'hypothesis')])
        self.assertEqual(self.report()['disagreements'][0]['category'], 'hypothesis_review')

    def test_two_hypotheses_remain_uncertain(self):
        self.j.commit('one', [claim('a', 1, 'hypothesis'), claim('b', 2, 'hypothesis')])
        self.assertEqual(self.report()['disagreements'][0]['category'], 'hypothesis_disagreement')

    def test_equal_values_no_disagreement(self):
        self.j.commit('one', [claim('a', 'up'), claim('b', 'up', 'hypothesis')])
        self.assertEqual(self.report()['disagreements'], [])

    def test_exact_coordinates_do_not_mix(self):
        self.j.commit('one', [claim('a', 1), claim('b', 2, scope='other'),
                              claim('c', 3, subject='other'), claim('d', 4, predicate='other')])
        self.assertEqual(self.report()['disagreements'], [])

    def test_boolean_integer_distinction(self):
        self.j.commit('one', [claim('a', True), claim('b', 1)])
        r = self.report()['disagreements'][0]
        self.assertEqual({type(b['value']) for b in r['alternatives']}, {bool, int})

    def test_revision_and_future_visibility(self):
        self.j.commit('one', [claim('a', 1), claim('b', 2)])
        self.j.commit('two', [claim('a2', 2, key='claim:a', version=2,
                                    supersedes='a', at=LATER)])
        self.assertEqual(len(self.report()['disagreements']), 1)
        self.assertEqual(self.report(LATER)['disagreements'], [])
        self.assertEqual(len(self.j.recover(as_of=LATER)['history']), 4)

    def test_expired_claim_no_fallback(self):
        self.j.commit('one', [claim('a', 1), claim('b', 2),
                              claim('a2', 3, key='claim:a', version=2,
                                    supersedes='a', expires=LATER)])
        r = self.report(LATER)
        self.assertEqual(r['disagreements'], [])
        self.assertEqual(r['excluded'], [{'id': 'a2', 'reason': 'expired'}])

    def test_transitive_proof_replacement(self):
        self.j.commit('one', [event('p2', 'derived', 'evidence', proof()['value'], evidence=['p1']),
                              claim('a', 1, evidence=['p2']), claim('b', 2, 'hypothesis')])
        r = self.report()['disagreements'][0]
        fact = next(c for b in r['alternatives'] for c in b['claims'] if c['id'] == 'a')
        self.assertEqual(fact['evidence_ids'], ['p1', 'p2'])
        self.j.commit('two', [event('p3', 'proof', 'evidence', proof()['value'], version=2,
                                    supersedes='p1')])
        r = self.report()
        self.assertEqual(r['disagreements'], [])
        self.assertEqual(r['excluded'], [{'id': 'a', 'reason': 'evidence_unavailable'}])

    def test_expired_proof_and_hypothesis_reference(self):
        self.j.commit('one', [event('p2', 'temporary', 'evidence', proof()['value'], expires=LATER),
                              claim('a', 1, evidence=['p2']),
                              claim('b', 2, 'hypothesis', evidence=['p2'])])
        self.assertEqual(len(self.report()['disagreements']), 1)
        r = self.report(LATER)
        self.assertEqual(r['disagreements'], [])
        self.assertEqual(r['excluded'], [{'id': i, 'reason': 'evidence_unavailable'} for i in ('a', 'b')])

    def test_deterministic_read_only_project_isolation(self):
        self.j.commit('one', [claim('a', 1), claim('b', 2)])
        before = self.j.recover(as_of=T)
        with Journal(self.root, 'B') as other:
            other.commit('base', [proof(), claim('a', 9)])
            self.assertEqual(project_contradictions(other, as_of=T)['disagreements'], [])
        self.assertEqual(self.report(), self.report())
        self.assertEqual(self.report()['project'], 'A')
        self.assertEqual(self.j.recover(as_of=T), before)

    def test_malformed_reserved_claim_fails_closed(self):
        self.j.commit('one', [event('legacy', 'free-text', 'hypothesis'), claim('a', 1)])
        self.assertEqual(self.report()['disagreements'], [])
        self.j.commit('two', [event('bad', 'claim:bad', 'hypothesis', {'value': 1})])
        with self.assertRaises(Conflict):
            self.report()
