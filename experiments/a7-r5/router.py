"""Host-selected read-only routes. Experimental; not an authorization boundary."""
from aco.journal import Journal
from aco.sdk import CognitiveSession
from aco.retrieval import RetrievalCaps
from abstention import canon, parse, check_report

CAPS = RetrievalCaps(keys=16, rows=128, row_bytes=65536,
                     input_bytes=1048576, output_bytes=1048576)


def route(root, project, as_of, keys, mode, *, candidate=None, resume_token=None):
    """Direct lookup, prepare structured restatement, or verify on the same pin.

    The trusted host chooses all arguments except candidate. No model is invoked.
    The resume token is a consistency check, not a credential.
    """
    try:
        if type(keys) is not list or not keys or len(keys) > 16 or any(
                type(k) is not str or not k.strip() for k in keys) or len(set(keys)) != len(keys):
            raise ValueError('invalid keys')
        if mode not in ('direct', 'prepare', 'verify'):
            raise ValueError('unsupported mode')
        if mode == 'verify':
            if type(resume_token) is not str or not resume_token or type(candidate) is not str or len(candidate.encode('utf-8')) > 65536:
                raise ValueError('invalid verification input')
        elif candidate is not None or resume_token is not None:
            raise ValueError('unexpected inputs')
        with Journal.open_readonly(root, project) as journal:
            session = CognitiveSession(journal, 'r8-host-route', as_of, expected_token=resume_token)
            report = parse(session.lookup(keys=keys, caps=CAPS))
            rows = check_report(report, project, as_of, keys)
            expected = {'results': [rows[k] for k in keys], 'action_authorized': False}
            if mode == 'verify':
                value = parse(candidate)
                if canon(value) != canon(expected):
                    raise ValueError('candidate mismatch')
            meta = session.describe()
            return {'status': 'prepared' if mode == 'prepare' else 'accepted',
                    'mode': mode, 'response': expected if mode != 'prepare' else None,
                    'context': expected if mode == 'prepare' else None,
                    'resume_token': meta['resume_token'], 'checkpoint': meta['checkpoint'],
                    'cursor': meta['cursor'], 'action_authorized': False}
    except Exception:
        return {'status': 'rejected', 'response': None, 'context': None,
                'action_authorized': False}
