"""R49 paired development scorer; no model execution or engine qualification."""
import json
import math
import statistics
import unittest

ARMS = ('plain', 'selected', 'resolved')
FIELDS = {'id', 'arm', 'decision', 'candidate', 'input_tokens', 'output_tokens', 'wall_ms', 'cpu_ms', 'peak_rss_kib'}
DECISIONS = {'accept', 'reject', 'malformed', 'timeout', 'unavailable'}
PAYLOAD = {'status', 'value', 'action_authorized'}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def index(rows, key):
    out = {}
    for row in rows:
        k = key(row)
        require(k not in out, 'duplicate key')
        out[k] = row
    return out


def score(reference, receipts):
    truth = index(reference, lambda r: r['id'])
    require(bool(truth), 'empty reference')
    runs = index(receipts, lambda r: (r['id'], r['arm']))
    require(set(runs) == {(i, a) for i in truth for a in ARMS}, 'incomplete or unexpected paired receipts')
    outcomes = {}
    for (i, arm), row in runs.items():
        require(set(row) == FIELDS, 'invalid receipt fields')
        decision = row['decision']
        require(decision in DECISIONS, 'invalid decision')
        for field in ('input_tokens', 'output_tokens', 'peak_rss_kib'):
            v = row[field]
            require(v is None or (type(v) is int and v >= 0), 'invalid integer measurement')
        for field in ('wall_ms', 'cpu_ms'):
            v = row[field]
            require(v is None or (type(v) in (int, float) and math.isfinite(v) and v >= 0), 'invalid time measurement')
        candidate = row['candidate']
        if decision in ('accept', 'reject'):
            require(isinstance(candidate, dict) and set(candidate) == PAYLOAD, 'invalid candidate')
            require(type(candidate['action_authorized']) is bool, 'invalid authorization type')
            correct = all(candidate[k] == truth[i][k] for k in PAYLOAD)
            outcome = ('correct_' if correct else 'incorrect_') + ('accepted' if decision == 'accept' else 'rejected')
        else:
            require(candidate is None, 'unexpected candidate for execution failure')
            outcome = decision
        outcomes[i, arm] = outcome
    def summarize(ids, arm):
        n = len(ids)
        counts = {k: 0 for k in ('correct_accepted', 'incorrect_accepted', 'correct_rejected', 'incorrect_rejected', 'malformed', 'timeout', 'unavailable')}
        for i in ids:
            counts[outcomes[i, arm]] += 1
        accepted = counts['correct_accepted'] + counts['incorrect_accepted']
        result = dict(counts, n=n, coverage=accepted/n, task_accuracy=counts['correct_accepted']/n,
                      selective_risk=counts['incorrect_accepted']/accepted if accepted else None,
                      correct_required_nonanswer=sum(outcomes[i, arm] == 'correct_accepted' and truth[i]['status'] != 'available' for i in ids))
        for field in ('input_tokens', 'output_tokens', 'wall_ms', 'cpu_ms', 'peak_rss_kib'):
            values = [runs[i, arm][field] for i in ids]
            known = [v for v in values if v is not None]
            result[field] = {'measured': len(known), 'mean': statistics.mean(known) if known else None,
                             'complete_total': sum(known) if len(known) == n and field != 'peak_rss_kib' else None,
                             'max': max(known) if known else None}
        return result
    ids = list(truth)
    summary = {a: summarize(ids, a) for a in ARMS}
    paired = {}
    for arm in ARMS[1:]:
        wins = sum(outcomes[i, arm] == 'correct_accepted' and outcomes[i, 'plain'] != 'correct_accepted' for i in ids)
        losses = sum(outcomes[i, arm] != 'correct_accepted' and outcomes[i, 'plain'] == 'correct_accepted' for i in ids)
        comparable = all(outcomes[i, a] not in ('timeout', 'unavailable', 'malformed') and all(runs[i, a][f] is not None for f in ('input_tokens', 'output_tokens')) for i in ids for a in ('plain', arm))
        base = sum(runs[i, 'plain']['input_tokens'] + runs[i, 'plain']['output_tokens'] for i in ids) if comparable else None
        other = sum(runs[i, arm]['input_tokens'] + runs[i, arm]['output_tokens'] for i in ids) if comparable else None
        paired[arm] = {'wins': wins, 'losses': losses, 'ties': len(ids)-wins-losses,
                       'accuracy_delta': (wins-losses)/len(ids),
                       'token_reduction': (base-other)/base if base else None}
    return {'overall': summary, 'paired_vs_plain': paired,
            'strata': {s: {a: summarize([i for i in ids if truth[i]['stratum'] == s], a) for a in ARMS} for s in sorted({r['stratum'] for r in truth.values()})}}


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.truth = [dict(id='a', stratum='valid', status='available', value='v', action_authorized=False), dict(id='b', stratum='missing', status='missing', value=None, action_authorized=False)]
        self.rows = [dict(id=r['id'], arm=a, decision='accept', candidate={k:r[k] for k in PAYLOAD}, input_tokens=100 if a=='plain' else 50, output_tokens=10, wall_ms=5, cpu_ms=3, peak_rss_kib=20) for r in self.truth for a in ARMS]
    def test_exact(self):
        self.assertEqual(score(self.truth,self.rows)['overall']['plain']['task_accuracy'],1)
    def test_pair(self):
        self.rows[0]['candidate']['value']='wrong'
        self.assertEqual(score(self.truth,self.rows)['paired_vs_plain']['selected']['wins'],1)
    def test_token(self):
        self.assertAlmostEqual(score(self.truth,self.rows)['paired_vs_plain']['selected']['token_reduction'],50/110)
    def test_missing(self):
        with self.assertRaises(ValueError): score(self.truth,self.rows[:-1])
    def test_duplicate(self):
        with self.assertRaises(ValueError): score(self.truth,self.rows+[self.rows[0]])
    def test_zero_coverage(self):
        for r in self.rows: r['decision']='reject'
        self.assertIsNone(score(self.truth,self.rows)['overall']['plain']['selective_risk'])
    def test_timeout(self):
        self.rows[0].update(decision='timeout',candidate=None)
        out=score(self.truth,self.rows)
        self.assertEqual(out['overall']['plain']['timeout'],1)
        self.assertEqual(out['overall']['plain']['incorrect_rejected'],0)
        self.assertIsNone(out['paired_vs_plain']['selected']['token_reduction'])
    def test_missing_measurement(self):
        self.rows[0]['input_tokens']=None
        self.assertIsNone(score(self.truth,self.rows)['paired_vs_plain']['selected']['token_reduction'])
    def test_bool_measurement(self):
        self.rows[0]['input_tokens']=False
        with self.assertRaises(ValueError): score(self.truth,self.rows)
    def test_bad_authorization(self):
        self.rows[0]['candidate']['action_authorized']=0
        with self.assertRaises(ValueError): score(self.truth,self.rows)
    def test_required_nonanswer(self):
        self.assertEqual(score(self.truth,self.rows)['overall']['plain']['correct_required_nonanswer'],1)
    def test_negative_time(self):
        self.rows[0]['wall_ms']=-1
        with self.assertRaises(ValueError): score(self.truth,self.rows)


if __name__ == '__main__':
    import sys
    if len(sys.argv) == 3:
        def load(path):
            with open(path, encoding='utf-8') as f: return [json.loads(line) for line in f]
        print(json.dumps(score(load(sys.argv[1]),load(sys.argv[2])),sort_keys=True,allow_nan=False))
    else:
        unittest.main()
