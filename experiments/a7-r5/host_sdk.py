"""Experimental in-process SDK adapter. Host owns request handles; not authentication."""
from dataclasses import dataclass, field
from pathlib import Path
from router import route


@dataclass(frozen=True)
class PreparedRequest:
    root: Path = field(repr=False)
    project: str
    as_of: str
    keys: tuple[str, ...]
    resume_token: str = field(repr=False)


class ReadOnlyClient:
    """Explicit routes; never calls a model, writes a journal, or authorizes actions."""
    def __init__(self, root, project):
        self._root = Path(root).resolve(strict=True)
        if not self._root.is_dir() or type(project) is not str or not project.strip():
            raise ValueError('invalid trusted source')
        self._project = project

    def direct(self, as_of, keys):
        return route(self._root, self._project, as_of, keys, 'direct')

    def prepare(self, as_of, keys):
        # Copy the request scope before the model sees any context.
        if type(keys) is not list:
            return None, {'status': 'rejected', 'response': None, 'context': None,
                          'action_authorized': False}
        scope = tuple(keys)
        result = route(self._root, self._project, as_of, list(scope), 'prepare')
        if result['status'] != 'prepared':
            return None, result
        handle = PreparedRequest(self._root, self._project, as_of, scope,
                                 result['resume_token'])
        # Only context goes to the model; the handle stays in the trusted host.
        return handle, {'status': 'prepared', 'context': result['context'],
                        'action_authorized': False}

    def verify(self, handle, candidate):
        if (type(handle) is not PreparedRequest or handle.root != self._root
                or handle.project != self._project):
            return {'status': 'rejected', 'response': None, 'context': None,
                    'action_authorized': False}
        return route(self._root, self._project, handle.as_of, list(handle.keys),
                     'verify', candidate=candidate, resume_token=handle.resume_token)
