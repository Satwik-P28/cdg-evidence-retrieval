#!/usr/bin/env python3
"""Exact prepared endpoint counting with an occurrence-major suffix identity.

For sorted signed endpoints e_j and coefficients c_j, C=sum_j c_j # {p<e_j}
= sum_p sum_{j:e_j>p} c_j. Prepare suffix sums and binary-search endpoints.
Known summation interchange, not a new theorem or novel data structure.
Compare strong prepared endpoint-major and sweep alternatives, including each
arm's preparation cost. Public development cases, no original holdout.
"""
import argparse
from bisect import bisect_left,bisect_right
import gzip
import hashlib
import json
from pathlib import Path
import random
from statistics import median
import time
import memoized_selector_search as prior

SEED=2026120319
REPS=9
BASELINES=("original","prepared","sweep")
CANDIDATES=("suffix","hybrid")
ARMS=BASELINES+CANDIDATES
def require(ok,msg):
    if not ok:raise ValueError(msg)

def prepare_row(row):
    return tuple(sorted(row.items()))

def prepare_suffix(items):
    endpoints=tuple(e for e,_ in items)
    suffix=[0]*(len(items)+1)
    for j in range(len(items)-1,-1,-1):
        suffix[j]=suffix[j+1]+items[j][1]
    return endpoints,tuple(suffix)

def row_scan(items,occ):
    total=0
    for e,c in items:total+=c*bisect_left(occ,e)
    return total

def sweep(items,occ):
    j=total=0
    for e,c in items:
        while j<len(occ) and occ[j]<e:j+=1
        total+=c*j
    return total

def occurrence_scan(prepared,occ):
    endpoints,suffix=prepared
    return sum(suffix[bisect_right(endpoints,p)] for p in occ)

def hybrid(items,prepared,occ):
    # Fixed cardinality dispatch; chosen before experiments. No timing labels,
    # allocation of a new feature vector or execution of a competing kernel.
    if not occ or not items:return 0
    if len(occ)<len(items):return occurrence_scan(prepared,occ)
    return row_scan(items,occ)

def controls(A):
    rng=random.Random(SEED);checks=0
    cases=[({},[]),({1:3},[]),({},[1]),({0:-1,3:1},[0,2,3]),
           ({-2:7,0:-4,2:1},[-3,-2,0,0,1,2,3])]
    for _ in range(256):
        row={i:rng.randrange(-6,7) for i in rng.sample(range(-40,41),rng.randrange(0,41))}
        occ=sorted(rng.choices(range(-50,51),k=rng.randrange(0,60)))
        cases.append((row,occ))
    for row,occ in cases:
        items=prepare_row(row);suf=prepare_suffix(items)
        brute=sum(c for p in occ for e,c in row.items() if p<e)
        for answer in (A.row_value(row.items(),occ),row_scan(items,occ),sweep(items,occ),
                       occurrence_scan(suf,occ),hybrid(items,suf,occ)):
            require(answer==brute,"signed/boundary control mismatch");checks+=1
    return {"cases":len(cases),"independent_pair_sum_comparisons":checks}

def contexts(engine,families):
    A=engine.A;out=[];oracle=[];start=time.perf_counter_ns()
    for fam in families:
        ref=fam["tokens"][0]
        for depth in fam["depths"]:
            vers=fam["tokens"][1:depth+1]
            ivs=[[(i1,j1,i2-i1) for tag,i1,i2,j1,j2 in engine.Levenshtein.opcodes(ref,b)
                  if tag=="equal" and i2>i1] for b in vers]
            selected=tuple(sorted({0,len(vers)//2,len(vers)-1}))
            for m in (1,2,4):
                idx=A.OccIndex(ref,m)
                rows=tuple(A.endpoint_row(ivs[v],m) for v in selected)
                qp=fam["query_plan"]
                phrases=tuple(tuple(p) for p in (qp[str(m)] if str(m) in qp else qp[m]))
                out.append((fam["name"],idx,rows,phrases))
                # Independent oracle inputs retained outside timed arm.
                oracle.append((selected,vers,ivs,phrases))
    setup=time.perf_counter_ns()-start
    expected=[]
    for selected,vers,ivs,phrases in oracle:
        expected.append(tuple(A.classify(vers[v],p,ivs[v],len(vers[v]))[0]
                              for p in phrases for v in selected))
    return out,expected,setup

def session(A,contexts,order,arm):
    # Entire per-arm preparation + occurrence lookup + count, with the same
    # common raw indexes. Prepare each row once even when many phrases reuse it.
    start=time.perf_counter_ns()
    prepared=[]
    for _,_,rows,_ in contexts:
        items=tuple(prepare_row(r) for r in rows) if arm!="original" else None
        suf=tuple(prepare_suffix(x) for x in items) if arm in CANDIDATES else None
        prepared.append((items,suf))
    prep=time.perf_counter_ns()-start
    outputs=[]
    for i in order:
        _,idx,rows,phrases=contexts[i]
        items,suf=prepared[i]
        out=[]
        for phrase in phrases:
            occ=idx.occ(phrase)
            for v,row in enumerate(rows):
                if arm=="original":answer=A.row_value(row.items(),occ)
                elif arm=="prepared":answer=row_scan(items[v],occ)
                elif arm=="sweep":answer=sweep(items[v],occ)
                elif arm=="suffix":answer=occurrence_scan(suf[v],occ)
                elif arm=="hybrid":answer=hybrid(items[v],suf[v],occ)
                else:raise ValueError("unknown arm")
                out.append(answer)
        outputs.append(tuple(out))
    total=time.perf_counter_ns()-start
    return outputs,{"prepare_ns":prep,"query_ns":total-prep,"total_ns":total}

def bench(A,ctx,expected,seed):
    rng=random.Random(seed);blocks=[]
    require(bool(ctx),"empty contexts")
    for r in range(REPS):
        arms=list(ARMS);rng.shuffle(arms)
        order=list(range(len(ctx)));rng.shuffle(order)
        target=[expected[i] for i in order];times={}
        for arm in arms:
            out,t=session(A,ctx,order,arm)
            require(out==target,"destination oracle mismatch: "+arm)
            times[arm]=t
        blocks.append({"block":r,"arm_order":arms,"times":times})
    return blocks

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--engine",type=Path,required=True);ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args();engine=prior.load_engine(a.engine);A=engine.A;control=controls(A)
    bench_path=engine.BENCH/"bench.json.gz"
    dev=json.loads(gzip.open(bench_path).read())["dev"]
    names=sorted(f["name"] for f in dev)
    require(len(set(names))==len(names) and len(names)>=4,"insufficient families")
    test_names=set(names[::2]);val_names=set(names[1::2])
    val,vo,vs=contexts(engine,[f for f in dev if f["name"] in val_names])
    vb=bench(A,val,vo,SEED+1)
    med={arm:median(b["times"][arm]["total_ns"] for b in vb) for arm in ARMS}
    baseline=min(BASELINES,key=lambda arm:(med[arm],arm))
    candidate=min(CANDIDATES,key=lambda arm:(med[arm],arm))
    # Freeze arm selections using validation only, then measure test.
    test,to,ts=contexts(engine,[f for f in dev if f["name"] in test_names])
    tb=bench(A,test,to,SEED+2)
    ratios=[b["times"][baseline]["total_ns"]/b["times"][candidate]["total_ns"] for b in tb]
    m=median(ratios);wins=sum(r>1 for r in ratios)
    report={"scope":"prepared exact copied-count public dev family split; per-arm setup and occurrence lookup charged, common alignment/index build separately reported; not full retrieval or novelty",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),"benchmark_sha256":hashlib.sha256(bench_path.read_bytes()).hexdigest(),
            "controls":control,"families":{"validation":sorted(val_names),"test":sorted(test_names)},
            "contexts":{"validation":len(val),"test":len(test)},"queries":{"validation":sum(map(len,vo)),"test":sum(map(len,to))},
            "common_setup_ns":{"validation":vs,"test":ts},"validation_blocks":vb,"validation_medians_ns":med,
            "selected_baseline":baseline,"selected_candidate":candidate,"test_blocks":tb,"paired_ratios":ratios,"paired_median":m,"wins":wins,
            "screen":m>=1.10 and wins>=8,"screen_rule":"median >=1.10 vs fastest validation baseline and >=8/9 wins; three runners required",
            "oracle_mismatches":0}
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("validation_blocks","test_blocks")},sort_keys=True))
if __name__=="__main__":main()
