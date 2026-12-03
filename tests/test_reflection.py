import tempfile
import unittest

from aco.journal import Conflict, Journal
from aco.reflection import plan_reflection
from tests.test_journal import T, LATER, event, proof
from tests.test_contradictions import claim


def receipt(item, ident='r1', **kw):
    return event(ident, item['review_key'], 'decision',
                 {'coordinate': item['coordinate'], 'basis': item['basis'],
                  'outcome': 'inconclusive'}, **kw)


class ReflectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.j = Journal(self.root, 'A')
        self.addCleanup(self.j.close)
        self.j.commit('base', [proof(), claim('a', 1), claim('b', 2)])

    def plan(self, at=T, attempts=2, proposals=3):
        return plan_reflection(self.j, as_of=at,
                               max_attempts_per_issue=attempts,
                               max_proposals=proposals)

    def record(self):
        item = self.plan()['items'][0]
        self.j.commit('receipt', [receipt(item)])
        return item

    def revise(self):
        self.j.commit('rev', [claim('b2', 3, key='claim:b', version=2,
                                    supersedes='b', at=LATER)])

    def test_first_proposal_not_authority(self):
        r = self.plan()
        self.assertEqual(r['proposals'], 1)
        self.assertFalse(r['action_authorized'])
        self.assertEqual(r['items'][0]['status'], 'review_proposed')
        self.assertEqual(r['items'][0]['resolution'], 'unresolved')
        self.assertEqual(r['items'][0]['attempts_recorded'], 0)

    def test_repeat_requires_new_basis(self):
        old = self.record()
        r = self.plan()['items'][0]
        self.assertEqual(r['basis'], old['basis'])
        self.assertEqual(r['status'], 'await_new_basis')
        self.assertEqual(r['attempts_remaining'], 1)

    def test_unrelated_checkpoint_and_time_do_not_reset_basis(self):
        old = self.record()
        self.j.commit('unrelated', [event('h', 'notes', at=LATER)])
        r = self.plan(LATER)['items'][0]
        self.assertEqual(r['basis'], old['basis'])
        self.assertEqual(r['status'], 'await_new_basis')

    def test_changed_revision_allows_new_review(self):
        old = self.record()
        self.revise()
        r = self.plan(LATER)['items'][0]
        self.assertNotEqual(r['basis'], old['basis'])
        self.assertEqual(r['status'], 'review_proposed')
        self.assertEqual(r['attempts_recorded'], 1)

    def test_attempt_limit_survives_changed_revision(self):
        self.record()
        self.revise()
        r = self.plan(LATER, attempts=1)['items'][0]
        self.assertEqual(r['status'], 'attempt_limit_reached')
        self.assertEqual(r['attempts_remaining'], 0)

    def test_second_receipt_consumes_remaining_attempt(self):
        self.record()
        self.revise()
        item = self.plan(LATER)['items'][0]
        self.j.commit('receipt2', [receipt(item, 'r2', at=LATER)])
        r = self.plan(LATER)['items'][0]
        self.assertEqual(r['attempts_recorded'], 2)
        self.assertEqual(r['status'], 'attempt_limit_reached')

    def test_receipt_is_idempotent(self):
        item = self.record()
        self.j.commit('receipt', [receipt(item)])
        self.j.commit('same-event', [receipt(item)])
        self.assertEqual(self.plan()['items'][0]['attempts_recorded'], 1)

    def test_priority_and_zero_proposals(self):
        self.j.commit('more', [claim('c', 1, 'hypothesis', scope='a'),
                               claim('d', 2, 'hypothesis', scope='a')])
        r = self.plan(proposals=1)
        self.assertEqual([i['status'] for i in r['items']],
                         ['review_proposed', 'deferred'])
        self.assertEqual(r['items'][0]['category'], 'fact_conflict')
        self.assertEqual(self.plan(proposals=0)['proposals'], 0)
        self.assertTrue(all(i['status'] == 'deferred'
                            for i in self.plan(proposals=0)['items']))

    def test_disappearance_is_not_resolution(self):
        self.record()
        self.j.commit('aligned', [claim('b2', 1, key='claim:b', version=2,
                                        supersedes='b', at=LATER)])
        r = self.plan(LATER)
        self.assertEqual(r['items'], [])
        self.assertFalse(r['action_authorized'])
        self.assertEqual(len([e for e in self.j.recover(as_of=LATER)['history']
                              if e['key'].startswith('review:')]), 1)

    def test_exclusions_retained(self):
        self.j.commit('replacement', [event('p2', 'proof', 'evidence', proof()['value'],
                                            version=2, supersedes='p1', at=LATER)])
        r = self.plan(LATER)
        self.assertEqual(r['items'], [])
        self.assertEqual(r['excluded'], [{'id': i, 'reason': 'evidence_unavailable'}
                                         for i in ('a', 'b')])

    def test_future_receipt_not_counted(self):
        item = self.plan()['items'][0]
        self.j.commit('future', [receipt(item, at=LATER)])
        self.assertEqual(self.plan()['items'][0]['attempts_recorded'], 0)
        self.assertEqual(self.plan(LATER)['items'][0]['status'], 'await_new_basis')

    def test_bad_receipt_and_revision_fail_closed(self):
        item = self.record()
        self.j.commit('bad', [receipt(item, 'r2', version=2, supersedes='r1')])
        with self.assertRaises(Conflict):
            self.plan()

    def test_determinism_single_snapshot_and_isolation(self):
        self.record()
        before = self.j.recover(as_of=T)
        class Once:
            calls = 0
            def recover(inner, *, as_of):
                inner.calls += 1
                if inner.calls != 1:
                    raise AssertionError('multiple snapshot reads')
                return self.j.recover(as_of=as_of)
        once = Once()
        self.assertEqual(plan_reflection(once, as_of=T, max_attempts_per_issue=2,
                                         max_proposals=3), self.plan())
        self.assertEqual(once.calls, 1)
        with Journal(self.root, 'B') as b:
            b.commit('base', [proof(), claim('a', 1), claim('b', 2)])
            other = plan_reflection(b, as_of=T, max_attempts_per_issue=2,
                                    max_proposals=3)
            self.assertEqual(other['items'][0]['attempts_recorded'], 0)
        self.assertEqual(self.j.recover(as_of=T), before)

    def test_invalid_limits(self):
        for a, p in [(0, 1), (True, 1), (1, -1), (1, False), (1.5, 1)]:
            with self.subTest(a=a, p=p), self.assertRaises(ValueError):
                self.plan(attempts=a, proposals=p)
