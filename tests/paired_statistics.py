"""Descriptive paired statistics for the dependent longitudinal L17-B cases."""
from tests.cognitive_pairs import ARMS, score
from tests.evaluation_gate import freeze
from tests.long_pairs import CASES

STATUS = ('correct', 'correct_unknown', 'wrong_answer', 'wrong_reference',
          'abstained', 'invalid', 'missing')
SUCCESS = {'correct', 'correct_unknown'}
UNRESOLVED = {'invalid', 'missing'}
ERROR = {'wrong_answer', 'wrong_reference'}


def _summary(outcomes, keys, baseline):
    n = len(keys)
    pairs = [(outcomes[k, baseline], outcomes[k, 'aco']) for k in keys]
    table = {a: {b: 0 for b in STATUS} for a in STATUS}
    for a, b in pairs:
        table[a][b] += 1
    a_counts = {a: sum(table[a].values()) for a in STATUS}
    b_counts = {b: sum(table[a][b] for a in STATUS) for b in STATUS}
    a_ok, b_ok = (sum(counts[s] for s in SUCCESS) for counts in (a_counts, b_counts))
    a_unknown, b_unknown = (sum(counts[s] for s in UNRESOLVED) for counts in (a_counts, b_counts))
    a_errors, b_errors = (sum(counts[s] for s in ERROR) for counts in (a_counts, b_counts))
    # Operational success counts every scheduled attempt; unresolved is not a success.
    gain = b_ok - a_ok
    # Sensitivity bounds if every unresolved answer could instead be success or failure.
    low, high = gain - a_unknown, gain + b_unknown
    complete = [(a, b) for a, b in pairs if a not in UNRESOLVED and b not in UNRESOLVED]
    return dict(total=n, transition_counts=table, baseline_counts=a_counts, aco_counts=b_counts,
                comparable=len(complete), unresolved_pairs=n-len(complete),
                baseline_success=a_ok/n, aco_success=b_ok/n, success_difference=gain/n,
                success_difference_bounds=[low/n, high/n],
                improved=sum(a not in SUCCESS and b in SUCCESS for a, b in complete),
                regressed=sum(a in SUCCESS and b not in SUCCESS for a, b in complete),
                baseline_errors=a_errors, aco_errors=b_errors)


def report(prompts, manifest, responses, *, frozen_sha, provenance):
    """No p-values or confidence intervals: snapshots share one synthetic project."""
    if freeze(prompts, manifest, cases=CASES) != frozen_sha:
        raise ValueError('experiment changed after freezing')
    if provenance not in ('fixture', 'local_model'):
        raise ValueError('explicit provenance required')
    if set(responses) - {m['trial'] for m in manifest}:
        raise ValueError('unknown response trial')
    outcomes = {(m['case'], m['arm']): score(m, responses.get(m['trial'])) for m in manifest}
    keys = [c.key for c in CASES]
    def compare(group):
        return {arm: _summary(outcomes, group, arm) for arm in ARMS if arm != 'aco'}
    return dict(schema='aco-longitudinal-descriptive-v1', frozen_sha=frozen_sha,
                provenance=provenance, independent_projects=1, scheduled_trials=len(manifest),
                inference_permitted=False, actual_model_qualified=False,
                overall=compare(keys), by_snapshot={str(n): compare([k for k in keys if k.startswith(f'{n}:')])
                                                    for n in (1, 2, 3)})
