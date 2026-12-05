"""Independent exhaustive oracles and randomized metamorphic Q-EPIC checks."""
import itertools
import random
import unittest
from dataclasses import replace

from cdg.hecg.epistemic import (Report, active_reports, grouped_votes, probability,
    uncertainty_interval, weighted_fragility, witness_fragility, selective_decision,
    receipt, verify_receipt)


class RobustContracts(unittest.TestCase):
    def test_exact_uncertainty_extrema(self):
        cases = 0
        for n in range(7):
            for signs in itertools.product((-1,1), repeat=n):
                votes = dict(zip(map(str,range(n)),signs))
                for bad in range(min(n,3)+1):
                    for missing in range(3):
                        possible = []
                        for k in range(bad+1):
                            for flips in itertools.combinations(range(n),k):
                                for extra in itertools.product((-1,1),repeat=missing):
                                    possible.append(sum(-v if i in flips else v
                                                        for i,v in enumerate(signs))+sum(extra))
                        got = uncertainty_interval(votes,bad_roots=bad,missing_roots=missing)
                        self.assertEqual((got["lower_margin"],got["upper_margin"]),
                                         (min(possible),max(possible)))
                        self.assertLessEqual(got["lower"], probability(votes))
                        self.assertGreaterEqual(got["upper"], probability(votes))
                        cases += 1
        print("QEPIC_UNCERTAINTY_ORACLE_CASES",cases,flush=True)

    def test_weighted_fragility_oracle(self):
        rng = random.Random(621205)
        for trial in range(2000):
            votes = {str(i):rng.choice((-8,-3,-1,1,2,5,13))
                     for i in range(rng.randrange(11))}
            threshold = rng.randrange(1,15)
            result = weighted_fragility(votes,threshold)
            oracle = next(k for k in range(len(votes)+1)
                          if any(sum(v for r,v in votes.items() if r not in subset)<threshold
                                 for subset in itertools.combinations(votes,k)))
            self.assertEqual(result["minimum_removals"],oracle)
            self.assertLess(sum(v for r,v in votes.items() if r not in result["witness"]),threshold)
        print("QEPIC_WEIGHTED_ORACLE_CASES",2000,flush=True)

    def test_witness_fragility_oracle(self):
        rng = random.Random(621206)
        for trial in range(1500):
            roots = list(map(str,range(rng.randrange(1,11))))
            witnesses = [set(rng.sample(roots,rng.randrange(len(roots)+1)))
                         for _ in range(rng.randrange(10))]
            result = witness_fragility(witnesses)
            # Independent bitmask enumeration of surviving support.
            values = []
            for mask in range(1<<len(roots)):
                alive = {root for i,root in enumerate(roots) if not mask&(1<<i)}
                if not any(w <= alive for w in witnesses):
                    values.append(mask.bit_count())
            self.assertEqual(result["minimum_removals"],min(values) if values else None)
            if result["witness"] is not None:
                self.assertFalse(any(w.isdisjoint(result["witness"]) for w in witnesses))
        with self.assertRaises(ValueError):
            witness_fragility([{str(i)} for i in range(21)])
        print("QEPIC_WITNESS_ORACLE_CASES",1500,flush=True)

    def test_temporal_metamorphic(self):
        rng = random.Random(621207)
        for t in range(1500):
            roots = [Report(str(i),str(i),str(i),0,0,rng.choice((-1,1)),str(i))
                     for i in range(rng.randrange(1,9))]
            reports = roots+[Report("clone"+str(i),"publisher"+str(i),r.origin,1,0,r.vote,"different wording")
                              for i,r in enumerate(roots)]
            historical,digest = receipt(reports,1)
            self.assertEqual(grouped_votes(roots,1),grouped_votes(reports,1))
            future = [replace(r,available=2,revision=1,vote=-r.vote) for r in reports]
            all_reports = reports+future
            rng.shuffle(all_reports)
            self.assertEqual(receipt(all_reports,1),(historical,digest))
            self.assertEqual(verify_receipt(all_reports,historical,digest),historical)
            self.assertEqual(grouped_votes(all_reports,2),{k:-v for k,v in grouped_votes(roots,1).items()})
            altered = [replace(reports[0],text="mutation")]+reports[1:]+future
            with self.assertRaises(ValueError):
                verify_receipt(altered,historical,digest)
        print("QEPIC_TEMPORAL_CASES",1500,flush=True)

    def test_invalid_models_and_abstention(self):
        for b,u in ((-1,0),(0,-1),(0.5,0),(0,True)):
            with self.assertRaises(ValueError):
                uncertainty_interval({"r":1},bad_roots=b,missing_roots=u)
        self.assertEqual(selective_decision(uncertainty_interval({"a":1,"b":1,"c":1})), "support")
        self.assertEqual(selective_decision(uncertainty_interval({"a":1,"b":1,"c":1},bad_roots=1)), "abstain")
        self.assertEqual(selective_decision(uncertainty_interval({"a":-1,"b":-1,"c":-1})), "contradict")




class PartitionAmbiguityContracts(unittest.TestCase):
    def test_partition_extrema_against_independent_edge_subset_oracle(self):
        from cdg.hecg.epistemic import partition_uncertainty
        rng=random.Random(621208)
        cases=0
        infeasible=0
        for t in range(1200):
            n=rng.randrange(1,7)
            ids=list(map(str,range(n)))
            votes={i:rng.choice((-1,1)) for i in ids}
            all_edges=list(itertools.combinations(ids,2))
            rng.shuffle(all_edges)
            required=all_edges[:rng.randrange(min(3,len(all_edges))+1)]
            remaining=[e for e in all_edges if e not in required]
            possible=remaining[:rng.randrange(min(9,len(remaining))+1)]
            forbidden=[e for e in remaining if rng.random()<0.15]
            threshold=rng.randrange(1,4)
            partitions=set()
            for mask in range(1<<len(possible)):
                blocks=[{i} for i in ids]
                for a,b in required+[e for i,e in enumerate(possible) if mask&(1<<i)]:
                    x=next(block for block in blocks if a in block)
                    y=next(block for block in blocks if b in block)
                    if x is not y:
                        blocks.remove(y)
                        x.update(y)
                if any(any(a in block and b in block for block in blocks) for a,b in forbidden):
                    continue
                partitions.add(tuple(sorted(tuple(sorted(block)) for block in blocks)))
            kwargs=dict(must_link=required,possible_link=possible,cannot_link=forbidden,
                        threshold=threshold)
            if not partitions:
                with self.assertRaises(ValueError):
                    partition_uncertainty(votes,**kwargs)
                infeasible+=1
                continue
            outcomes=[]
            for part in partitions:
                roots=[next(iter(signs)) for block in part
                       if len(signs:={votes[i] for i in block})==1]
                margin=sum(roots)
                minimum=next(k for k in range(len(roots)+1)
                    if any(sum(v for j,v in enumerate(roots) if j not in removed)<threshold
                           for removed in itertools.combinations(range(len(roots)),k)))
                outcomes.append((margin,minimum))
            result=partition_uncertainty(votes,**kwargs)
            self.assertEqual(result["admissible_partitions"],len(partitions))
            for name,expected in (("minimum_margin",min(x[0] for x in outcomes)),
                                  ("maximum_margin",max(x[0] for x in outcomes)),
                                  ("minimum_fragility",min(x[1] for x in outcomes)),
                                  ("maximum_fragility",max(x[1] for x in outcomes))):
                certificate=result["extrema"][name]
                self.assertEqual(certificate["value"],expected)
                self.assertIn(tuple(sorted(certificate["partition"])),partitions)
            self.assertLessEqual(result["lower"],result["upper"])
            cases+=1
        print("QEPIC_PARTITION_ORACLE_CASES",cases,"INFEASIBLE",infeasible,flush=True)

    def test_partition_adversarial_controls(self):
        from cdg.hecg.epistemic import partition_uncertainty,selective_decision
        votes={str(i):1 for i in range(9)}
        edges=list(itertools.combinations(votes,2))
        result=partition_uncertainty(votes,possible_link=edges)
        self.assertEqual(result["admissible_partitions"],21147)
        self.assertEqual(result["extrema"]["minimum_margin"]["value"],1)
        self.assertEqual(result["extrema"]["maximum_margin"]["value"],9)
        self.assertEqual(result["extrema"]["minimum_fragility"]["value"],0)
        self.assertEqual(result["extrema"]["maximum_fragility"]["value"],8)
        self.assertEqual(selective_decision(result),"abstain")
        with self.assertRaises(ValueError):
            partition_uncertainty({"a":1,"b":-1,"c":1},
                                  must_link=[("a","b"),("b","c")],cannot_link=[("a","c")])
        with self.assertRaises(ValueError):
            partition_uncertainty({str(i):1 for i in range(10)})
        with self.assertRaises(ValueError):
            partition_uncertainty({"a":True})



class ScalablePartitionContracts(unittest.TestCase):
    def test_scalable_matches_exhaustive_and_outer_bounds(self):
        from cdg.hecg.epistemic import partition_uncertainty, scalable_partition_bounds
        rng=random.Random(621209)
        feasible=infeasible=0
        for trial in range(1800):
            ids=[str(i) for i in range(rng.randrange(1,9))]
            votes={i:rng.choice((-1,1)) for i in ids}
            required=[];possible=[];forbidden=[]
            for edge in itertools.combinations(ids,2):
                x=rng.random()
                if x<0.08: required.append(edge)
                elif x<0.55: possible.append(edge)
                elif x<0.72: forbidden.append(edge)
            kwargs=dict(must_link=required,possible_link=possible,cannot_link=forbidden,
                        threshold=rng.randrange(1,4))
            try:
                reference=partition_uncertainty(votes,**kwargs)
            except ValueError:
                with self.assertRaises(ValueError):
                    scalable_partition_bounds(votes,**kwargs)
                with self.assertRaises(ValueError):
                    scalable_partition_bounds(votes,exact_component_cap=0,**kwargs)
                infeasible+=1
                continue
            got=scalable_partition_bounds(votes,**kwargs)
            loose=scalable_partition_bounds(votes,exact_component_cap=2,**kwargs)
            extrema=reference["extrema"]
            self.assertTrue(got["exact"])
            self.assertEqual(got["admissible_partitions"],reference["admissible_partitions"])
            for key,old in (("lower_margin","minimum_margin"),("upper_margin","maximum_margin"),
                            ("lower_fragility","minimum_fragility"),("upper_fragility","maximum_fragility")):
                self.assertEqual(got[key],extrema[old]["value"])
            self.assertLessEqual(loose["lower_margin"],got["lower_margin"])
            self.assertGreaterEqual(loose["upper_margin"],got["upper_margin"])
            self.assertLessEqual(loose["lower_fragility"],got["lower_fragility"])
            self.assertGreaterEqual(loose["upper_fragility"],got["upper_fragility"])
            # Independently verify attaining partitions as valid and score them.
            allowed=set(map(frozenset,required+possible))
            blocked=set(map(frozenset,forbidden))
            for name,value in (("minimum_partition",got["lower_margin"]),
                               ("maximum_partition",got["upper_margin"])):
                part=got[name]
                self.assertEqual(sorted(i for b in part for i in b),sorted(ids))
                owner={i:j for j,b in enumerate(part) for i in b}
                self.assertTrue(all(owner[a]==owner[b] for a,b in required))
                self.assertTrue(all(owner[a]!=owner[b] for a,b in forbidden))
                score=0
                for block in part:
                    self.assertFalse(any(set(e)<=set(block) for e in blocked))
                    reached={block[0]}
                    while True:
                        expanded=reached|{b for a in reached for b in block
                                          if frozenset((a,b)) in allowed}
                        if reached==expanded: break
                        reached=expanded
                    self.assertEqual(reached,set(block))
                    signs={votes[i] for i in block}
                    score+=next(iter(signs)) if len(signs)==1 else 0
                self.assertEqual(score,value)
            feasible+=1
        print("QEPIC_SCALABLE_DIFFERENTIAL",feasible,"INFEASIBLE",infeasible,flush=True)

    def test_large_decomposition_and_contraction(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        import time
        start=time.perf_counter_ns()
        votes={f"{g}:{i}":1 for g in range(1000) for i in range(6)}
        possible=[(f"{g}:{i}",f"{g}:{j}") for g in range(1000)
                  for i,j in itertools.combinations(range(6),2)]
        got=scalable_partition_bounds(votes,possible_link=possible)
        self.assertTrue(got["exact"])
        self.assertEqual(got["admissible_partitions"],203**1000)
        self.assertEqual((got["lower_margin"],got["upper_margin"]),(1000,6000))
        self.assertEqual(len(got["components"]),1000)
        elapsed=time.perf_counter_ns()-start
        print("QEPIC_SCALABLE_6000_REPORTS_NS",elapsed,flush=True)
        votes={str(i):1 if i%2==0 else -1 for i in range(10000)}
        required=[(str(i),str(i+1)) for i in range(0,10000,2)]
        got=scalable_partition_bounds(votes,must_link=required)
        self.assertTrue(got["exact"])
        self.assertEqual(got["contracted_units"],5000)
        self.assertEqual(got["admissible_partitions"],1)
        self.assertEqual((got["lower_margin"],got["upper_margin"]),(0,0))

    def test_dense_twelve_and_conservative_fallback(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        import time
        votes={str(i):1 for i in range(12)}
        edges=list(itertools.combinations(votes,2))
        start=time.perf_counter_ns()
        got=scalable_partition_bounds(votes,possible_link=edges)
        self.assertTrue(got["exact"])
        self.assertEqual(got["admissible_partitions"],4213597)
        self.assertEqual((got["lower_margin"],got["upper_margin"]),(1,12))
        print("QEPIC_SCALABLE_DENSE12_NS",time.perf_counter_ns()-start,
              "STATES",got["components"][0]["states"],flush=True)
        large={str(i):1 if i%2==0 else -1 for i in range(100)}
        edges=[(str(i),str(i+1)) for i in range(99)]
        outer=scalable_partition_bounds(large,possible_link=edges)
        self.assertFalse(outer["exact"])
        self.assertIsNone(outer["admissible_partitions"])
        self.assertEqual((outer["lower_margin"],outer["upper_margin"]),(-50,50))
        self.assertIsNone(outer["minimum_partition"])
        with self.assertRaises(ValueError):
            scalable_partition_bounds(large,must_link=edges,cannot_link=[("0","99")])

if __name__=="__main__":
    unittest.main()
