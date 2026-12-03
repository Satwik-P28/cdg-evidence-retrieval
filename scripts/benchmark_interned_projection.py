#!/usr/bin/env python3
"""Development-only paired full-cost evaluation of exact column interning.

No holdout, retrieval-speed claim, or threshold retrofitting. Correctness
is checked separately against the frozen scalar engine. Timing includes
cache construction and all queries, excludes the oracle; memory is peak
Python-traced allocation in a separate run, not process RSS.
"""
import argparse
import gc
import hashlib
import itertools
import json
import platform
from pathlib import Path
import random
import statistics
import struct
import time
import tracemalloc

import memoized_selector_search as prior
from subtree_projection_experiment import ProjectionCache, bits


def const_bits(value):
    return struct.pack(">d",float(value))


class ExactPerKernel(ProjectionCache):
    def key(self,k,t):
        if t[0]=="f":
            return (k,"f",t[1])
        if t[0]=="c":
            return (k,"c",const_bits(t[1]))
        return (k,t[0],self.key(k,t[1]),self.key(k,t[2]))


class InternedProjection(ProjectionCache):
    def __init__(self,features,cap=128):
        super().__init__(features,cap,True)
        # Intern exact byte strings, not hash values; dictionary equality
        # resolves hash collisions. Preserve row order and signed zero.
        pool={}
        self.columns={}
        self.ids={}
        self.empty_id=None
        for k,rows in enumerate(self.features):
            if not rows:
                if b"" not in pool:
                    pool[b""]=len(pool)
                self.empty_id=pool[b""]
                continue
            width=len(rows[0])
            if any(len(row)!=width for row in rows):
                raise ValueError("ragged evaluation domain")
            for f in range(width):
                values=tuple(row[f] for row in rows)
                raw=b"".join(const_bits(x) for x in values)
                idx=pool.setdefault(raw,len(pool))
                self.ids[k,f]=idx
                self.columns[k,f]=values
        # Raw byte keys are used during setup only; runtime IDs are exact
        # within this immutable snapshot and cannot escape the cache instance.

    def column(self,k,f):
        if not self.features[k]:
            return ()
        return self.columns[k,f]

    def key(self,k,t):
        if t[0]=="f":
            return ("f", self.empty_id if not self.features[k] else self.ids[k,t[1]])
        if t[0]=="c":
            return ("c",len(self.features[k]),const_bits(t[1]))
        return (t[0],self.key(k,t[1]),self.key(k,t[2]))


ARMS={"per_kernel":ExactPerKernel,"projected":ProjectionCache,"interned":InternedProjection}


def correctness(engine):
    domains=((),((1.0,-0.0),),((1.0,0.0),(2.0,-0.0)),
             ((1.0,0.0),(2.0,-0.0)))
    expressions=(("c",2),("f",0),("f",1),("+",("c",2),("c",3)),
                 ("*",("f",0),("+",("c",2),("c",3))),("min",("f",1),("c",-0.0)))
    checked=0
    for order in (range(len(domains)),reversed(range(len(domains)))):
        cache=InternedProjection(domains,8)
        for k in order:
            for t in expressions:
                assert bits(cache.vector(k,t))==bits(tuple(engine.ev(t,row) for row in domains[k]))
                checked+=1
    # Repeated same-kernel constants that compare equal as Python floats
    # must not collapse IEEE +0/-0; differing columns must not alias.
    for factory in ARMS.values():
        cache=factory(domains,8)
        for t in (("c",0.0),("c",-0.0),("c",0.0)):
            assert bits(cache.vector(1,t))==bits(tuple(engine.ev(t,row) for row in domains[1]))
            checked+=1
    cache=InternedProjection(domains,8)
    assert cache.key(1,("c",2))!=cache.key(2,("c",2))
    assert cache.key(2,("f",0))==cache.key(3,("f",0))
    assert cache.key(1,("f",1))!=cache.key(2,("f",1))
    return checked


def run(factory,features,queries):
    cache=factory(features,128)
    total=0
    for k,t in queries:
        total+=len(cache.vector(k,t))
    return total,cache.ops,cache.hits


def workload(engine,rows,shared):
    features=tuple(tuple((float(i+k),float(i%3 if shared else i%3+k),
                          (-0.0 if i%2 else 0.0) if shared else float(k))
                         for i in range(rows+k%2)) for k in range(3))
    leaves=(("f",0),("f",1),("f",2),("c",1),("c",2),("c",-0.0),("c",0.0))
    trees=tuple((op,x,y) for op in engine.OPS for x,y in itertools.product(leaves,repeat=2))
    queries=tuple((k,t) for t in trees for k in range(len(features)))
    return features,queries


def block(engine,rows,shared,seed,reps):
    features,queries=workload(engine,rows,shared)
    total=sum(len(features[k]) for k,t in queries)
    # Frozen oracle check precedes timing and is not included in it.
    for name,factory in ARMS.items():
        cache=factory(features,128)
        for k,t in queries:
            assert bits(cache.vector(k,t))==bits(tuple(engine.ev(t,row) for row in features[k])),(name,k,t)
    rng=random.Random(seed)
    samples=[]
    for rep in range(reps):
        order=list(ARMS)
        rng.shuffle(order)
        record={"rep":rep,"order":order,"arms":{}}
        for name in order:
            gc.collect()
            start=time.perf_counter_ns()
            consumed,ops,hits=run(ARMS[name],features,queries)
            elapsed=time.perf_counter_ns()-start
            assert consumed==total and elapsed>0
            record["arms"][name]={"ns":elapsed,"binary_ops":ops,"hits":hits}
        samples.append(record)
    memory={}
    for name,factory in ARMS.items():
        gc.collect()
        tracemalloc.start()
        try:
            consumed,_,_=run(factory,features,queries)
            _,peak=tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert consumed==total
        memory[name]=peak
    ratios=[r["arms"]["per_kernel"]["ns"]/r["arms"]["interned"]["ns"] for r in samples]
    # Paired bootstrap over blocks, descriptive only (one process/runner).
    boot=random.Random(seed+1)
    medians=sorted(statistics.median(boot.choices(ratios,k=len(ratios))) for _ in range(2000))
    return {"rows":rows,"shared":shared,"queries":len(queries),"seed":seed,"samples":samples,
            "scalar_vectors_checked":len(queries)*len(ARMS),
            "input_sha256":hashlib.sha256(repr((features,queries)).encode()).hexdigest(),
            "peak_python_bytes":memory,"paired_speedup_median":statistics.median(ratios),
            "descriptive_bootstrap_95pct":[medians[49],medians[1949]]}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    engine=prior.load_engine(a.engine)
    checks=correctness(engine)
    report={"scope":"synthetic development; setup-inclusive, oracle-excluded; one runner",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
            "python":platform.python_version(),"platform":platform.platform(),
            "controls":checks,"mismatches":0,"blocks":[block(engine,rows,shared,seed,12)
                for rows,shared,seed in ((8,True,292),(128,True,701),(128,False,20261203))]}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"controls":checks,"mismatches":0,"blocks":[
        {k:v for k,v in b.items() if k!="samples"} for b in report["blocks"]]},sort_keys=True))


if __name__=="__main__":
    main()
