import unittest
from unittest.mock import patch
import test_segmented as baseline
from parallel_snapshot import ParallelSnapshot
from segmented import seal, sha


class ParallelTests(baseline.Tests):
    def snap(self):
        return ParallelSnapshot(self.r,'alpha',seal(self.r,'alpha',2))

    def test_all_segments_hashed_twice(self):
        s=self.snap()
        with patch('parallel_snapshot.sha', wraps=sha) as digest:
            self.assertEqual(s.lookup(baseline.NOW,[self.keys[0]])['status'],'accepted')
        for p in s.paths:
            self.assertEqual(sum(c.args==(p,) for c in digest.call_args_list),2)

    def test_unrequested_segment_mutation(self):
        s=self.snap(); k=self.keys[1]
        self.add(k,baseline.event(k,2,at=baseline.NOW))
        self.assertIsNone(s.lookup(baseline.NOW,[self.keys[0]])['response'])

    def test_hash_error(self):
        s=self.snap()
        def broken(p):
            if p==s.paths[1]: raise OSError('injected failure')
            return sha(p)
        with patch('parallel_snapshot.sha',side_effect=broken):
            self.assertIsNone(s.lookup(baseline.NOW,self.keys)['response'])

    def test_manifest_changed_during_hash(self):
        s=self.snap()
        def changed(p):
            if p==s.paths[1]: (s.root/'snapshot.json').write_text('{}')
            return sha(p)
        with patch('parallel_snapshot.sha',side_effect=changed):
            self.assertIsNone(s.lookup(baseline.NOW,self.keys)['response'])

if __name__=='__main__': unittest.main()
