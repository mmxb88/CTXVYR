import unittest
from unittest.mock import patch
from aco.journal import Journal
from segmented import seal, inspect
from streaming_snapshot import StreamingSnapshot, inspect_streaming
import test_parallel as base
import test_segmented as fixture


class Tests(base.ParallelTests):
    def snap(self):
        return StreamingSnapshot(self.r,'alpha',seal(self.r,'alpha',2))

    def test_same_manifest(self):
        self.assertEqual(inspect_streaming(self.r,'alpha',2),inspect(self.r,'alpha',2))

    def test_streaming_rejects_duplicate_global_id(self):
        from segmented import bucket
        k=next(f'x{i}' for i in range(100) if bucket(f'x{i}',2)==1)
        self.add(k,fixture.event(k,id=self.keys[0]+'-1'))
        with self.assertRaises(ValueError): inspect_streaming(self.r,'alpha',2)

    def test_streaming_unicode_id_order(self):
        from segmented import bucket
        for i,ident in enumerate(['z','é','e\u0301','東京','🌐','\u0000a']):
            k=f'unicode-{i}'
            self.add_unicode(k,ident)
        self.assertEqual(inspect_streaming(self.r,'alpha',2),inspect(self.r,'alpha',2))

    def add_unicode(self,k,ident):
        from segmented import bucket
        with Journal(self.r/f'segment-{bucket(k,2):02d}','alpha') as j:
            j.commit('u-'+k,[fixture.event(k,id=ident)])

    def test_streaming_hash_mismatch(self):
        from streaming_snapshot import sha
        n=[0]
        def changed(p):
            n[0]+=1
            return '0'*64 if n[0]==4 else sha(p)
        with patch('streaming_snapshot.sha',side_effect=changed):
            with self.assertRaises(ValueError): inspect_streaming(self.r,'alpha',2)

if __name__=='__main__':unittest.main()
