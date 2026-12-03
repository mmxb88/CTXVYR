"""L15-B2: exact greedy budget parity and allocation microbenchmark."""
import random
import statistics
import tracemalloc
import unittest
from unittest.mock import patch

from aco import hierarchy as h
from aco.context import BudgetExceeded
from aco.journal import canonical
from tests import test_hierarchy as fixture


def old_select(envelope, active, matches, dependencies, budget):
    # Original L15-B1 greedy full-envelope serialization.
    def encode(optional, selected):
        return canonical(dict(envelope, retrieved=sorted((active[i] for i in optional),
            key=lambda e:(e['key'],e['id'])), selected_matches=selected,
            omitted_matches=len(matches)-len(selected))).encode('ascii')
    optional, selected = set(), []
    payload = encode(optional, selected)
    if len(payload)>budget:
        raise BudgetExceeded(budget,len(payload))
    for m in matches:
        candidate = optional | dependencies(m)
        proposed = selected+[m]
        encoded=encode(candidate,proposed)
        if len(encoded)<=budget:
            optional, selected, payload = candidate, proposed, encoded
    return payload


def data(n=12, width=20):
    active={str(i):dict(id=str(i), key='key:'+str(i),value='é'+('x'*width),extra=[True,1.0,None]) for i in range(n+1)}
    matches=[dict(key=str(i), score=i) for i in range(n)]
    envelope=dict(schema='fixture',immediate=[dict(id='mandatory',value='中文')],working=[],retrieved=[],
                  selected_matches=[],omitted_matches=n,other={'a':1})
    def dependencies(m):
        i=int(m['key'])
        return {str(i),str(n)} if i%3 else {str(n)}
    return envelope,active,matches,dependencies


class SelectionEfficiencyTests(unittest.TestCase):
    def compare(self, args, budget):
        try:
            expected=old_select(*args,budget)
        except BudgetExceeded as e:
            with self.assertRaises(BudgetExceeded) as err: h._budgeted_selection(*args,budget)
            self.assertEqual(err.exception.required,e.required)
        else:
            self.assertEqual(h._budgeted_selection(*args,budget),expected)

    def test_exact_budget_boundaries(self):
        args=data(); base=len(canonical(args[0])); full=len(old_select(*args,100000))
        for budget in range(base-1,full+2): self.compare(args,budget)

    def test_shared_proofs_and_zero_new_entries(self):
        args=data(11); self.compare(args,100000)
        self.compare((*args[:3],lambda m:set()),100000)
        empty=dict(args[0],omitted_matches=0)
        self.compare((empty,args[1],[],args[3]),len(canonical(empty)))

    def test_deterministic_varied_workloads(self):
        rng=random.Random(2026)
        for n in (1,9,10,11,20):
            args=data(n,rng.randrange(1,100))
            deps={m['key']:{str(i) for i in rng.sample(range(n+1),rng.randrange(n+2))} for m in args[2]}
            args=(*args[:3],lambda m:deps[m['key']])
            full=len(old_select(*args,1000000))
            for _ in range(20): self.compare(args,rng.randrange(full+2))

    def test_integration_byte_parity(self):
        fixture.HierarchyTests.setUp(self); fixture.HierarchyTests.prepare(self)
        with patch.object(h,'_budgeted_selection',old_select):
            full=fixture.HierarchyTests.result(self)
            with self.assertRaises(BudgetExceeded) as err: fixture.HierarchyTests.result(self,budget_bytes=1)
            base=err.exception.required
            expected=[fixture.HierarchyTests.result(self,budget_bytes=b) for b in (base,len(full)-1,len(full))]
        self.assertEqual([fixture.HierarchyTests.result(self,budget_bytes=b) for b in (base,len(full)-1,len(full))],expected)

    def test_cooperative_checkpoint(self):
        args=data()
        with patch.object(h,'checkpoint',side_effect=InterruptedError('fixture')):
            with self.assertRaises(InterruptedError): h._budgeted_selection(*args,100000)

    def test_no_rejected_full_envelope_serialization(self):
        args=data(20,1000); base=len(canonical(args[0])); original=h.canonical
        with patch.object(h,'canonical',wraps=original) as calls:
            actual=h._budgeted_selection(*args,base)
        self.assertEqual(actual,old_select(*args,base))
        self.assertEqual(sum(isinstance(c.args[0],dict) and 'schema' in c.args[0] for c in calls.call_args_list),2)

    def test_paired_allocation_microbenchmark(self):
        args=data(32,16384); budget=145000
        peaks=[[],[]]; funcs=(old_select,h._budgeted_selection)
        for rep in range(5):
            results={}
            for arm in (rep%2,1-rep%2):
                tracemalloc.start()
                try:
                    results[arm]=funcs[arm](*args,budget)
                    peaks[arm].append(tracemalloc.get_traced_memory()[1])
                finally: tracemalloc.stop()
            self.assertEqual(results[0],results[1])
        print('L15-B2',canonical(dict(matches=len(args[2]),value_chars=16384,budget=budget,
            output_bytes=len(results[0]),old_peaks=peaks[0],new_peaks=peaks[1],
            old_median=statistics.median(peaks[0]),new_median=statistics.median(peaks[1]))),flush=True)
