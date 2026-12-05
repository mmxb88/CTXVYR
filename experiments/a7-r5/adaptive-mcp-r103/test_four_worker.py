import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from segmented import seal
from four_worker_snapshot import FourWorkerSnapshot
import test_streaming as baseline
import test_segmented as fixture

class Tests(baseline.Tests):
    def snap(self):
        return FourWorkerSnapshot(self.r,'alpha',seal(self.r,'alpha',2))
    def test_worker_cap(self):
        s=self.snap()
        with patch('four_worker_snapshot.ThreadPoolExecutor',wraps=ThreadPoolExecutor) as pool:
            self.assertEqual(s.lookup(fixture.NOW,self.keys)['status'],'accepted')
        self.assertEqual([c.kwargs for c in pool.call_args_list],[{'max_workers':4}]*2)

if __name__=='__main__': unittest.main()
