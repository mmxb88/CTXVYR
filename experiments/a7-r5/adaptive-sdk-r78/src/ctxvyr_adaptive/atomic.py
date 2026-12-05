"""R75 experimental atomic restitution for trusted, sequential callbacks."""
import copy
from .supervisor import BudgetExceeded
from .scope_check import validate_scope


def checked(candidate, keys):
    if type(candidate) is not dict or set(candidate) != {'results', 'action_authorized'} or type(candidate['results']) is not list:
        raise ValueError('invalid envelope')
    for r in candidate['results']:
        if type(r) is not dict or set(r) != {'key', 'status', 'value'} or type(r['key']) is not str:
            raise ValueError('invalid row')
        if r['status'] not in ('available', 'missing', 'expired', 'unsupported'):
            raise ValueError('invalid status')
        if (type(r['value']) is not str if r['status'] == 'available' else r['value'] is not None):
            raise ValueError('invalid value')
    return validate_scope(candidate, keys)


def execute(keys, groups, *, invoke, verify_group, verify_full, check):
    """Only publish one verified complete response; diagnostics stay with host."""
    def unavailable(reason):
        return dict(status='unavailable', response=None, action_authorized=False, reason=reason)
    try:
        keys = tuple(keys)
        groups = tuple(tuple(g) for g in groups)
        if not 1 <= len(keys) <= 16 or any(type(k) is not str or not k for k in keys) or len(set(keys)) != len(keys) or not groups or any(not 1 <= len(g) <= 4 for g in groups) or tuple(k for g in groups for k in g) != keys:
            return unavailable('scope')
        rows = []
        for index, group in enumerate(groups):
            check()
            candidate = copy.deepcopy(checked(invoke(index, group), group))
            check()
            if verify_group(index, group, copy.deepcopy(candidate)) is not True:
                return unavailable('group_verification')
            check()
            rows.extend(candidate['results'])
        complete = checked(dict(results=rows, action_authorized=False), keys)
        check()
        if verify_full(copy.deepcopy(complete)) is not True:
            return unavailable('full_verification')
        check()
        return dict(status='accepted', response=complete, action_authorized=False)
    except BudgetExceeded:
        return unavailable('budget')
    except Exception:
        return unavailable('execution')
