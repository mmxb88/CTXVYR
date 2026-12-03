"""L17-A: frozen paired trial admission and conservative result accounting."""
from aco.journal import canonical, digest
from tests.cognitive_pairs import ARMS, CASES, score
import json


def freeze(prompts, manifest, *, cases=CASES):
    expected = {c.key: (c.expected, list(c.refs)) for c in cases}
    if not expected or len(expected) != len(cases):
        raise ValueError('empty or duplicate case keys')
    if len(prompts) != len(expected)*len(ARMS) or len(manifest) != len(prompts):
        raise ValueError('incomplete paired experiment')
    lookup = {p['trial']: p for p in prompts}
    if len(lookup) != len(prompts):
        raise ValueError('duplicate prompt')
    seen, ids = set(), set()
    for m in manifest:
        case, arm, ident = m['case'], m['arm'], m['trial']
        if (case not in expected or arm not in ARMS or (case, arm) in seen
                or ident in ids or ident not in lookup
                or (m['expected'], m['refs']) != expected[case]):
            raise ValueError('invalid paired oracle')
        p = lookup[ident]
        rid = json.loads(p['messages'][1]['content'])['request_id']
        if rid != m['request_id'] or ident != digest(['aco-paired-v1', case, arm, rid]):
            raise ValueError('trial binding mismatch')
        seen.add((case, arm)); ids.add(ident)
    return digest(dict(prompts=sorted(prompts,key=lambda x:x['trial']),
                       manifest=sorted(manifest,key=lambda x:x['trial'])))


def compare(prompts, manifest, responses, *, frozen_sha, provenance, cases=CASES):
    if freeze(prompts, manifest, cases=cases) != frozen_sha:
        raise ValueError('experiment changed after freezing')
    if set(responses) - {m['trial'] for m in manifest}:
        raise ValueError('unknown response trial')
    if provenance not in ('fixture','local_model'):
        raise ValueError('explicit provenance required')
    outcomes = {(m['case'],m['arm']): score(m,responses.get(m['trial'])) for m in manifest}
    valid = {'correct','correct_unknown','wrong_answer','wrong_reference','abstained'}
    success = {'correct','correct_unknown'}
    wrong = {'wrong_answer','wrong_reference'}
    comparisons = {}
    for baseline in ('history','current'):
        pairs = [(outcomes[c.key,baseline],outcomes[c.key,'aco']) for c in cases]
        eligible = [(a,b) for a,b in pairs if a in valid and b in valid]
        a_errors = sum(a in wrong for a,b in eligible)
        b_errors = sum(b in wrong for a,b in eligible)
        comparisons[baseline] = dict(total=len(pairs), comparable=len(eligible),
            missing_or_invalid=len(pairs)-len(eligible),
            baseline_errors=a_errors, aco_errors=b_errors,
            improved=sum(a not in success and b in success for a,b in eligible),
            regressed=sum(a in success and b not in success for a,b in eligible),
            baseline_abstained=sum(a=='abstained' for a,b in eligible),
            aco_abstained=sum(b=='abstained' for a,b in eligible),
            error_reduction=(a_errors-b_errors)/a_errors if
                provenance=='local_model' and len(eligible)==len(pairs) and a_errors else None)
    return dict(provenance=provenance, frozen_sha=frozen_sha, comparisons=comparisons,
                actual_model_qualified=False)
