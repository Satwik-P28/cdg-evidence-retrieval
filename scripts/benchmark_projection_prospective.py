#!/usr/bin/env python3
"""Predeclared fresh synthetic workload, not external confirmation.
Fixed candidate, 3 workloads, 9 paired blocks each, separate memory pass.
Compare original exact per-kernel and prepared per-kernel competitors.
No adaptive retuning or use of exposed corpus/holdout. Report negative arms.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import random
import statistics
import time
import tracemalloc

import memoized_selector_search as prior
from benchmark_interned_projection import ExactPerKernel, InternedProjection, bits, run

class PreparedPerKernel(ExactPerKernel):
    def __init__(self, features, cap=128):
        super().__init__(features,cap,False)
        self.columns={(k,j):tuple(row[j] for row in rows)
                      for k,rows in enumerate(self.features) if rows
                      for j in range(len(rows[0]))}
    def column(self,k,f):
        return () if not self.features[k] else self.columns[k,f]

ARMS={"per_kernel":ExactPerKernel,"prepared":PreparedPerKernel,"interned":InternedProjection}
DESIGNS=((8201,8,True,False),(8202,96,True,True),(8203,96,False,True))
REPS=9

def workload(ops, seed, n, shared, variable):
    rng=random.Random(seed)
    rows=[]
    for k in range(4):
        size=n+(k%2)*3 if variable else n
        rows.append(tuple((float(rng.randrange(-8,9)), float(i%7 if shared else (i%7)+8*k),
                           (-0.0 if i%2 else 0.0) if shared else float(k+1),
                           float(rng.randrange(-4,5))) for i in range(size)))
    leaves=[("f",i) for i in range(4)]+[("c",x) for x in (-1.0,0.0,-0.0,1.0,2.0)]
    def tree(depth):
        if depth==0 or rng.random()<0.22:
            return rng.choice(leaves)
        return (rng.choice(ops),tree(depth-1),tree(depth-1))
    # Repeated subtrees and depths 2/3/4, repeated queries plus cache pressure.
    pool=[tree(2) for _ in range(40)]
    expr=[(rng.choice(ops),rng.choice(pool),tree(2+(i%2))) for i in range(96)]
    expr+=expr[::4]
    queries=[(k,t) for t in expr for k in range(len(rows))]
    rng.shuffle(queries)
    return tuple(rows),tuple(queries)

def evaluate(engine,design):
    seed,n,shared,variable=design
    f,q=workload(engine.OPS,seed,n,shared,variable)
    expected=sum(len(f[k]) for k,t in q)
    for factory in ARMS.values():
        cache=factory(f,128)
        for k,t in q:
            assert bits(cache.vector(k,t))==bits(tuple(engine.ev(t,row) for row in f[k])),(k,t)
    rng=random.Random(seed+10000); samples=[]
    for i in range(REPS):
        order=list(ARMS);rng.shuffle(order);record={}
        for a in order:
            gc.collect();t0=time.perf_counter_ns()
            consumed,ops,hits=run(ARMS[a],f,q)
            ns=time.perf_counter_ns()-t0
            assert consumed==expected and ns>0
            record[a]={"ns":ns,"ops":ops,"hits":hits}
        samples.append({"block":i,"order":order,"arms":record})
    memory={}
    for a,factory in ARMS.items():
        gc.collect();tracemalloc.start()
        try:
            consumed,_,_=run(factory,f,q)
            assert consumed==expected
            _,peak=tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        memory[a]=peak
    ratios={a:statistics.median(s["arms"][a]["ns"]/s["arms"]["interned"]["ns"]
                 for s in samples) for a in ("per_kernel","prepared")}
    # Prespecified conservative screening rule. Failing it is a negative result,
    # not a failed CI job or reason to replace the workload.
    screen=min(ratios.values())>=1.05 and memory["interned"]<=1.10*min(memory[a] for a in ratios)
    return {"design":design,"rows":[len(x) for x in f],"queries":len(q),
            "input_sha256":hashlib.sha256(repr((f,q)).encode()).hexdigest(),
            "scalar_vectors_checked":len(q)*len(ARMS),"samples":samples,
            "peak_python_bytes":memory,"paired_speedup_medians":ratios,
            "screen_5pct_speed_10pct_memory":screen}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();engine=prior.load_engine(a.engine)
    blocks=[evaluate(engine,d) for d in DESIGNS]
    out={"scope":"fresh synthetic development workloads; no generalization to real retrieval",
         "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
         "mismatches":0,"blocks":blocks,
         "all_screened":all(b["screen_5pct_speed_10pct_memory"] for b in blocks)}
    a.out.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"all_screened":out["all_screened"],"mismatches":0,
                      "blocks":[{k:v for k,v in b.items() if k!="samples"} for b in blocks]},sort_keys=True))

if __name__=="__main__":
    main()
