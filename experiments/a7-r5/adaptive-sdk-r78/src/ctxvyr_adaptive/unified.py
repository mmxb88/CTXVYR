"""R77 experimental in-process read-only orchestration; trusted host only."""
import copy
import json
from functools import lru_cache
from .atomic import checked, execute
from .planner import plan
from .supervisor import BudgetExceeded


def feasible_intervals(n, cap, calls):
    if any(type(x) is not int or x < 1 for x in (n, cap, calls)) or n > 16 or cap > 4:
        raise ValueError('invalid scope or caps')
    @lru_cache(None)
    def visit(a, left):
        if a == n:
            return True, frozenset()
        if not left:
            return False, frozenset()
        edges = set()
        for b in range(a + 1, min(a + cap, n) + 1):
            ok, tail = visit(b, left - 1)
            if ok:
                edges.add((a, b))
                edges.update(tail)
        return bool(edges), frozenset(edges)
    return sorted(visit(0, min(calls, n))[1])


def retrieve(client, as_of, keys, budget, *, measure, generate, check):
    """measure(context) -> (prompt tokens, reserve); generate(context, reserve) -> dict.

    Trusted callbacks must measure the same prompt they generate, honor the
    reserve, and use a shared resource supervisor. No handles leave this host.
    """
    def denied(reason):
        return dict(status='unavailable', response=None, action_authorized=False, reason=reason)
    def canon(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    try:
        keys = tuple(keys)
        if not 1 <= len(keys) <= 16 or any(type(k) is not str or not k for k in keys) or len(set(keys)) != len(keys):
            return denied('scope')
        intervals = feasible_intervals(len(keys), budget.max_group, budget.max_calls)
        if not intervals:
            return denied('plan')
        check()
        full, prepared = client.prepare(as_of, list(keys))
        if full is None or prepared['status'] != 'prepared':
            return denied('prepare')
        context = checked(prepared['context'], keys)
        costs, slices = {}, {}
        for a, b in intervals:
            check()
            sub = dict(results=copy.deepcopy(context['results'][a:b]), action_authorized=False)
            costs[a,b] = measure(copy.deepcopy(sub))
            slices[tuple(keys[a:b])] = sub
        check()
        chosen = plan(keys, costs, budget)
        if chosen is None:
            return denied('plan')
        reserves = {tuple(g['keys']):g['output_reserve'] for g in chosen['groups']}
        handles = {}
        def invoke(i, group):
            handle, current = client.prepare(as_of, list(group))
            if handle is None or current['status'] != 'prepared' or current['context'] != slices[group]:
                raise ValueError('context changed')
            handles[i] = handle
            return generate(copy.deepcopy(slices[group]), reserves[group])
        def verify_group(i, group, candidate):
            return client.verify(handles[i], canon(candidate))['status'] == 'accepted'
        def verify_full(candidate):
            return client.verify(full, canon(candidate))['status'] == 'accepted'
        return execute(keys, [g['keys'] for g in chosen['groups']], invoke=invoke,
                       verify_group=verify_group, verify_full=verify_full, check=check)
    except BudgetExceeded:
        return denied('budget')
    except Exception:
        return denied('execution')
