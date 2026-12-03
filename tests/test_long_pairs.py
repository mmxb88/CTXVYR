import copy
import json
from pathlib import Path
import tempfile
import unittest
from aco.journal import canonical
from tests.long_pairs import CASES, build
from tests.evaluation_gate import freeze, compare


class LongPairsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as root:
            cls.prompts,cls.manifest,cls.cursors=build(Path(root))
        cls.pin=freeze(cls.prompts,cls.manifest,cases=CASES)
        cls.by_id={p['trial']:p for p in cls.prompts}

    def context(self,m):
        return json.loads(self.by_id[m['trial']]['messages'][1]['content'])['context']

    def test_matrix_and_long_history(self):
        self.assertEqual(len(self.prompts),72)
        self.assertEqual(self.cursors,[265,527,789])
        for m in self.manifest:
            c=self.context(m); stage=int(m['case'].split(':')[0])
            self.assertEqual(c['cursor'],self.cursors[stage-1])
            if m['arm']=='history': self.assertEqual(len(c['entries']),c['cursor'])

    def test_expected_entries_and_proof_closure(self):
        for m in self.manifest:
            if m['arm']!='aco': continue
            c=self.context(m); entries=c['immediate']+c['working']+c['retrieved']
            ids={e['id'] for e in entries}
            self.assertTrue(set(m['refs'])<=ids,m)
            if m['expected']!='UNKNOWN':
                e=next(e for e in entries if e['id']==m['refs'][0]); self.assertEqual(e['value'],m['expected'])
            stage=int(m['case'].split(':')[0]); self.assertTrue({f'o{stage}',f'c{stage}',f't{stage}'}<=ids)
            self.assertFalse(ids & {f'{prefix}{n}' for prefix in ('o','c','f','t') for n in range(1,stage)})

    def test_expiry_proof_revocation_and_foreign_absence(self):
        for m in self.manifest:
            if m['arm']!='aco': continue
            c=self.context(m); ids={e['id'] for e in c['immediate']+c['working']+c['retrieved']}
            stage=int(m['case'].split(':')[0]); self.assertNotIn('foreign1',ids)
            if stage>=2: self.assertFalse(ids & {'x1','q1','g1'})

    def test_blinded_groups_and_byte_measurement(self):
        stats={}
        for m in self.manifest:
            p=self.by_id[m['trial']]; self.assertEqual(set(p),{'trial','messages'})
            stats.setdefault(m['case'],{})[m['arm']]=len(canonical(p['messages']).encode('ascii'))
        self.assertEqual(len(stats),24)
        self.assertEqual([p['trial'] for p in self.prompts],sorted(self.by_id))
        for a in stats.values(): self.assertLess(a['aco'],a['history'])
        for stage in (1,2,3):
            rows=[a for k,a in stats.items() if k.startswith(f'{stage}:')]
            print('stage',stage,'bytes sums', {arm:sum(a[arm] for a in rows) for arm in ('history','current','aco')})

    def test_frozen_and_incomplete_trials(self):
        self.assertEqual(freeze(self.prompts[::-1],self.manifest[::-1],cases=CASES),self.pin)
        r={m['trial']:canonical(dict(request_id=m['request_id'],observations=[dict(text=m['expected'],references=m['refs'])])).encode() for m in self.manifest}
        r.pop(next(m['trial'] for m in self.manifest if m['arm']=='aco'))
        result=compare(self.prompts,self.manifest,r,frozen_sha=self.pin,provenance='fixture',cases=CASES)
        for row in result['comparisons'].values():
            self.assertEqual((row['total'],row['comparable'],row['missing_or_invalid']),(24,23,1)); self.assertIsNone(row['error_reduction'])
        manifest=copy.deepcopy(self.manifest); manifest[0]['expected']='tamper'
        with self.assertRaises(ValueError): freeze(self.prompts,manifest,cases=CASES)
