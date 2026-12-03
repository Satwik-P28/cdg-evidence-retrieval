#!/usr/bin/env python3
"""Bounded synthetic development diagnostic; no holdout or promotion screen."""
import argparse
import cProfile
import gc
import hashlib
import json
from pathlib import Path
import platform
import pstats
import random
import statistics
import time
import tracemalloc

import benchmark_projection_prospective as base
from benchmark_interned_projection import bits, run, correctness

DESIGN = (2026120315, 96, True, True)
REPS = 9

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    engine = base.prior.load_engine(a.engine)
    features, queries = base.workload(engine.OPS, *DESIGN)
    expected = sum(len(features[k]) for k,t in queries)
    controls = correctness(engine)
    checked = 0
    for name, factory in base.ARMS.items():
        cache = factory(features, 128)
        for k,t in queries:
            want = bits(tuple(engine.ev(t,row) for row in features[k]))
            if bits(cache.vector(k,t)) != want:
                raise AssertionError((name,k,t))
            checked += 1
    del cache
    rng = random.Random(DESIGN[0]+1)
    samples = []
    for i in range(REPS):
        order = list(base.ARMS)
        rng.shuffle(order)
        arms = {}
        for name in order:
            gc.collect()
            start = time.perf_counter_ns()
            result = run(base.ARMS[name], features, queries)
            elapsed = time.perf_counter_ns()-start
            if result[0] != expected:
                raise AssertionError(name)
            arms[name] = dict(ns=elapsed, ops=result[1], hits=result[2])
        samples.append(dict(block=i, order=order, arms=arms))
    profiles = {}
    memory = {}
    for name, factory in base.ARMS.items():
        gc.collect()
        profiler = cProfile.Profile()
        result = profiler.runcall(run, factory, features, queries)
        if result[0] != expected:
            raise AssertionError(name)
        rows = []
        for (file,line,func),(primitive,calls,self_s,cumulative_s,callers) in pstats.Stats(profiler).stats.items():
            rows.append(dict(file=file,line=line,function=func,primitive=primitive,
                             calls=calls,self_seconds=self_s,cumulative_seconds=cumulative_s))
        profiles[name] = sorted(rows,key=lambda x:(x["file"],x["line"],x["function"]))
        gc.collect()
        tracemalloc.start()
        try:
            result = run(factory, features, queries)
            memory[name] = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        if result[0] != expected:
            raise AssertionError(name)
    ratios = {name:statistics.median(s["arms"][name]["ns"]/s["arms"]["interned"]["ns"]
                                    for s in samples)
              for name in base.ARMS if name != "interned"}
    report = dict(scope="synthetic diagnostic, single process; no promotion",
                  design=DESIGN, rows=list(map(len,features)), queries=len(queries),
                  input_sha256=hashlib.sha256(repr((features,queries)).encode()).hexdigest(),
                  engine_sha256=hashlib.sha256(a.engine.read_bytes()).hexdigest(),
                  source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  python=platform.python_version(), platform=platform.platform(),
                  scalar_vectors_checked=checked, prior_controls=controls,
                  samples=samples, paired_speedup_medians=ratios,
                  peak_python_bytes=memory, profiles=profiles,
                  profile_note="self time is exclusive; cumulative vector time includes keys; do not sum cumulative rows")
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")

if __name__ == "__main__":
    main()
