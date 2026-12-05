"""R71: strict requested-key validation, no output repair."""
def validate_scope(candidate, keys):
    rows = candidate['results']
    actual = [r['key'] for r in rows]
    if len(actual) != len(keys) or len(set(actual)) != len(actual) or actual != list(keys):
        raise ValueError('requested keys must appear exactly once in requested order')
    if candidate['action_authorized'] is not False:
        raise ValueError('authorization must be false')
    return candidate
