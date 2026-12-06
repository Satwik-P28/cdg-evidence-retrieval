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
        outer=scalable_partition_bounds(large,possible_link=edges+[("0","99")])
        self.assertFalse(outer["exact"])
        self.assertIsNone(outer["admissible_partitions"])
        self.assertEqual((outer["lower_margin"],outer["upper_margin"]),(-50,50))
        self.assertIsNone(outer["minimum_partition"])
        with self.assertRaises(ValueError):
            scalable_partition_bounds(large,must_link=edges,cannot_link=[("0","99")])



class IncrementalPartitionContracts(unittest.TestCase):
    @staticmethod
    def same_result(a,b):
        omit={"reused_exact_components","solved_exact_components"}
        return {k:v for k,v in a.items() if k not in omit} == {
            k:v for k,v in b.items() if k not in omit}

    def test_random_mutation_sequence_matches_cold_recompute(self):
        from cdg.hecg.epistemic import PartitionComponentCache, scalable_partition_bounds
        rng=random.Random(621210)
        cache=PartitionComponentCache(64)
        votes={str(i):rng.choice((-1,1)) for i in range(24)}
        required=set();possible=set();forbidden=set()
        checked=rejected=0
        for t in range(1600):
            keys=sorted(votes)
            action=rng.randrange(8)
            if action==0 and len(keys)>1:
                item=rng.choice(keys)
                del votes[item]
                for edges in (required,possible,forbidden):
                    edges.difference_update([e for e in edges if item in e])
            elif action==1 and len(keys)<36:
                votes[f"new-{t}"]=rng.choice((-1,1))
            elif action==2:
                item=rng.choice(keys)
                votes[item]*=-1
            elif len(keys)>=2:
                edge=tuple(sorted(rng.sample(keys,2)))
                edges=rng.choice((required,possible,forbidden))
                if edge in edges: edges.remove(edge)
                elif action==3 and edges:
                    edges.remove(rng.choice(sorted(edges)))
                else: edges.add(edge)
            kwargs=dict(must_link=sorted(required),possible_link=sorted(possible),
                        cannot_link=sorted(forbidden),threshold=rng.randrange(1,6),
                        reliability=rng.choice((0.6,0.75,0.9)),exact_component_cap=6)
            try:
                cold=scalable_partition_bounds(votes,**kwargs)
            except ValueError:
                with self.assertRaises(ValueError):
                    scalable_partition_bounds(votes,component_cache=cache,**kwargs)
                rejected+=1
            else:
                warm=scalable_partition_bounds(votes,component_cache=cache,**kwargs)
                self.assertTrue(self.same_result(cold,warm))
                checked+=1
            self.assertLessEqual(len(cache._entries),64)
        self.assertGreater(checked,100)
        self.assertGreater(cache.hits,0)
        self.assertGreater(cache.evictions,0)
        print("QEPIC_INCREMENTAL_MUTATIONS",checked,"REJECTED",rejected,
              "HITS",cache.hits,"MISSES",cache.misses,"EVICTIONS",cache.evictions,flush=True)

    def test_component_merge_split_and_conflict_revalidation(self):
        from cdg.hecg.epistemic import PartitionComponentCache, scalable_partition_bounds
        cache=PartitionComponentCache(32)
        votes={str(i):1 for i in range(12)}
        links=[(str(g+i),str(g+j)) for g in (0,4,8)
               for i,j in itertools.combinations(range(4),2)]
        first=scalable_partition_bounds(votes,possible_link=links,component_cache=cache)
        self.assertEqual(first["solved_exact_components"],3)
        again=scalable_partition_bounds(votes,possible_link=list(reversed(links)),component_cache=cache)
        self.assertEqual(again["reused_exact_components"],3)
        self.assertTrue(self.same_result(first,again))
        merged=scalable_partition_bounds(votes,possible_link=links+[("0","4")],component_cache=cache)
        self.assertEqual(merged["reused_exact_components"],1)
        self.assertEqual(merged["solved_exact_components"],1)
        split=scalable_partition_bounds(votes,possible_link=links,component_cache=cache)
        self.assertEqual(split["reused_exact_components"],3)
        self.assertTrue(self.same_result(split,first))
        changed=scalable_partition_bounds(votes,possible_link=links,cannot_link=[("0","1")],
                                          component_cache=cache)
        self.assertEqual(changed["reused_exact_components"],2)
        self.assertEqual(changed["solved_exact_components"],1)
        with self.assertRaises(ValueError):
            scalable_partition_bounds(votes,must_link=[("0","1")],cannot_link=[("0","1")],
                                      component_cache=cache)
        # Caller-mutated returned structures must not poison immutable entries.
        again["minimum_partition"].clear()
        again["components"][0]["lower"]=999
        self.assertTrue(self.same_result(first,scalable_partition_bounds(
            votes,possible_link=links,component_cache=cache)))

    def test_incremental_6000_reports_paired_timing(self):
        from cdg.hecg.epistemic import PartitionComponentCache, scalable_partition_bounds
        import time, statistics
        votes={f"{g}:{i}":1 for g in range(1000) for i in range(6)}
        edges=[(f"{g}:{i}",f"{g}:{j}") for g in range(1000)
               for i,j in itertools.combinations(range(6),2)]
        cache=PartitionComponentCache(1024)
        start=time.perf_counter_ns()
        first=scalable_partition_bounds(votes,possible_link=edges,component_cache=cache)
        initial=time.perf_counter_ns()-start
        self.assertEqual(first["solved_exact_components"],1000)
        rows=[]
        for t in range(12):
            votes[f"{t}:0"]=-1
            arms=[("cold",None),("cached",cache)]
            if t%2: arms.reverse()
            results={};times={}
            for name,active in arms:
                start=time.perf_counter_ns()
                results[name]=scalable_partition_bounds(votes,possible_link=edges,
                                                        component_cache=active)
                times[name]=time.perf_counter_ns()-start
            self.assertTrue(self.same_result(results["cold"],results["cached"]))
            self.assertEqual(results["cached"]["reused_exact_components"],999)
            self.assertEqual(results["cached"]["solved_exact_components"],1)
            rows.append(times)
        print("QEPIC_INCREMENTAL_6000",{"initial_ns":initial,
              "paired_updates":len(rows),"cold_median_ns":statistics.median(x["cold"] for x in rows),
              "cached_median_ns":statistics.median(x["cached"] for x in rows),
              "median_paired_speedup":statistics.median(x["cold"]/x["cached"] for x in rows),
              "rows":rows},flush=True)

    def test_uniform_large_component_outer_bound(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        for sign in (1,-1):
            votes={str(i):sign for i in range(100)}
            edges=[(str(i),str(i+1)) for i in range(99)]
            result=scalable_partition_bounds(votes,possible_link=edges+[("0","99")])
            self.assertFalse(result["exact"])
            self.assertEqual((result["lower_margin"],result["upper_margin"]),
                             (1,100) if sign==1 else (-100,-1))



class TreePartitionContracts(unittest.TestCase):
    def test_tree_dp_against_independent_edge_cut_oracle(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        rng=random.Random(621211)
        for trial in range(1200):
            n=rng.randrange(2,10)
            ids=[str(i) for i in range(n)]
            edges=[(ids[i],ids[rng.randrange(i)]) for i in range(1,n)]
            votes={i:rng.choice((-1,1)) for i in ids}
            required=[]
            for i in ids:
                if rng.random()<0.2:
                    duplicate="mixed-"+i
                    votes[duplicate]=-votes[i]
                    required.append((i,duplicate))
            margins=[]
            for mask in range(1<<len(edges)):
                blocks=[{i} for i in votes]
                for a,b in required+[edge for j,edge in enumerate(edges) if mask&(1<<j)]:
                    first=next(s for s in blocks if a in s)
                    second=next(s for s in blocks if b in s)
                    if first is not second:
                        blocks.remove(second)
                        first.update(second)
                margins.append(sum(next(iter(signs)) for s in blocks
                                   if len(signs:={votes[i] for i in s})==1))
            result=scalable_partition_bounds(votes,must_link=required,
                                            possible_link=edges,exact_component_cap=0)
            self.assertTrue(result["exact"])
            self.assertEqual(result["components"][0]["mode"],"exact_tree_dp")
            self.assertEqual(result["admissible_partitions"],len(margins))
            self.assertEqual((result["lower_margin"],result["upper_margin"]),
                             (min(margins),max(margins)))
            # The independently coded subset solver must agree too.
            reference=scalable_partition_bounds(votes,must_link=required,possible_link=edges)
            self.assertEqual(result["admissible_partitions"],reference["admissible_partitions"])
            self.assertEqual(result["lower_margin"],reference["lower_margin"])
            self.assertEqual(result["upper_margin"],reference["upper_margin"])
            for name,expected in (("minimum_partition",min(margins)),
                                  ("maximum_partition",max(margins))):
                blocks=result[name]
                self.assertEqual(sorted(i for block in blocks for i in block),sorted(votes))
                owners={i:j for j,block in enumerate(blocks) for i in block}
                self.assertTrue(all(owners[a]==owners[b] for a,b in required))
                allowed=set(map(frozenset,required+edges))
                actual=0
                for block in blocks:
                    seen={block[0]}
                    while True:
                        expanded=seen|{b for a in seen for b in block
                                       if frozenset((a,b)) in allowed}
                        if expanded==seen: break
                        seen=expanded
                    self.assertEqual(seen,set(block))
                    signs={votes[i] for i in block}
                    actual+=next(iter(signs)) if len(signs)==1 else 0
                self.assertEqual(actual,expected)
        print("QEPIC_TREE_ORACLE_CASES",1200,flush=True)

    def test_large_connected_trees(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        import time
        n=10000
        ids=[str(i) for i in range(n)]
        path=[(ids[i-1],ids[i]) for i in range(1,n)]
        star=[(ids[0],ids[i]) for i in range(1,n)]
        for name,edges,votes,expected in (
            ("uniform_path",path,{i:1 for i in ids},(1,n)),
            ("mixed_star",star,{i:(-1 if i=="0" else 1) for i in ids},(0,n-2)),
        ):
            start=time.perf_counter_ns()
            result=scalable_partition_bounds(votes,possible_link=edges)
            elapsed=time.perf_counter_ns()-start
            self.assertTrue(result["exact"])
            self.assertEqual(result["admissible_partitions"],1<<(n-1))
            self.assertEqual((result["lower_margin"],result["upper_margin"]),expected)
            self.assertLessEqual(result["components"][0]["states"],4*n)
            print("QEPIC_TREE_LARGE",name,"REPORTS",n,"NS",elapsed,
                  "STATES",result["components"][0]["states"],flush=True)
        # A nonlocal forbidden edge invalidates the unconstrained tree DP.
        # The fallback must not return an exact count or attaining witness.
        result=scalable_partition_bounds({i:1 for i in ids[:100]},
            possible_link=path[:99],cannot_link=[("0","99")])
        self.assertFalse(result["exact"])
        self.assertIsNone(result["minimum_partition"])
        self.assertEqual((result["lower_margin"],result["upper_margin"]),(1,100))



class UnicyclicPartitionContracts(unittest.TestCase):
    def test_cycle_extrema_and_unique_counts_against_edge_subset_oracle(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        rng=random.Random(621212)
        for trial in range(1000):
            n=rng.randrange(3,10)
            ids=[str(i) for i in range(n)]
            edges=[(ids[i],ids[rng.randrange(i)]) for i in range(1,n)]
            existing=set(map(frozenset,edges))
            options=[e for e in itertools.combinations(ids,2) if frozenset(e) not in existing]
            edges.append(rng.choice(options))
            votes={i:rng.choice((-1,1)) for i in ids}
            required=[]
            for i in ids:
                if rng.random()<0.2:
                    duplicate="mixed-"+i
                    votes[duplicate]=-votes[i]
                    required.append((i,duplicate))
            partitions=set()
            for mask in range(1<<len(edges)):
                blocks=[{i} for i in votes]
                for a,b in required+[e for j,e in enumerate(edges) if mask&(1<<j)]:
                    x=next(s for s in blocks if a in s)
                    y=next(s for s in blocks if b in s)
                    if x is not y:
                        blocks.remove(y);x.update(y)
                partitions.add(tuple(sorted(tuple(sorted(s)) for s in blocks)))
            def margin(part):
                return sum(next(iter(signs)) for block in part
                           if len(signs:={votes[i] for i in block})==1)
            values=[margin(part) for part in partitions]
            got=scalable_partition_bounds(votes,must_link=required,
                                         possible_link=edges,exact_component_cap=0)
            self.assertTrue(got["exact"])
            self.assertEqual(got["components"][0]["mode"],"exact_unicyclic_dp")
            self.assertEqual(got["admissible_partitions"],len(partitions))
            self.assertEqual((got["lower_margin"],got["upper_margin"]),(min(values),max(values)))
            ref=scalable_partition_bounds(votes,must_link=required,possible_link=edges)
            self.assertEqual(got["admissible_partitions"],ref["admissible_partitions"])
            self.assertEqual(got["lower_margin"],ref["lower_margin"])
            self.assertEqual(got["upper_margin"],ref["upper_margin"])
            for key,expected in (("minimum_partition",min(values)),("maximum_partition",max(values))):
                witness=tuple(sorted(got[key]))
                self.assertIn(witness,partitions)
                self.assertEqual(margin(witness),expected)
        print("QEPIC_UNICYCLIC_ORACLE_CASES",1000,flush=True)

    def test_large_short_cycle_with_attached_tree(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        import time
        n=10000
        ids=[str(i) for i in range(n)]
        edges=[(ids[i-1],ids[i]) for i in range(1,n)]+[("0","2")]
        votes={i:1 for i in ids}
        start=time.perf_counter_ns()
        result=scalable_partition_bounds(votes,possible_link=edges)
        elapsed=time.perf_counter_ns()-start
        self.assertTrue(result["exact"])
        self.assertEqual(result["components"][0]["cycle_size"],3)
        self.assertEqual(result["admissible_partitions"],5<<(n-3))
        self.assertEqual((result["lower_margin"],result["upper_margin"]),(1,n))
        self.assertEqual(len(result["minimum_partition"]),1)
        self.assertEqual(len(result["maximum_partition"]),n)
        print("QEPIC_UNICYCLIC_LARGE",n,"NS",elapsed,
              "STATES",result["components"][0]["states"],flush=True)

    def test_cycle_limits_and_nonlocal_conflicts_fail_closed(self):
        from cdg.hecg.epistemic import scalable_partition_bounds
        ids=[str(i) for i in range(40)]
        votes={i:1 for i in ids}
        cycle=list(zip(ids,ids[1:]+ids[:1]))
        result=scalable_partition_bounds(votes,possible_link=cycle)
        self.assertFalse(result["exact"])
        self.assertIsNone(result["admissible_partitions"])
        self.assertEqual((result["lower_margin"],result["upper_margin"]),(1,40))
        edges=list(zip(ids,ids[1:]))+[("0","2")]
        result=scalable_partition_bounds(votes,possible_link=edges,
                                         cannot_link=[("0","39")])
        self.assertFalse(result["exact"])
        self.assertIsNone(result["minimum_partition"])
        result=scalable_partition_bounds(votes,possible_link=edges+[("3","5")])
        self.assertFalse(result["exact"])

if __name__=="__main__":
    unittest.main()
