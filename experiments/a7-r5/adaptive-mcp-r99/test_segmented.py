import pathlib,tempfile,unittest,sqlite3
from segmented import Snapshot,seal,bucket,filename
from aco.journal import Journal
NOW='2026-02-10T00:00:00.000000Z'
LATER='2026-02-20T00:00:00.000000Z'
def event(k,v=1,**kw):
    return dict(id=f'{k}-{v}',key=k,kind='constraint',version=v,at='2026-02-01T00:00:00.000000Z',source='r98-synthetic',value=f'{k}:{v}',supersedes=None if v==1 else f'{k}-{v-1}',expires=None,evidence=[])|kw
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.r=pathlib.Path(t.name)
        self.keys=[next(f'k{i}' for i in range(100) if bucket(f'k{i}',2)==j) for j in range(2)]
        for i,k in enumerate(self.keys):
            with Journal(self.r/f'segment-{i:02d}','alpha') as j:j.commit('base',[event(k)])
    def add(self,k,e):
        with Journal(self.r/f'segment-{bucket(k,2):02d}','alpha') as j:j.commit('new', [e])
    def snap(self):return Snapshot(self.r,'alpha',seal(self.r,'alpha',2))
    def test_cross_segment(self):
        keys=self.keys[::-1];o=self.snap().lookup(NOW,keys);self.assertEqual([x['value'] for x in o['response']['results']],[k+':1' for k in keys]);self.assertFalse(o['action_authorized'])
    def test_revision(self):
        k=self.keys[0];self.add(k,event(k,2,at=NOW));self.assertEqual(self.snap().lookup(NOW,[k])['response']['results'][0]['value'],k+':2')
    def test_expired_no_resurrection(self):
        k=self.keys[0];self.add(k,event(k,2,expires=NOW));self.assertEqual(self.snap().lookup(NOW,[k])['response']['results'][0]['status'],'expired')
    def test_future_revision(self):
        k=self.keys[0];self.add(k,event(k,2,at=LATER));self.assertEqual(self.snap().lookup(NOW,[k])['response']['results'][0]['value'],k+':1')
    def test_missing(self):self.assertEqual(self.snap().lookup(NOW,['absent'])['response']['results'][0]['status'],'missing')
    def test_duplicate(self):self.assertIsNone(self.snap().lookup(NOW,[self.keys[0]]*2)['response'])
    def test_bad_pin(self):
        seal(self.r,'alpha',2)
        with self.assertRaises(ValueError):Snapshot(self.r,'alpha','0'*64)
    def test_wrong_project(self):
        pin=seal(self.r,'alpha',2)
        with self.assertRaises(ValueError):Snapshot(self.r,'beta',pin)
    def test_misplaced(self):
        with Journal(self.r/'segment-00','alpha') as j:j.commit('bad',[event(self.keys[1])])
        with self.assertRaises(ValueError):self.snap()
    def test_other_kind(self):
        k=next(f'x{i}' for i in range(100) if bucket(f'x{i}',2)==0)
        self.add(k,event(k,kind='objective'))
        with self.assertRaises(ValueError):self.snap()
    def test_mutation(self):
        s=self.snap();k=self.keys[1];self.add(k,event(k,2,at=NOW));self.assertIsNone(s.lookup(NOW,self.keys)['response'])
    def test_mid_request_mutation(self):
        s=self.snap();k=self.keys[1];calls=[0]
        def check():
            calls[0]+=1
            if calls[0]==5:self.add(k,event(k,2,at=NOW))
        self.assertIsNone(s.lookup(NOW,self.keys,check)['response'])
    def test_removed_segment(self):
        s=self.snap();s.paths[1].unlink();self.assertIsNone(s.lookup(NOW,self.keys)['response'])
    def test_unexpected_file(self):
        s=self.snap();(s.paths[0].parent/'extra').touch();self.assertIsNone(s.lookup(NOW,self.keys)['response'])
    def test_duplicate_global_id(self):
        k=next(f'x{i}' for i in range(100) if bucket(f'x{i}',2)==1)
        self.add(k,event(k,id=self.keys[0]+'-1'))
        with self.assertRaises(ValueError):self.snap()
if __name__=='__main__':unittest.main()
