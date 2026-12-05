"""R73 experimental reservation planner; not a runtime resource guard."""
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Budget:
    context: int
    total_tokens: int
    max_calls: int
    max_group: int = 4
    margin: int = 8


def plan(keys, costs, budget):
    """Costs map (start, stop) to (measured prompt tokens, output reserve).

    Minimize reserved tokens, then calls; preserve contiguous requested scope.
    None means no admitted plan, not an inferred answer. No retries implicit.
    """
    if not 1 <= len(keys) <= 16 or any(type(k) is not str or not k for k in keys) or len(set(keys)) != len(keys):
        raise ValueError('invalid requested scope')
    for v in (budget.context, budget.total_tokens, budget.max_calls, budget.max_group, budget.margin):
        if type(v) is not int or v <= 0:
            raise ValueError('invalid budget')
    if budget.max_group > 16:
        raise ValueError('invalid group cap')
    for (a, b), pair in costs.items():
        if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(keys):
            raise ValueError('invalid interval')
        if len(pair) != 2 or any(type(x) is not int or x <= 0 for x in pair):
            raise ValueError('invalid measured cost')

    @lru_cache(None)
    def best(start, calls):
        if start == len(keys):
            return (0, ())
        if calls == 0:
            return None
        options = []
        for stop in range(start + 1, min(len(keys), start + budget.max_group) + 1):
            pair = costs.get((start, stop))
            if pair is None:
                continue
            reserved = sum(pair) + budget.margin
            if reserved > budget.context:
                continue
            tail = best(stop, calls - 1)
            if tail is not None:
                options.append((reserved + tail[0], ((start, stop),) + tail[1]))
        return min(options, key=lambda x: (x[0], len(x[1]), x[1])) if options else None

    result = best(0, budget.max_calls)
    if result is None or result[0] > budget.total_tokens:
        return None
    total, intervals = result
    return dict(reserved_tokens=total, calls=len(intervals), groups=[
        dict(keys=list(keys[a:b]), prompt_tokens=costs[a,b][0],
             output_reserve=costs[a,b][1], margin=budget.margin) for a,b in intervals])
