import copy
import tempfile
import unittest
from pathlib import Path
from aco.journal import canonical
from tests.long_pairs import CASES, build
from tests.evaluation_gate import freeze
from tests.paired_statistics import report


class PairedStatisticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as root:
            cls.prompts, cls.manifest, _ = build(Path(root))
        cls.pin = freeze(cls.prompts, cls.manifest, cases=CASES)
        cls.by_case = {(m['case'],m['arm']): m for m in cls.manifest}

    def answer(self, m, text, refs):
        return canonical(dict(request_id=m['request_id'], observations=[dict(text=text,references=refs)])).encode()

    def replies(self):
        return {m['trial']: self.answer(m,m['expected'],m['refs']) for m in self.manifest}

    def change(self, r, case, arm, text, refs=()):
        m = self.by_case[case,arm]; r[m['trial']] = self.answer(m,text,list(refs))

    def review(self, r, provenance='fixture'):
        return report(self.prompts,self.manifest,r,frozen_sha=self.pin,provenance=provenance)

    def test_perfect_fixture_and_denominators(self):
        result = self.review(self.replies())
        self.assertEqual(result['scheduled_trials'],72)
        for row in result['overall'].values():
            self.assertEqual((row['total'],row['comparable'],row['aco_success'],row['success_difference']),(24,24,1,0))
            self.assertEqual(row['aco_counts']['correct'],14)
            self.assertEqual(row['aco_counts']['correct_unknown'],10)
            self.assertEqual(row['success_difference_bounds'],[0,0])
        self.assertFalse(result['actual_model_qualified'])

    def test_improvement_regression_and_distinct_baselines(self):
        r = self.replies()
        self.change(r,'1:goal','history','wrong')
        self.change(r,'2:goal','aco','wrong')
        result = self.review(r)['overall']
        h,c = result['history'],result['current']
        self.assertEqual((h['improved'],h['regressed'],h['success_difference']),(1,1,0))
        self.assertEqual((c['improved'],c['regressed'],c['success_difference']),(0,1,-1/24))
        self.assertEqual(h['transition_counts']['wrong_answer']['correct'],1)

    def test_abstention_is_not_error_or_success(self):
        r = self.replies(); self.change(r,'1:goal','aco','UNKNOWN')
        row = self.review(r)['overall']['history']
        self.assertEqual((row['aco_counts']['abstained'],row['aco_errors'],row['regressed']),(1,0,1))
        self.assertEqual(row['aco_success'],23/24)

    def test_incomplete_bounds_and_no_false_improvement(self):
        r = self.replies(); r.pop(self.by_case['1:goal','history']['trial'])
        r[self.by_case['2:goal','aco']['trial']] = b'{}'
        row = self.review(r)['overall']['history']
        self.assertEqual((row['comparable'],row['unresolved_pairs'],row['improved'],row['regressed']),(22,2,0,0))
        self.assertEqual(row['success_difference_bounds'],[-1/24,1/24])
        self.assertEqual(row['baseline_counts']['missing'],1)
        self.assertEqual(row['aco_counts']['invalid'],1)

    def test_all_missing_bounds(self):
        row = self.review({})['overall']['history']
        self.assertEqual((row['total'],row['comparable'],row['aco_success']),(24,0,0))
        self.assertEqual(row['success_difference_bounds'],[-1,1])

    def test_snapshot_totals_and_no_pseudoreplication(self):
        r = self.replies(); self.change(r,'3:goal','aco','wrong')
        result = self.review(r,'local_model')
        self.assertEqual(result['independent_projects'],1)
        self.assertFalse(result['inference_permitted']); self.assertFalse(result['actual_model_qualified'])
        self.assertEqual([result['by_snapshot'][str(n)]['history']['success_difference'] for n in (1,2,3)],[0,0,-1/8])
        self.assertEqual(sum(v['history']['total'] for v in result['by_snapshot'].values()),24)

    def test_frozen_input_and_provenance(self):
        p = copy.deepcopy(self.prompts); p[0]['messages'][0]['content']+='changed'
        with self.assertRaises(ValueError): report(p,self.manifest,{},frozen_sha=self.pin,provenance='fixture')
        with self.assertRaises(ValueError): self.review({'unknown':b'{}'})
        with self.assertRaises(ValueError): self.review({},'unspecified')
