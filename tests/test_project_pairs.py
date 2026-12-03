import copy
import json
import tempfile
import unittest
from pathlib import Path
from aco.journal import canonical
from tests.project_pairs import CASES, ORACLE, build, report
from tests.evaluation_gate import freeze


class ProjectPairsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as root:
            cls.prompts,cls.manifest,cls.cursors=build(Path(root))
        cls.pin=freeze(cls.prompts,cls.manifest,cases=CASES)
        cls.contexts={p['trial']:json.loads(p['messages'][1]['content'])['context'] for p in cls.prompts}

    def replies(self):
        return {m['trial']:canonical(dict(request_id=m['request_id'],observations=[dict(text=m['expected'],references=m['refs'])])).encode() for m in self.manifest}

    def review(self,r,**kw):
        return report(self.prompts,kw.get('manifest',self.manifest),r,frozen_sha=self.pin,provenance='fixture')

    def test_complete_balanced_matrix(self):
        self.assertEqual(len(self.prompts),72); self.assertEqual(len(CASES),24)
        self.assertEqual(self.cursors,dict(archive=73,garden=138,studio=202,workshop=265))
        self.assertEqual(len(set(p['trial'] for p in self.prompts)),72)
        for m in self.manifest:
            p=m['case'].split(':')[0]; c=self.contexts[m['trial']]
            self.assertEqual((c['project'],c['cursor']),(p,self.cursors[p]))

    def test_oracle_and_isolation(self):
        supported=0
        for m in self.manifest:
            if m['arm']!='aco': continue
            p=m['case'].split(':')[0]; c=self.contexts[m['trial']]
            entries=c['immediate']+c['working']+c['retrieved']; ids={e['id'] for e in entries}
            self.assertTrue({'o1','c1','a1'}<=ids)
            self.assertFalse({'f1','foreign1'}&ids)
            self.assertNotIn('foreign-only-secret',canonical(c))
            for other,values in ORACLE.items():
                if other!=p: self.assertNotIn(values[0],canonical(c))
            if m['expected']!='UNKNOWN':
                self.assertTrue(set(m['refs'])<=ids); self.assertEqual(next(e['value'] for e in entries if e['id']==m['refs'][0]),m['expected']); supported+=1
            elif m['case'].endswith(':permit'): self.assertNotIn('x1',ids)
            elif m['case'].endswith(':claim'): self.assertNotIn('g1',ids)
        self.assertEqual(supported,16)

    def test_fixed_oracle_and_missing_project(self):
        self.assertEqual(freeze(self.prompts[::-1],self.manifest[::-1],cases=CASES),self.pin)
        bad=copy.deepcopy(self.manifest);bad[0]['expected']='rewritten'
        with self.assertRaises(ValueError): self.review({},manifest=bad)
        with self.assertRaises(ValueError): self.review({},manifest=self.manifest[18:])

    def test_project_macro_and_no_inference(self):
        r=self.review(self.replies()); self.assertEqual(r['synthetic_clusters'],4)
        self.assertEqual(r['scheduled_trials'],72); self.assertFalse(r['inference_permitted']); self.assertFalse(r['actual_model_qualified'])
        for arm in ('history','current'): self.assertEqual(r['macro'][arm]['aco_success'],1)

    def test_missing_cluster_stays_in_denominator(self):
        r=self.replies()
        for m in self.manifest:
            if m['case'].startswith('studio:') and m['arm']=='aco': r.pop(m['trial'])
        x=self.review(r)
        for arm in ('history','current'):
            self.assertEqual(x['by_project']['studio'][arm]['unresolved_pairs'],6)
            self.assertEqual(x['by_project']['studio'][arm]['success_difference_bounds'],[-1,0])
            self.assertEqual(x['macro'][arm]['aco_success'],0.75)
        with self.assertRaises(ValueError): self.review(dict(r,unexpected=b'{}'))
