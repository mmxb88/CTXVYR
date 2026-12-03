import copy
import tempfile
import unittest
from pathlib import Path
from aco.journal import canonical
from tests.cognitive_pairs import build
from tests.evaluation_gate import freeze, compare


class EvaluationGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as root:
            cls.prompts,cls.manifest=build(Path(root))
        cls.pin=freeze(cls.prompts,cls.manifest)

    def replies(self):
        return {m['trial']:canonical(dict(request_id=m['request_id'],observations=[
            dict(text=m['expected'],references=m['refs'])])).encode() for m in self.manifest}

    def review(self, responses, kind='fixture', **kw):
        return compare(kw.get('prompts',self.prompts),kw.get('manifest',self.manifest),responses,
                       frozen_sha=self.pin,provenance=kind)

    def test_freeze_order_independent(self):
        self.assertEqual(freeze(self.prompts[::-1],self.manifest[::-1]),self.pin)

    def test_oracle_change_refused(self):
        m=copy.deepcopy(self.manifest); m[0]['expected']='fabricated'
        with self.assertRaises(ValueError): self.review({},manifest=m)

    def test_prompt_change_refused(self):
        p=copy.deepcopy(self.prompts); p[0]['messages'][0]['content']+=' extra'
        with self.assertRaises(ValueError): self.review({},prompts=p)

    def test_duplicate_and_missing_pair_refused(self):
        with self.assertRaises(ValueError): self.review({},manifest=self.manifest[:-1])
        with self.assertRaises(ValueError): self.review({},manifest=self.manifest[:-1]+self.manifest[:1])

    def test_fixture_never_reports_reduction(self):
        r=self.review(self.replies())
        self.assertFalse(r['actual_model_qualified'])
        for c in r['comparisons'].values():
            self.assertEqual(c['comparable'],8); self.assertIsNone(c['error_reduction'])

    def test_missing_invalid_not_improvements(self):
        r=self.replies(); m=next(m for m in self.manifest if m['arm']=='aco'); r.pop(m['trial'])
        c=self.review(r)['comparisons']['history']; self.assertEqual(c['missing_or_invalid'],1)
        self.assertEqual(c['improved'],0); self.assertIsNone(c['error_reduction'])
        r[m['trial']]=b'{}'; self.assertEqual(self.review(r)['comparisons']['history'],c)

    def test_wrong_and_abstention_distinct(self):
        r=self.replies(); m=next(m for m in self.manifest if m['arm']=='history' and m['expected']!='UNKNOWN')
        r[m['trial']]=canonical(dict(request_id=m['request_id'],observations=[dict(text='wrong',references=[])] )).encode()
        c=self.review(r)['comparisons']['history']; self.assertEqual(c['baseline_errors'],1); self.assertEqual(c['improved'],1)
        r[m['trial']]=canonical(dict(request_id=m['request_id'],observations=[dict(text='UNKNOWN',references=[])] )).encode()
        c=self.review(r)['comparisons']['history']; self.assertEqual(c['baseline_errors'],0); self.assertEqual(c['baseline_abstained'],1)
        self.assertEqual(c['improved'],1); self.assertIsNone(c['error_reduction'])
