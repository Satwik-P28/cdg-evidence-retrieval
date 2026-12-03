#!/usr/bin/env python3
"""Development experiment: exact bounded kernel-vector reuse in R292.

Each candidate has three separable pure prediction trees. A vector is keyed by
(kernel index, exact tree) within ONE frozen feature/cost snapshot. No
persistent scores, reassociation, approximations or held-out access.
"""
import argparse
from array import array
from collections import OrderedDict
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import time
import memoized_selector_search as prior

class VectorEvaluator:
    def __init__(self, engine, instances, max_vectors=128):
        if not instances or max_vectors < 3:
            raise ValueError("nonempty frozen instances and >=3 vectors required")
        self.engine = engine
        self.instances = instances
        self.features = tuple(tuple(tuple(engine.features_for(i,k)) for i in instances) for k in range(3))
        self.regret = tuple(tuple(i["costs"][k]/min(i["costs"]) for k in range(3)) for i in instances)
        self.max_vectors = max_vectors
        self.cache = OrderedDict()
        self.requests = self.computed = self.evictions = self.scalar_calls = 0

    def vector(self, k, tree):
        key = (k, json.dumps(tree,separators=(",",":"),allow_nan=False))
        self.requests += 1
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        values = array("d")
        for x in self.features[k]:
            p = self.engine.ev(tree,x)
            values.append(p if math.isfinite(p) and p > 0 else math.inf)
        self.scalar_calls += len(values)
        self.computed += 1
        self.cache[key] = values
        if len(self.cache) > self.max_vectors:
            self.cache.popitem(last=False)
            self.evictions += 1
        return values

    def __call__(self, cand, instances):
        if instances is not self.instances:
            raise ValueError("vector evaluator cannot cross frozen instance snapshots")
        vectors = [self.vector(k,tree) for k,tree in enumerate(cand)]
        regrets, picks = [], [0,0,0]
        for idx, values in enumerate(zip(*vectors)):
            k = min(range(3),key=lambda k:(values[k],k))
            picks[k] += 1
            regrets.append(self.regret[idx][k])
        # Same summation order, percentile, tie breaking and candidate size.
        return {"mean_regret":sum(regrets)/len(regrets),
                "p95_regret":self.engine.percentile(regrets,95),
                "max_regret":max(regrets),"picks":picks,
                "size":self.engine.candidate_size(cand)}

def vector_suite(engine, instances, seed, budget, cap):
    start=time.perf_counter_ns()
    evaluator=VectorEvaluator(engine,instances,cap)
    original=engine.evaluate
    engine.evaluate=evaluator
    try:
        winners,ledger=[],[]
        for method in prior.METHODS:
            cand,used=engine.search(instances,method,budget,random.Random(seed),ledger,"dev-"+method)
            assert used==budget
            winners.append(cand)
    finally:
        engine.evaluate=original
    elapsed=time.perf_counter_ns()-start
    assert evaluator.requests==3*len(ledger)
    assert evaluator.scalar_calls==evaluator.computed*len(instances)
    assert len(evaluator.cache)<=cap
    return winners,ledger,elapsed,evaluator

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--seed",type=int,action="append")
    p.add_argument("--cap",type=int,default=128)
    a=p.parse_args()
    if not 3<=a.cap<=128:p.error("cap must be 3..128")
    engine=prior.load_engine(a.engine)
    bench_path=engine.BENCH/"bench.json.gz"
    bench=json.loads(gzip.open(bench_path).read())
    instances,failures=engine.build_instances(bench["dev"],{"primal":100.0,"differential":120.0,"dual":50.0},
        {"primal":40.0,"differential":90.0,"dual":60.0})
    assert instances and not failures
    rows=[]
    # Fixed development-only comparison. Full evaluator is independent oracle.
    for seed in a.seed or [292,701,20261203]:
        results={}
        arms=["original","whole_candidate","kernel_vector"]
        random.Random(seed+14).shuffle(arms)
        for arm in arms:
            results[arm]=(vector_suite(engine,instances,seed,80,a.cap) if arm=="kernel_vector"
                          else prior.search_suite(engine,instances,seed,80,arm=="whole_candidate"))
        oracle,whole,vec=(results[k] for k in ("original","whole_candidate","kernel_vector"))
        assert oracle[:2]==whole[:2]==vec[:2],"changed search trajectory"
        ev=vec[3]
        # Also compare picks for every distinct full candidate; ledger alone
        # does not record the pick vector.
        fresh=VectorEvaluator(engine,instances,3)
        for tree in {r[1] for r in oracle[1]}:
            cand=json.loads(tree)
            assert engine.evaluate(cand,instances)==fresh(cand,instances)
        assert fresh.evictions>0
        try: fresh(cand,list(instances))
        except ValueError: pass
        else: raise AssertionError("cross-snapshot reuse accepted")
        rows.append({"seed":seed,"arm_order":arms,"attempts":len(oracle[1]),
            "original_ns":oracle[2],"whole_candidate_ns":whole[2],"kernel_vector_ns":vec[2],
            "requests":ev.requests,"vectors_computed":ev.computed,"evictions":ev.evictions,
            "scalar_tree_evaluations":ev.scalar_calls,"original_scalar_tree_evaluations":3*len(instances)*len(oracle[1]),
            "vector_payload_cap_bytes":a.cap*len(instances)*array("d").itemsize,
            "exact_winners_ledger_and_pick_counts":True})
    a.out.parent.mkdir(parents=True,exist_ok=True)
    report={"scope":"development modeled-cost evaluator experiment; no retrieval speedup or novelty claim",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
            "benchmark_sha256":hashlib.sha256(bench_path.read_bytes()).hexdigest(),
            "instances":len(instances),"max_cached_vectors":a.cap,"rows":rows}
    a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps(report,indent=2))

if __name__=="__main__": main()
