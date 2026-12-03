#!/usr/bin/env python3
"""Exact in-process score reuse for the pinned R292 selector experiment.

No persistent score cache: measured cost calibration changes between runners.
Preserve the search trajectory, budget, all scoring attempts and exact results.
"""
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import statistics
import sys
import time

PINNED_SHA="013a618e28d63f3b575c23d73d852614e2eb78ba"
METHODS=("random","greedy","gp","bandit")

def load_engine(path):
    spec=importlib.util.spec_from_file_location("pinned_selector_engine",path.resolve())
    engine=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine

class ScoreReuse:
    def __init__(self,original):
        self.original=original
        self.instances=None
        self.cache={}
        self.calls=self.hits=self.computations=0

    def __call__(self,candidate,instances):
        # Object identity is safe only within a frozen campaign. Never retain
        # scores across datasets, calibrations, runs or in-place mutations.
        if self.instances is None:
            self.instances=instances
        if instances is not self.instances:
            raise ValueError("score cache must not cross instance collections")
        key=json.dumps(candidate,separators=(",",":"),allow_nan=False)
        self.calls+=1
        if key in self.cache:
            self.hits+=1
            r=self.cache[key]
        else:
            self.computations+=1
            r=self.original(candidate,instances)
            self.cache[key]=r
        return {**r,"picks":list(r["picks"])}

def install(engine):
    original=engine.search
    scorer=ScoreReuse(engine.evaluate)
    def search(instances,method,budget,rng,ledger,tag):
        evaluate=engine.evaluate
        engine.evaluate=scorer
        try:
            return original(instances,method,budget,rng,ledger,tag)
        finally:
            engine.evaluate=evaluate
    engine.search=search
    return scorer

def search_suite(engine,instances,seed,budget,cache):
    ledger=[]
    winners=[]
    old=engine.search
    memo=install(engine) if cache else None
    try:
        start=time.perf_counter_ns()
        for method in METHODS:
            cand,used=engine.search(instances,method,budget,random.Random(seed),ledger,"dev-"+method)
            assert used==budget
            winners.append(cand)
        elapsed=time.perf_counter_ns()-start
    finally:
        engine.search=old
    return winners,ledger,elapsed,memo

def validate(engine,out):
    bench=json.loads(gzip.open(engine.BENCH/"bench.json.gz").read())
    unit={"primal":100.0,"differential":120.0,"dual":50.0}
    fixed={"primal":40.0,"differential":90.0,"dual":60.0}
    instances,failures=engine.build_instances(bench["dev"],unit,fixed)
    assert instances and not failures
    rows=[]
    for i,seed in enumerate((292,701,20261202)):
        # Alternating order mitigates simple first-run bias. Same fixed-cost
        # model, seed and budget for both arms. Timing is search phase only.
        results={}
        for cached in ((False,True) if i%2==0 else (True,False)):
            results[cached]=search_suite(engine,instances,seed,80,cached)
        baseline,actual=results[False],results[True]
        assert baseline[:2]==actual[:2],"changed search trajectory or score"
        memo=actual[3]
        assert memo.calls==len(actual[1])==320
        assert memo.computations+memo.hits==memo.calls
        assert memo.computations==len({r[1] for r in actual[1]})
        rows.append({"seed":seed,"attempts":memo.calls,"actual_scores":memo.computations,
                     "cache_hits":memo.hits,"baseline_ns":baseline[2],"cached_ns":actual[2],
                     "search_speedup":baseline[2]/actual[2],
                     "identical_winners_and_attempt_ledger":True})
    assert sum(r["cache_hits"] for r in rows)>0,"vacuous memoization test"
    out.mkdir(parents=True,exist_ok=True)
    report={"scope":"development modeled-cost search; same runner, no retrieval speedup or new algorithm claim",
            "instances":len(instances),"fixed_unit_ns":unit,"fixed_ns":fixed,"pairs":rows,
            "median_search_speedup":statistics.median(r["search_speedup"] for r in rows)}
    (out/"memoization-validation.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--validate",action="store_true")
    p.add_argument("--seed",type=int)
    p.add_argument("--budget",type=int,default=80)
    a=p.parse_args()
    engine=load_engine(a.engine)
    if a.validate:
        validate(engine,a.out)
        return 0
    if a.seed is None: p.error("--seed required")
    memo=install(engine)
    sys.argv=[str(a.engine),"--seed",str(a.seed),"--budget",str(a.budget)]
    rc=engine.main()
    assert memo.calls==4*a.budget and memo.computations+memo.hits==memo.calls
    a.out.mkdir(parents=True,exist_ok=True)
    report={"scope":"one frozen in-process development calibration",
            "attempts":memo.calls,"actual_scores":memo.computations,"cache_hits":memo.hits,
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest()}
    (a.out/"memoization.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))
    return rc

if __name__=="__main__": raise SystemExit(main())
