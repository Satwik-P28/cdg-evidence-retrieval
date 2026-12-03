#!/usr/bin/env python3
"""Analytic and exact fitted baselines for the public R292 modeled objective.

The existing cost labels are affine functions of max(1, units). A known-cost
analytic policy must be compared before allocating any search budget. A
separate restricted exact fitter uses ONLY public training labels; evaluation
uses disjoint development families. Exposed development calibration, not
blind discovery, physical timings, or held-out retrieval. The old experiments
are unchanged.
"""
import argparse
from fractions import Fraction as F
import gzip
import hashlib
import json
from pathlib import Path
import time

import memoized_selector_search as prior

UNIT=(100,120,50)
FIXED=(40,90,60)
PLANTS=(
    ((0,1,1),(0,4,2),(0,2,8)),
    ((0,4,8),(0,1,1),(0,2,2)),
    ((0,2,4),(0,4,1),(0,1,2)),
    ((1,4,2),(2,2,8),(3,1,1)),
    ((4,1,2),(5,2,4),(6,1,8)),
)
def require(ok,msg):
    if not ok:raise ValueError(msg)
def tree(j,a,b,clamp=False):
    feature=("max",("f",j),("c",1)) if clamp else ("f",j)
    return ("+",("*",feature,("c",a)),("c",b))

def fit(rows):
    """Find exact integer affine model of one raw/clamped feature.

    rows: (feature tuple, exact numeric cost). Return model and number of
    feature checks; no approximate acceptance or test-label access.
    """
    require(bool(rows),"empty training set")
    n=len(rows[0][0]); require(n>0,"empty feature vector")
    require(all(len(x)==n for x,_ in rows),"ragged input")
    ys=[F(y) for _,y in rows]
    checks=0
    if all(y==ys[0] for y in ys):
        y=ys[0]
        if y.denominator==1:return ("c",int(y)),len(rows)
    fits=[]
    for clamp in (False,True):
        for j in range(n):
            xs=[F(max(1,x[j]) if clamp else x[j]) for x,_ in rows]
            checks+=len(rows)
            other=next((i for i,x in enumerate(xs) if x!=xs[0]),None)
            if other is None:continue
            a=(ys[other]-ys[0])/(xs[other]-xs[0]);b=ys[0]-a*xs[0]
            if a.denominator!=1 or b.denominator!=1:continue
            checks+=len(rows)
            if all(a*x+b==y for x,y in zip(xs,ys)):
                fits.append((clamp,j,int(a),int(b)))
    if not fits:return None,checks
    clamp,j,a,b=min(fits)
    return tree(j,a,b,clamp),checks

def fitted(engine,train):
    models=[];checks=0
    for k in range(3):
        model,count=fit([(tuple(engine.features_for(x,k)),x["costs"][k]) for x in train])
        checks+=count
        if model is None:return None,checks
        models.append(model)
    return tuple(models),checks

def self_test():
    xs=[(i,j) for i in range(5) for j in range(3)]
    for clamp in (False,True):
        y=[2*(max(1,x[0]) if clamp else x[0])+7 for x in xs]
        t,_=fit(list(zip(xs,y)))
        require(t==tree(0,2,7,clamp),"positive fit failed")
    t,_=fit([(x,2+x[0]*x[1]) for x in xs])
    require(t is None,"out-of-class interaction falsely fit")
    t,_=fit([(x,9) for x in xs])
    require(t==("c",9),"constant control failed")
    # Deliberately inconsistent duplicate feature vectors must not fit.
    t,_=fit([((1,2),1),((1,2),2)])
    require(t is None,"contradictory labels accepted")

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def assess(engine,train,test):
    start=time.perf_counter_ns();model,checks=fitted(engine,train);ns=time.perf_counter_ns()-start
    out={"train":len(train),"test":len(test),"train_sha256":digest(train),"test_sha256":digest(test),
         "fit_ns":ns,"feature_checks":checks,"model":model,
         "count_only_test":engine.baseline(test,"count_only"),
         "oracle_test":engine.baseline(test,"oracle")}
    if model is None:
        out["test_metrics"]=None;out["exact_test_costs"]=False;return out
    # Evaluate only AFTER all fitting is finished. No use of test labels
    # to select among compatible models.
    for inst in train:
        for k in range(3):
            require(engine.ev(model[k],engine.features_for(inst,k))==inst["costs"][k],"training model mismatch")
    out["exact_test_costs"]=all(engine.ev(model[k],engine.features_for(inst,k))==inst["costs"][k]
                                for inst in test for k in range(3))
    out["test_metrics"]=engine.evaluate(model,test)
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--engine",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();self_test();engine=prior.load_engine(a.engine)
    bench_path=engine.BENCH/"bench.json.gz"
    data=json.loads(gzip.open(bench_path).read())
    instances,failures=engine.build_instances(data["dev"],dict(zip(engine.KERNELS,UNIT)),dict(zip(engine.KERNELS,FIXED)))
    require(instances and not failures,"pinned exact kernel oracle failed")
    # Fixed family split; no use of original holdout.
    families=sorted({x["family"] for x in instances})
    require(len(families)>=2,"insufficient development families")
    test_families=set(families[::3]);train=[x for x in instances if x["family"] not in test_families]
    test=[x for x in instances if x["family"] in test_families]
    require(train and test,"empty split")
    require(not ({x["family"] for x in train}&{x["family"] for x in test}),"family overlap")
    known=tuple(tree(0,a,b,True) for a,b in zip(UNIT,FIXED))
    require(all(engine.ev(known[k],engine.features_for(x,k))==x["costs"][k]
                for x in instances for k in range(3)),"known analytic cost mismatch")
    direct=engine.evaluate(known,instances)
    require(direct["mean_regret"]==direct["p95_regret"]==direct["max_regret"]==1.0,"analytic optimum not attained")
    fit_result=assess(engine,train,test)
    plants=[]
    for i,plant in enumerate(PLANTS):
        def relabel(rows):
            return [{**x,"costs":[engine.features_for(x,k)[j]*s+b for k,(j,s,b) in enumerate(plant)]} for x in rows]
        r=assess(engine,relabel(train),relabel(test))
        r["plant"]=i
        gain=r["count_only_test"]-r["oracle_test"]
        r["gain_recovered"]=(r["count_only_test"]-r["test_metrics"]["mean_regret"])/gain if gain>1e-12 and r["test_metrics"] is not None else None
        plants.append(r)
    report={"scope":"public modeled-cost development family split; existing plants exposed; no actual runtime or novelty claim",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
            "benchmark_sha256":hashlib.sha256(bench_path.read_bytes()).hexdigest(),
            "instances":len(instances),"train_families":sorted(set(families)-test_families),
            "test_families":sorted(test_families),"known_model":known,"known_model_metrics":direct,
            "count_only_all":engine.baseline(instances,"count_only"),"fit":fit_result,"plants":plants,
            "positive_controls":3,"negative_controls":2,
            "decision":"stop evolutionary search for this fixed modeled-cost objective: analytic policy already reaches lower bound; investigate measured end-to-end selection cost using new protocol"}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="plants"},sort_keys=True))
    print(json.dumps([{"plant":p["plant"],"exact_test_costs":p["exact_test_costs"],"gain_recovered":p["gain_recovered"]} for p in plants]))
if __name__=="__main__":main()
