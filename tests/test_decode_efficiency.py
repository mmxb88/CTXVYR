"""L15-B1: canonical decode parity and measured serialization work."""
import hashlib
import json
import statistics
import tempfile
import time
import unittest
from unittest.mock import patch

from aco import journal as jmod
from aco.cache_checks import checked_object
from tests import test_hierarchy as fixture
from tests.test_journal import T, event, proof


def old_decode(row):
    # Exact pre-L15-B1 algorithm; normalize retains its public roundtrip.
    seq, ident, key, version, body, sha = row
    e = jmod.normalize(json.loads(body))
    if (e['id'], e['key'], e['version']) != (ident, key, version) or jmod.canonical(e) != body or jmod.digest(e) != sha:
        raise jmod.Conflict('event integrity mismatch')
    return seq, e


def row(e, seq=1):
    body = jmod.canonical(e)
    return seq, e['id'], e['key'], e['version'], body, jmod.digest(e)


class DecodeEfficiencyTests(unittest.TestCase):
    def test_exact_parity_and_independence(self):
        values = [None, True, 1, 1.0, -0.0, 'é 中文', {'b': [1, 'x'], 'a': {'nested': False}}]
        for value in values:
            r = row(event(value=value)); old = old_decode(r); new = jmod.Journal._decode(None, r)
            self.assertEqual(jmod.canonical(old), jmod.canonical(new))
            self.assertIsNot(old[1], new[1])
        self.assertEqual(jmod.Journal._decode(None,row(proof())),old_decode(row(proof())))

    def test_noncanonical_and_corrupt_body_refused(self):
        r = row(event()); body = r[4]
        variants = (body+' ', body.replace('"version":1','"version":1,"version":1'),
                    body.replace('"version":1','"version":1.0'),
                    body.replace('"synthetic"','NaN'), body.replace('"synthetic"','1e999'))
        for b in variants:
            bad = r[:4]+(b,hashlib.sha256(b.encode('ascii')).hexdigest())
            for decode in (old_decode,lambda x:jmod.Journal._decode(None,x)):
                with self.assertRaises(ValueError): decode(bad)
        for bad in (r[:-1]+('0'*64,), (1,'wrong',*r[2:]),row(event(kind='fact')),row(dict(proof(),value={'content':'sample','sha256':'bad'}))):
            with self.assertRaises(ValueError): jmod.Journal._decode(None,bad)

    def test_journal_roundtrip_and_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp, jmod.Journal(tmp,'A') as j:
            batch=[proof(),event('f','f','fact',{'z':'é','a':[1,1.0,-0.0]},evidence=['p1'])]
            self.assertEqual(j.commit('base',batch),2)
            self.assertEqual(j.commit('base',batch),2)
            rows=j._db.execute('SELECT seq,id,business_key,version,body,sha256 FROM events ORDER BY seq').fetchall()
            self.assertEqual(rows,[row(e,i+1) for i,e in enumerate(batch)])
            self.assertEqual(j.recover(as_of=T)['history'],batch)

    def test_metadata_hash_and_canonical_validation(self):
        data={'z':1,'a':'é'}; body=jmod.canonical(data)
        self.assertEqual(checked_object(body,jmod.digest(data),set(data)),data)
        for b,sha in ((body,'0'*64),(body+' ',hashlib.sha256((body+' ').encode()).hexdigest())):
            with self.assertRaises(jmod.Conflict): checked_object(b,sha,set(data))
        with self.assertRaises(jmod.Conflict): checked_object(body,jmod.digest(data),{'z'})

    def test_integrated_projection_parity(self):
        fixture.HierarchyTests.setUp(self)
        fixture.HierarchyTests.prepare(self)
        expected=fixture.HierarchyTests.result(self)
        # Restore the old decode algorithm in both read paths for a paired comparison.
        with patch.object(jmod.Journal,'_decode',lambda _,r:old_decode(r)),patch('aco.chunked._decode_body',lambda b,s: old_decode((1,json.loads(b)['id'],json.loads(b)['key'],json.loads(b)['version'],b,s))[1]):
            self.assertEqual(fixture.HierarchyTests.result(self),expected)
        self.assertEqual(fixture.HierarchyTests.result(self),expected)
        self.assertFalse(self.j._db.in_transaction); self.assertFalse(self.u.current.db.in_transaction)

    def test_work_counts(self):
        r=row(event(value={'nested':['é',1,True]}))
        for decode,expected in ((old_decode,(3,2)),(lambda x:jmod.Journal._decode(None,x),(1,1))):
            with patch.object(json,'dumps',wraps=json.dumps) as dumps,patch.object(json,'loads',wraps=json.loads) as loads:
                self.assertEqual(decode(r)[0],1)
                self.assertEqual((dumps.call_count,loads.call_count),expected)

    def test_paired_cpu_microbenchmark(self):
        rows=[row(event('e'+str(i),'k'+str(i),value={'text':'évidence '*32,'n':i,'flags':[True,False,None]}),i+1) for i in range(2048)]
        funcs=(old_decode,lambda r:jmod.Journal._decode(None,r))
        times=[[],[]]
        for rep in range(5):
            outputs={}
            for arm in (rep%2,1-rep%2):
                start=time.process_time_ns()
                outputs[arm]=[funcs[arm](r) for r in rows]
                times[arm].append(time.process_time_ns()-start)
            self.assertEqual(outputs[0],outputs[1])
        print('L15-B1',jmod.canonical(dict(rows=len(rows),repeats=5,old_cpu_ns=times[0],new_cpu_ns=times[1],old_median_ns=statistics.median(times[0]),new_median_ns=statistics.median(times[1]))),flush=True)
