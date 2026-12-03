import json
import tempfile
import unittest
from pathlib import Path

from aco.journal import canonical
from tests.cognitive_pairs import build
from tests.cognitive_runner import Runner, RunConflict


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.prompts, cls.manifest = build(Path(tmp))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'run.sqlite'
        self.provenance = dict(kind='fixture',model='synthetic-empty',artifact_sha256='0'*64,settings={})

    def open(self, **kw):
        r = Runner(self.path,self.prompts,**(dict(provenance=self.provenance)|kw))
        self.addCleanup(r.close)
        return r

    def test_resume_and_budget(self):
        a = self.open(); seen=[]
        def backend(messages):
            seen.append(json.loads(messages[1]['content'])['request_id']); return b'{}'
        self.assertEqual(a.run(backend,max_calls=3),3)
        b = self.open(); self.assertEqual(b.run(backend,max_calls=100),21)
        self.assertEqual(a.run(backend,max_calls=100),0)
        self.assertEqual(len(seen),24)
        report=b.report(self.manifest); self.assertEqual(report['returned'],24)
        self.assertEqual(sum(v['invalid'] for v in report['scores'].values()),24)

    def test_interrupt_claim_is_not_replayed(self):
        a=self.open()
        def stop(messages): raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt): a.run(stop,max_calls=1)
        b=self.open(); self.assertEqual(b.run(lambda m:b'{}',max_calls=24),23)
        r=b.report(self.manifest)
        self.assertEqual(list(r['states'].values()).count('claimed'),1)
        self.assertEqual(sum(v['missing'] for v in r['scores'].values()),1)

    def test_failed_and_rejected_are_retained(self):
        a=self.open(response_bytes=8)
        def fail(m): raise RuntimeError('fixture')
        self.assertEqual(a.run(fail,max_calls=1),1)
        self.assertEqual(a.run(lambda m:b'x'*9,max_calls=1),1)
        self.assertEqual(a.run(lambda m:'wrong type',max_calls=1),1)
        states=list(a.report(self.manifest)['states'].values())
        self.assertEqual(states.count('failed'),1); self.assertEqual(states.count('rejected'),2)
        self.assertEqual(states.count('pending'),21)

    def test_identity_change_refused(self):
        self.open()
        for p in (dict(self.provenance,model='other'),dict(self.provenance,kind='local_model'),
                  dict(self.provenance,settings={'temperature':1})):
            with self.assertRaises(RunConflict): self.open(provenance=p)
        with self.assertRaises(RunConflict): self.open(response_bytes=9999)
        with self.assertRaises(RunConflict): Runner(self.path,self.prompts[:-1],provenance=self.provenance)

    def test_integrity_and_manifest(self):
        a=self.open(); a.run(lambda m:b'{}',max_calls=1)
        with self.assertRaises(RunConflict): a.report(self.manifest[:-1])
        bad=[dict(m) for m in self.manifest]; bad[0]['request_id']='wrong'
        with self.assertRaises(RunConflict): a.report(bad)
        a.db.execute("UPDATE trials SET raw=?",(b'changed',))
        with self.assertRaises(RunConflict): a.report(self.manifest)

    def test_no_model_calls_no_score(self):
        a=self.open(); r=a.report(self.manifest)
        self.assertEqual(r['identity']['provenance']['kind'],'fixture')
        self.assertEqual(r['returned'],0)
        self.assertEqual(sum(v['missing'] for v in r['scores'].values()),24)
        print('L14-E2',canonical(dict(actual_model_calls=0,unscored=24)),flush=True)
