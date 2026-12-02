#!/usr/bin/env python3
"""Bounded successive-halving exploration of R300's bitset threshold.

Development-only ranking; independent confirmation is not a new holdout.
Every scored query is checked against an exact independent reference.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import sys
import time
from audit_remote_histories import audit, count_reference, tokens

THRESHOLDS=(None,4,8,16,32,64,128)
RUNGS=(4,12,36)
LENGTHS=(2,3,4,8)
REPS=3

def choose_queries(docs, seed):
    rng=random.Random(seed)
    development=[]
    confirmation=[]
    for length in LENGTHS:
        pool=sorted({tuple(w[i:i+length]) for w in docs for i in range(len(w)-length+1)})
        if len(pool)<72:
            raise ValueError("insufficient distinct phrases for fixed disjoint query budget")
        sample=rng.sample(pool,72)
        development.append(sample[:36])
        confirmation.append(sample[36:])
    return development, confirmation

def measure(candidates, queries, docs, rng):
    times={name:[] for name in candidates}
    for q in queries:
        expected=[count_reference(w,list(q)) for w in docs]
        samples={name:[] for name in candidates}
        for rep in range(REPS):
            order=list(candidates)
            rng.shuffle(order)
            for name in order:
                start=time.perf_counter_ns()
                got=candidates[name].counts(q)
                elapsed=max(1,time.perf_counter_ns()-start)
                if got!=expected:
                    raise AssertionError(f"exact count mismatch: {name}, {q}")
                samples[name].append(elapsed)
        base=statistics.median(samples["none"])
        for name in candidates:
            times[name].append({"query_sha256":hashlib.sha256(" ".join(q).encode()).hexdigest(),
                                "samples_ns":samples[name],
                                "log_time_ratio":math.log(statistics.median(samples[name])/base)})
    scores={name:statistics.mean(row["log_time_ratio"] for row in rows) for name,rows in times.items()}
    return scores,times

def trial(docs, module, seed):
    development, confirmation=choose_queries(docs,seed)
    raw=module.encode_body(docs)
    lengths=[len(d) for d in docs]
    budget=max(4096,2*len(raw))
    candidates={}
    charged={}
    for t in THRESHOLDS:
        name="none" if t is None else str(t)
        candidate=module.GapCursor(raw,lengths,t)
        # Incremental Python bitset memory estimate. Includes dict, tuple keys
        # and integer values; shared strings are not charged twice.
        cost=sys.getsizeof(candidate.bits)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in candidate.bits.items())
        charged[name]=cost
        if cost<=budget or name=="none":
            candidates[name]=candidate
    rng=random.Random(seed+1)
    active=list(candidates)
    records=[]
    for n in RUNGS:
        query=[q for group in development for q in group[:n]]
        score,timing=measure({k:candidates[k] for k in active},query,docs,rng)
        ranked=sorted((k for k in active if k!="none"),key=lambda k:(score[k],k))
        if n != RUNGS[-1]:
            active=["none"]+ranked[:max(1,math.ceil(len(ranked)/2))]
        records.append({"queries":len(query),"scores_log_ratio":score,"measurements":timing,"promoted":active[:]})
    winner=min(active,key=lambda k:(records[-1]["scores_log_ratio"][k],k))
    final_candidates={k:candidates[k] for k in dict.fromkeys(["none",winner])}
    scores,timing=measure(final_candidates,[q for group in confirmation for q in group],docs,rng)
    return {"raw_gap_bytes":len(raw),"incremental_bitset_budget_bytes":budget,"estimated_bitset_bytes":charged,
            "rungs":records,"winner":winner,"confirmation_log_ratio":scores,
            "confirmation_geomean_speedup":math.exp(-scores[winner]),
            "confirmation_measurements":timing,
            "scope":"development selection and disjoint-query confirmation; not prospective corpus holdout"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--research-tree",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    audit(a.input,a.source)
    sys.path.insert(0,str(a.research_tree.resolve()/"experiments/round-300"))
    import cursor_control as module
    m=json.loads((a.input/"manifest.json").read_text())
    reports=[]
    by={(r["path"],r["tag"]):r for r in m["documents"]}
    for i,path in enumerate(m["source"]["paths"]):
        docs=[tokens((a.input/(by[path,t]["sha256"]+".txt")).read_bytes()) for t in m["source"]["tags"]]
        reports.append({"path":path,**trial(docs,module,20261202+i)})
    out={"source":a.source,"manifest_sha256":hashlib.sha256((a.input/"manifest.json").read_bytes()).hexdigest(),
         "reports":reports,"method":"bounded synchronous successive halving; ASHA-inspired resource allocation, not ASHA implementation",
         "timing_limitations":"single hosted runner per source; no cross-run uncertainty; incremental memory estimate, not RSS"}
    a.out.write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps([{"path":r["path"],"winner":r["winner"],"confirmation_speedup":r["confirmation_geomean_speedup"],"eligible_candidates":len(r["rungs"][0]["scores_log_ratio"])} for r in reports],indent=2))

if __name__=="__main__":
    main()
