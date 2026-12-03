"""Isolated development experiment, no production or holdout changes.
Hypothesis: exact ordered subtree reuse across kernels reduces arithmetic work
when referenced feature columns are identical. No speed claim from work counts.
Protocol: exhaustive depth-one grammar on synthetic finite inputs, seed-free;
zero oracle mismatches, >=20% fewer binary operations than whole-tree reuse.
Stop after fixed enumeration; negative control changes units across kernels.
Run: python scripts/subtree_projection_experiment.py --engine experiments/round-292/engine.py
Use frozen engine checkout 013a618e28d63f3b575c23d73d852614e2eb78ba.
"""
import argparse
from collections import OrderedDict
import hashlib
import itertools
import json
import math
from pathlib import Path
import struct
import time
import memoized_selector_search as prior

class ProjectionCache:
    def __init__(self, features, cap=128, project=True):
        self.features = tuple(tuple(tuple(float(v) for v in row) for row in rows)
                              for rows in features)
        self.cap = cap
        self.project = project
        self.cache = OrderedDict()
        self.ops = self.hits = 0

    def column(self, k, f):
        return tuple(row[f] for row in self.features[k])

    def key(self, k, t):
        if not self.project:
            return (k, t)
        # Exact ordered structure and bitwise feature identity, not a hash.
        if t[0] == "f":
            return ("f", tuple(struct.pack(">d", v) for v in self.column(k,t[1])))
        if t[0] == "c":
            return ("c", struct.pack(">d", float(t[1])))
        return (t[0], self.key(k,t[1]), self.key(k,t[2]))

    def vector(self, k, t):
        key = self.key(k,t)
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        op = t[0]
        if op == "f":
            out = self.column(k,t[1])
        elif op == "c":
            out = (float(t[1]),)*len(self.features[k])
        else:
            a,b = self.vector(k,t[1]),self.vector(k,t[2])
            fn = {"+":lambda x,y:x+y,"-":lambda x,y:x-y,
                  "*":lambda x,y:x*y,"min":lambda x,y:x if x<y else y,
                  "max":lambda x,y:x if x>y else y}[op]
            out = tuple(fn(x,y) for x,y in zip(a,b))
            self.ops += len(out)
        self.cache[key] = out
        if len(self.cache)>self.cap:
            self.cache.popitem(last=False)
        return out

def bits(xs):
    return tuple(struct.pack(">d",x) for x in xs)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    a=p.parse_args()
    engine=prior.load_engine(a.engine)
    features=tuple(tuple((float(i+k),float(i%3),-0.0 if i%2 else 0.0)
                         for i in range(8)) for k in range(3))
    leaves=(("f",0),("f",1),("f",2),("c",1),("c",2))
    trees=tuple((op,x,y) for op in engine.OPS for x,y in itertools.product(leaves,repeat=2))
    queries=tuple((k,t) for t in trees for k in range(3))
    baseline=ProjectionCache(features,128,False)
    candidate=ProjectionCache(features,128,True)
    # Whole-tree cache is a stronger relevant comparator than uncached only;
    # all queries here are unique (kernel,tree) pairs.
    whole_ops=sum(len(features[k]) for k,t in queries)
    for cache in (baseline,candidate):
        start=time.perf_counter_ns()
        for k,t in queries:
            expected=tuple(engine.ev(t,row) for row in features[k])
            assert bits(cache.vector(k,t))==bits(expected),(k,t)
        print(json.dumps({"projection":cache.project,"binary_ops":cache.ops,
                          "hits":cache.hits,"oracle_inclusive_ns":time.perf_counter_ns()-start}))
    assert candidate.key(0,("f",0))!=candidate.key(1,("f",0))
    assert candidate.key(0,("f",1))==candidate.key(1,("f",1))
    print(json.dumps({"queries":len(queries),"whole_tree_binary_ops":whole_ops,
                      "candidate_binary_ops":candidate.ops,
                      "threshold_met":candidate.ops<=0.8*whole_ops,
                      "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
                      "input_sha256":hashlib.sha256(repr(features).encode()).hexdigest(),
                      "scope":"synthetic finite validation only; timing includes oracle"}))
if __name__=="__main__":
    main()
