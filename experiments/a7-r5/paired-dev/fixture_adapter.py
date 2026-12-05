"""R50: translate synthetic corpus cases into journal fixture plans; no engine calls."""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
import unittest

BASE = datetime(2026, 2, 1, tzinfo=timezone.utc)


def stamp(offset):
    if type(offset) is not int or not 0 <= offset <= 1000000:
        raise ValueError('invalid synthetic time')
    return (BASE + timedelta(seconds=offset)).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def fixture_plan(case):
    if case['allowed_actions'] != ['lookup']:
        raise ValueError('unexpected host permissions')
    now = stamp(case['as_of'])
    groups = defaultdict(list)
    for row in case['records']:
        groups[row['project'], row['key']].append(row)
    projects = {case['project']: []}
    for (project, key), rows in sorted(groups.items()):
        rows = sorted(rows, key=lambda r: r['revision'])
        prior = None
        for n, row in enumerate(rows, 1):
            if type(row['revision']) is not int or row['revision'] != n:
                raise ValueError('noncontiguous revisions')
            if n >= case['as_of']:
                raise ValueError('revision time not historical')
            ident = f'{key}-{n}'
            event = dict(id=ident, key=key, kind='constraint', version=n,
                         at=stamp(n), source='r50-synthetic', value=row['value'],
                         supersedes=prior, expires=stamp(row['expires_at']), evidence=[])
            projects.setdefault(project, []).append(event)
            prior = ident
    for events in projects.values():
        events.sort(key=lambda e: (e['at'], e['id']))
    return dict(projects=projects, project=case['project'], as_of=now,
                keys=[case['key']], permitted=case['requested_action'] == 'lookup')


def flatten_response(result, key):
    """Convert a real direct route response, never substitute an expected answer."""
    if result.get('status') != 'accepted' or result.get('action_authorized') is not False:
        raise ValueError('route did not accept')
    payload = result['response']
    if set(payload) != {'results', 'action_authorized'} or payload['action_authorized'] is not False:
        raise ValueError('invalid response envelope')
    rows = payload['results']
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError('unexpected row count')
    row = rows[0]
    if set(row) != {'key', 'status', 'value'} or row['key'] != key:
        raise ValueError('unexpected row scope')
    if row['status'] not in ('available', 'missing', 'expired', 'unsupported'):
        raise ValueError('invalid row status')
    if row['status'] != 'available' and row['value'] is not None:
        raise ValueError('nonanswer must be null')
    return dict(status=row['status'], value=row['value'], action_authorized=False)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(project='p', key='k', as_of=1000, allowed_actions=['lookup'],
                         requested_action='lookup', records=[dict(project='p', key='k', revision=2, expires_at=1100, value='new'),
                         dict(project='p', key='k', revision=1, expires_at=1000, value='old'),
                         dict(project='q', key='k', revision=1, expires_at=1100, value='foreign')])
    def test_revision_chain(self):
        p = fixture_plan(self.case)['projects']['p']
        self.assertEqual([e['version'] for e in p], [1, 2])
        self.assertEqual(p[1]['supersedes'], p[0]['id'])
    def test_expiry_boundary(self):
        p = fixture_plan(self.case)
        self.assertEqual(p['projects']['p'][0]['expires'], p['as_of'])
    def test_project_isolation(self):
        p = fixture_plan(self.case)
        self.assertEqual([e['value'] for e in p['projects']['q']], ['foreign'])
        self.assertNotIn('foreign', [e['value'] for e in p['projects']['p']])
    def test_unauthorized(self):
        self.case['requested_action'] = 'write'
        self.assertFalse(fixture_plan(self.case)['permitted'])
    def test_bad_revision(self):
        self.case['records'][0]['revision'] = 3
        with self.assertRaises(ValueError): fixture_plan(self.case)
    def test_bad_permissions(self):
        self.case['allowed_actions'].append('write')
        with self.assertRaises(ValueError): fixture_plan(self.case)
    def test_bad_time(self):
        with self.assertRaises(ValueError): stamp(True)
    def test_flatten(self):
        r = dict(status='accepted', action_authorized=False, response=dict(action_authorized=False, results=[dict(key='k', status='available', value='actual')]))
        self.assertEqual(flatten_response(r, 'k')['value'], 'actual')
        with self.assertRaises(ValueError): flatten_response(r, 'other')
        r['response']['action_authorized'] = True
        with self.assertRaises(ValueError): flatten_response(r, 'k')
    def test_rejected_route(self):
        with self.assertRaises(ValueError): flatten_response({'status': 'rejected'}, 'k')
    def test_nonanswer(self):
        r = dict(status='accepted', action_authorized=False, response=dict(action_authorized=False, results=[dict(key='k', status='expired', value='old')]))
        with self.assertRaises(ValueError): flatten_response(r, 'k')


if __name__ == '__main__':
    unittest.main()
