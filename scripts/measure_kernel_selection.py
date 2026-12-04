#!/usr/bin/env python3
"""Measured single-version copied-count selection, public development only.

Uses the original pinned R292/R268 exact kernels. No old holdout, no new
data, no production integration. All strategies share prepared indexes;
preparation cost is recorded separately. Timed policy calls include phrase
occurrence lookup, dispatch and the actual selected kernel. This is NOT a
full document retrieval or compressed-storage benchmark.
"""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import random
from statistics import median
import time
import memoized_selector_search as prior

SEED=2026120301
REPS=9
TRAIN_REPS=5
UNIT=(100,120,50)
FIXED=(40,90,60)
def require(x,m):
    if not x:raise ValueError(m)

def prepare(engine, families):
    A=engine.A
    contexts=[];cases=[];start=time.perf_counter_ns()
    for fam in families:
        ref=fam["tokens"][0]
        for depth in fam["depths"]:
            vers=fam["tokens"][1:depth+1]
            ivs=[[(i1,j1,i2-i1) for tag,i1,i2,j1,j2 in engine.Levenshtein.opcodes(ref,b)
                  if tag=="equal" and i2>i1] for b in vers]
            for m in (1,2,4):
                rows=[A.endpoint_row(iv,m) for iv in ivs]
                base,corr=A.differential(rows[0],rows)
                plan=A.DualPlan.build(rows,m,len(ref));idx=A.OccIndex(ref,m)
                pref=[len(base)]
                for d in corr:pref.append(pref[-1]+len(d))
                ctx=(rows,base,corr,plan,idx,pref)
                contexts.append(ctx)
                qp=fam["query_plan"]
                for phrase in qp[str(m)] if str(m) in qp else qp[m]:
                    for v in sorted({0,len(vers)//2,len(vers)-1}):
                        cases.append((fam["name"],ctx,tuple(phrase),v,vers[v],ivs[v]))
    return cases,time.perf_counter_ns()-start

def features(ctx,v):
    rows,base,corr,plan,idx,pref=ctx
    # No dual_count or occupied_slabs to compute selector features.
    return len(rows[v]),pref[v],(len(plan.slabs)-1)*plan.n_versions

def invoke(A,ctx,occ,v,k):
    rows,base,corr,plan,idx,pref=ctx
    if k==0:return A.row_value(rows[v].items(),occ)
    if k==1:return A.row_value((A.apply_differential(base,corr,v) if v else base).items(),occ)
    if k==2:return plan.count(occ)[0][v]
    raise ValueError("unknown arm")

def run_one(A,case,policy):
    _,ctx,phrase,v,_,_=case
    occ=ctx[4].occ(phrase)
    k=policy(ctx,v,len(occ))
    return invoke(A,ctx,occ,v,k)

def label(A,cases):
    rng=random.Random(SEED);records=[]
    for i,case in enumerate(cases):
        fam,ctx,phrase,v,tokens,ivs=case
        oracle=A.classify(tokens,phrase,ivs,len(tokens))[0]
        occ=ctx[4].occ(phrase)
        times=[[],[],[]]
        for _ in range(TRAIN_REPS):
            order=list(range(3));rng.shuffle(order)
            for k in order:
                start=time.perf_counter_ns()
                result=invoke(A,ctx,occ,v,k)
                ns=time.perf_counter_ns()-start
                require(result==oracle,"training oracle mismatch")
                times[k].append(ns)
        records.append({"family":fam,"index":i,"features":features(ctx,v),
                        "occurrences":len(occ),"m":len(phrase),"depth":ctx[3].n_versions,
                        "ns":times,"median_ns":[median(t) for t in times]})
    return records

def argmin(xs):return min(range(len(xs)),key=lambda i:(xs[i],i))
def fixed(k):return lambda ctx,v,n:k

def count_only(ctx,v,n):return argmin(features(ctx,v))
def analytic(ctx,v,n):
    return argmin([max(1,u)*a+b for u,a,b in zip(features(ctx,v),UNIT,FIXED)])

def fit(records):
    # Nonnegative one-feature affine cost per kernel. Deterministic least
    # squares; includes constant model as a strong simple fallback.
    models=[]
    for k in range(3):
        xs=[max(1,r["features"][k]) for r in records]
        ys=[r["median_ns"][k] for r in records]
        mx=sum(xs)/len(xs);my=sum(ys)/len(ys)
        den=sum((x-mx)**2 for x in xs)
        a=max(0,sum((x-mx)*(y-my) for x,y in zip(xs,ys))/den) if den else 0
        b=max(0,my-a*mx)
        models.append((a,b))
    return models
def fitted(models):
    return lambda ctx,v,n:argmin([max(1,u)*a+b for u,(a,b) in zip(features(ctx,v),models)])

def bucket_key(ctx,v,n):
    return (min(7,max(1,len(ctx[0][v])).bit_length()-1),min(7,max(1,n).bit_length()-1),
            min(5,ctx[3].n_versions.bit_length()-1))
def build_buckets(records):
    bins=defaultdict(list)
    for r in records:
        key=(min(7,max(1,r["features"][0]).bit_length()-1),
             min(7,max(1,r["occurrences"]).bit_length()-1),
             min(5,r["depth"].bit_length()-1))
        bins[key].append(r["median_ns"])
    fallback=argmin([sum(r["median_ns"][k] for r in records) for k in range(3)])
    return {k:argmin([sum(r[i] for r in vals) for i in range(3)]) for k,vals in bins.items() if len(vals)>=5},fallback

def benchmark(A,cases,policies,seed,reps):
    expected=[A.classify(c[4],c[2],c[5],len(c[4]))[0] for c in cases]
    # All actual policy results checked; same common prepared contexts.
    for name,policy in policies.items():
        require([run_one(A,c,policy) for c in cases]==expected,"policy mismatch "+name)
    rng=random.Random(seed);blocks=[]
    for i in range(reps):
        order=list(policies);rng.shuffle(order);ns={}
        # Same randomized case order for every arm in a block.
        indices=list(range(len(cases)));rng.shuffle(indices)
        target=[expected[j] for j in indices]
        for name in order:
            start=time.perf_counter_ns()
            out=[run_one(A,cases[j],policies[name]) for j in indices]
            ns[name]=time.perf_counter_ns()-start
            require(out==target,"timed oracle mismatch "+name)
        blocks.append({"block":i,"arm_order":order,"ns":ns})
    return blocks

def main():
    p=argparse.ArgumentParser();p.add_argument("--engine",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();engine=prior.load_engine(a.engine);A=engine.A
    bench=engine.BENCH/"bench.json.gz"
    dev=json.loads(gzip.open(bench).read())["dev"]
    names=sorted(f["name"] for f in dev)
    require(len(set(names))==len(names) and len(names)>=5,"invalid families")
    # Fixed public family split; no original holdout access. Train calibration,
    # validation model choice, final development test are disjoint.
    test_names=set(names[::3]);val_names=set(names[1::3]);train_names=set(names[2::3])
    require(train_names and val_names and test_names,"empty family split")
    require(not(train_names&test_names or train_names&val_names or test_names&val_names),"split overlap")
    train,tprep=prepare(engine,[f for f in dev if f["name"] in train_names])
    records=label(A,train)
    require(bool(records),"no training labels")
    models=fit(records);bins,fallback=build_buckets(records)
    policies={"primal":fixed(0),"differential":fixed(1),"dual":fixed(2),
              "count_proxy":count_only,"analytic_proxy":analytic,"affine_fit":fitted(models),
              "bucket_fit":lambda ctx,v,n:bins.get(bucket_key(ctx,v,n),fallback)}
    val,vprep=prepare(engine,[f for f in dev if f["name"] in val_names])
    vb=benchmark(A,val,policies,SEED+1,REPS)
    med={n:median(b["ns"][n] for b in vb) for n in policies}
    constant=min(("primal","differential","dual"),key=lambda n:(med[n],n))
    learned=min(("count_proxy","analytic_proxy","affine_fit","bucket_fit"),key=lambda n:(med[n],n))
    # Freeze choice from validation before measuring final dev test.
    test,xprep=prepare(engine,[f for f in dev if f["name"] in test_names])
    tb=benchmark(A,test,policies,SEED+2,REPS)
    ratios=[b["ns"][constant]/b["ns"][learned] for b in tb]
    wins=sum(r>1 for r in ratios)
    report={"scope":"prepared exact copied-count queries, existing public development families; includes occurrence lookup and selector overhead; excludes index preparation from timed batches, no production or blind claim",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),"benchmark_sha256":hashlib.sha256(bench.read_bytes()).hexdigest(),
            "families":{"train":sorted(train_names),"validation":sorted(val_names),"test":sorted(test_names)},
            "cases":{"train":len(train),"validation":len(val),"test":len(test)},
            "preparation_ns":{"train":tprep,"validation":vprep,"test":xprep},
            "training_records":records,"affine_models":models,"bucket_models":[[list(k),v] for k,v in sorted(bins.items())],
            "fallback":fallback,"validation_blocks":vb,"validation_medians":med,
            "selected_constant":constant,"selected_policy":learned,"test_blocks":tb,
            "paired_ratios":ratios,"paired_median":median(ratios),"wins":wins,
            "screen":median(ratios)>=1.10 and wins>=8,
            "oracle_mismatches":0,"screen_rule":"fixed validation-selected policy vs validation-selected fastest constant; median >=1.10 and >=8/9 wins; one runner descriptive"}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("training_records","validation_blocks","test_blocks","bucket_models")},sort_keys=True))
if __name__=="__main__":main()
