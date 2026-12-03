"""Opt-in advisory quarantine of structured claims, not a retrieval filter."""
import json

from .bounded import LimitExceeded
from .claim_support import SupportCaps, audit_claim_support
from .graph_checks import checkpoint
from .journal import Conflict, canonical
from .sdk import CognitiveSession
from .source_trust import TrustPolicy, audit_source_trust


def audit_quarantine(session, *, policy, attestations, review_at, caps):
    """Combine fresh direct-support and source audits on the same source pin.

    No caller-supplied reports, no mutation and no authorization. Transitive
    authentication is not established here; candidates require further review.
    Each child audit has its own caps; output and join visits are bounded too.
    """
    if (type(session) is not CognitiveSession or type(policy) is not TrustPolicy
            or type(caps) is not SupportCaps):
        raise ValueError('explicit session, policy and caps required')
    pin = session.describe()
    support = json.loads(audit_claim_support(session, caps=caps))
    trust = json.loads(audit_source_trust(session, policy=policy,
        attestations=attestations, review_at=review_at, caps=caps))
    for report, schema in ((support, 'aco-claim-support-v1'),
                           (trust, 'aco-source-trust-v1')):
        if (report.get('schema') != schema or any(report.get(k) != pin[k]
                for k in ('project', 'checkpoint', 'cursor', 'as_of', 'resume_token'))
                or any(report.get(k) is not False for k in ('truth_verified',
                       'action_authorized', 'journal_write_authorized'))):
            raise Conflict('quarantine child report mismatch')
    if trust.get('policy_revision') != policy.revision or trust.get('review_at') != review_at:
        raise Conflict('quarantine policy mismatch')
    remaining = caps.visits

    def tick():
        nonlocal remaining
        if remaining == 0:
            raise LimitExceeded('quarantine join visit budget exceeded')
        remaining -= 1
        checkpoint()

    sources = {}
    for proof in trust['evidence']:
        tick()
        if proof['id'] in sources:
            raise Conflict('duplicate evidence status')
        sources[proof['id']] = proof['status']
    claims, seen = [], set()
    for claim in support['claims']:
        tick()
        if claim['id'] in seen:
            raise Conflict('duplicate claim status')
        seen.add(claim['id'])
        reasons = []
        if claim['status'] != 'exact_declaration' or not claim['matching_ids']:
            reasons.append('support:' + claim['status'])
        if claim['kind'] != 'fact':
            reasons.append('not_fact')
        untrusted = []
        for ident in claim['matching_ids'] + claim['contrary_ids'] + claim['other_ids']:
            tick()
            status = sources.get(ident, 'unavailable')
            if status != 'authenticated':
                untrusted.append(dict(id=ident, status=status))
        if untrusted:
            reasons.append('direct_source_not_authenticated')
        claims.append(dict(id=claim['id'], kind=claim['kind'],
            disposition='quarantined' if reasons else 'direct_review_candidate',
            reasons=reasons, untrusted_direct=untrusted, truth_verified=False))
    payload = canonical(dict(schema='aco-claim-quarantine-v1',
        **{k: pin[k] for k in ('project', 'checkpoint', 'cursor', 'as_of', 'resume_token')},
        policy_revision=policy.revision, review_at=review_at, claims=claims,
        transitive_authentication_verified=False, retrieval_filtered=False,
        truth_verified=False, action_authorized=False,
        journal_write_authorized=False)).encode('ascii')
    if len(payload) > caps.output_bytes:
        raise LimitExceeded('quarantine output budget exceeded')
    session.describe()
    return payload
