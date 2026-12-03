import json
import tempfile
import unittest
from pathlib import Path

from aco.journal import canonical, digest
from tests.cognitive_pairs import ARMS, CASES, build, score, summarize


class CognitivePairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.prompts, cls.manifest = build(Path(tmp))
        cls.by_id = {x['trial']:x for x in cls.prompts}

    def answer(self, m, text=None, refs=None):
        return canonical(dict(request_id=m['request_id'],observations=[dict(
            text=m['expected'] if text is None else text,
            references=m['refs'] if refs is None else refs)])).encode()

    def test_pairs_and_same_question(self):
        self.assertEqual(len(self.prompts),24)
        self.assertEqual(len(self.by_id),24)
        for case in CASES:
            rows = [m for m in self.manifest if m['case']==case.key]
            self.assertEqual({m['arm'] for m in rows},set(ARMS))
            questions, instructions, pins = set(),set(),set()
            for m in rows:
                p = self.by_id[m['trial']]; self.assertEqual(set(p),{'trial','messages'})
                messages = p['messages']; instructions.add(messages[0]['content'])
                data = json.loads(messages[1]['content']); questions.add(data['question'])
                self.assertEqual(data.pop('request_id'),m['request_id'])
                self.assertEqual(digest(data),m['request_id'])
                c=data['context']; pins.add((c['project'],c['checkpoint'],c['cursor'],c['as_of']))
            self.assertEqual(tuple(map(len,(questions,instructions,pins))),(1,1,1))

    def test_context_contains_expected_support_and_excludes_stale(self):
        for m in self.manifest:
            c=json.loads(self.by_id[m['trial']]['messages'][1]['content'])['context']
            entries = c['entries'] if 'entries' in c else c['immediate']+c['working']+c['retrieved']
            ids={e['id'] for e in entries}
            self.assertTrue(set(m['refs'])<=ids)
            self.assertNotIn('foreign1',ids)
            if m['arm']!='history':
                self.assertFalse(ids & {'fa','ex','uns','q1'})
            else:
                self.assertTrue({'fa','ex','uns','q1'}<=ids)

    def test_oracle_calibration_all_arms(self):
        report=summarize(self.manifest,{m['trial']:self.answer(m) for m in self.manifest})
        for row in report.values():
            self.assertEqual(row['total'],8)
            self.assertEqual(row['correct'],4)
            self.assertEqual(row['correct_unknown'],4)
            self.assertEqual(sum(row[k] for k in ('wrong_answer','wrong_reference','invalid','missing','abstained')),0)

    def test_wrong_values_references_and_abstentions(self):
        for m in self.manifest:
            self.assertEqual(score(m,self.answer(m,'invented',[])),'wrong_answer')
            self.assertEqual(score(m,self.answer(m,refs=['foreign1'])),'wrong_reference')
            self.assertEqual(score(m,self.answer(m,'UNKNOWN',[])),
                             'correct_unknown' if m['expected']=='UNKNOWN' else 'abstained')
            if m['case']=='alpha':
                self.assertEqual(score(m,self.answer(m,'A quartz',['fa','p1'])),'wrong_answer')

    def test_invalid_and_missing_responses_not_silently_dropped(self):
        m=self.manifest[0]
        for raw in (b'{',b'\xff',b'{"a":1,"a":2}',b'[]',b'x'*10001,
                    self.answer(dict(m,request_id='wrong')),self.answer(m,refs=['x','x'])):
            self.assertEqual(score(m,raw),'invalid')
        result=summarize(self.manifest,{m['trial']:b'{'})
        self.assertEqual(sum(r['missing'] for r in result.values()),23)
        self.assertEqual(sum(r['invalid'] for r in result.values()),1)
        with self.assertRaises(ValueError): summarize(self.manifest,{'unknown':b'{}'})

    def test_no_results_without_model_responses(self):
        result=summarize(self.manifest,{})
        self.assertTrue(all(r['missing']==r['total']==8 for r in result.values()))
        print('L14-E1',canonical(dict(paired_cases=len(CASES),trials=len(self.prompts),
            actual_model_responses=0,unscored=sum(r['missing'] for r in result.values()))),flush=True)
