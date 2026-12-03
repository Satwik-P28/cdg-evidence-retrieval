#!/usr/bin/env python3
"""E2: matched-budget cross-batch learning ablation on pinned R292 dev data.

Both arms use identical within-batch algorithms, initial seed sequence, cost
model, attempt budgets and incumbent accounting. Only memory arm carries its
bounded population and operator observations between batches. No measured
wall-clock calibration, no held-out reads, no production selector changes.
Public development experiment; not a blind evaluation or novelty claim.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import time
import memoized_selector_search as prior

SEEDS=tuple(range(20261210,20261220))
BATCHES=4
BUDGET=40
CAP=24
OPS=("fresh","mutate","crossover","primitive","constant")
UNIT={"primal":100.0,"differential":120.0,"dual":50.0}
FIXED={"primal":40.0,"differential":90.0,"dual":60.0}

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def rank(r):
    return (r["mean_regret"],r["p95_regret"],r["max_regret"],r["size"])

def draw(engine,rng,pop,op):
    if op=="fresh" or not pop:
        return tuple(engine.rand_tree(rng) for _ in range(3))
    a=rng.choice(pop)["candidate"]
    if op=="mutate":return engine.mutate_cand(rng,a)
    if op=="crossover":return engine.crossover_cand(rng,a,rng.choice(pop)["candidate"])
    j=rng.randrange(3); out=list(a)
    out[j]=("f",rng.randrange(len(engine.FEATURES))) if op=="primitive" else ("c",rng.choice([1,2,4,8,16]))
    return tuple(out)

def run(engine,instances,seed,remember):
    pop=[];stats={op:[0,0] for op in OPS};all_rows=[];curve=[];champion=None
    # One shared initial seed policy in both arms. No calibration from holdout.
    for batch in range(BATCHES):
        if not remember:pop=[];stats={op:[0,0] for op in OPS}
        rng=random.Random(seed*1009+batch)
        batch_start=len(all_rows);start_parent_count=len(pop)
        start_stats={k:list(v) for k,v in stats.items()}
        for step in range(BUDGET):
            # Fixed exploration floor plus UCB using observed improvement to the
            # chosen population's incumbent. Rewards are binary, not timings.
            if not pop or rng.random()<0.2:
                op="fresh" if not pop else rng.choice(OPS)
            else:
                total=sum(v[1] for v in stats.values())
                op=max(OPS,key=lambda o:stats[o][0]/max(1,stats[o][1])
                       +math.sqrt(2*math.log(total+2)/max(1,stats[o][1])))
            cand=draw(engine,rng,pop,op)
            # Cap the expression grammar; overlong proposal consumes one
            # attempt and is replaced with a fresh bounded proposal.
            if engine.candidate_size(cand)>96:
                cand=tuple(engine.rand_tree(rng) for _ in range(3))
                op="fresh"
            result=engine.evaluate(cand,instances)
            assert all(math.isfinite(result[k]) for k in ("mean_regret","p95_regret","max_regret"))
            key=digest(cand)
            before=min((rank(x["metrics"]) for x in pop),default=(math.inf,)*4)
            reward=int(rank(result)<before)
            stats[op][0]+=reward;stats[op][1]+=1
            row={"seed":seed,"batch":batch,"step":step,"op":op,"candidate_sha256":key,
                 "candidate":cand,"metrics":result,"reward":reward}
            all_rows.append(row)
            if champion is None or rank(result)<rank(champion["metrics"]):
                champion=row
            # Deduplicate within the live population using exact canonical bytes
            # (full SHA identity plus candidate equality). Duplicate proposals
            # still consume budget and are fully recorded in both arms.
            if not any(x["candidate_sha256"]==key and x["candidate"]==cand for x in pop):
                pop.append(row)
            # Preserve diversity across size and chosen-kernel distribution.
            # First retain best per behavior cell, then fill by global rank.
            ordered=sorted(pop,key=lambda x:(rank(x["metrics"]),x["candidate_sha256"]))
            cells={}
            for x in ordered:
                m=x["metrics"]; cell=(min(7,m["size"]//12),tuple(v*4//len(instances) for v in m["picks"]))
                cells.setdefault(cell,x)
            selected=list(cells.values())[:CAP]
            selected_ids={x["candidate_sha256"] for x in selected}
            pop=(selected+[x for x in ordered if x["candidate_sha256"] not in selected_ids])[:CAP]
            assert len(pop)<=CAP
        assert len(all_rows)-batch_start==BUDGET
        curve.append({"batch":batch,"attempts":len(all_rows),"start_parent_count":start_parent_count,
                      "start_operator_stats":start_stats,"end_operator_stats":{k:list(v) for k,v in stats.items()},
                      "best":champion["metrics"],"best_candidate_sha256":champion["candidate_sha256"],
                      "population":len(pop)})
    assert len(all_rows)==BATCHES*BUDGET
    return {"curve":curve,"rows":all_rows,"best":champion,"distinct":len({x["candidate_sha256"] for x in all_rows})}

def paired_interval(deltas):
    # Predeclared descriptive paired-seed bootstrap; not separate-arm CI overlap.
    rng=random.Random(503)
    b=sorted(statistics.mean(rng.choices(deltas,k=len(deltas))) for _ in range(10000))
    return [b[249],b[9749]]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    engine=prior.load_engine(a.engine)
    bench_path=engine.BENCH/"bench.json.gz"
    bench=json.loads(gzip.open(bench_path).read())
    # Access only the dev partition; public file is NOT a sealed holdout.
    instances,failures=engine.build_instances(bench["dev"],UNIT,FIXED)
    assert instances and not failures
    pairs=[];raw=[]
    for seed in SEEDS:
        order=["reset","memory"];random.Random(seed).shuffle(order)
        results={}
        for arm in order:
            start=time.perf_counter_ns()
            results[arm]=run(engine,instances,seed,arm=="memory")
            results[arm]["wall_ns"]=time.perf_counter_ns()-start
            raw.extend({"arm":arm,**r} for r in results[arm]["rows"])
        reset,mem=results["reset"],results["memory"]
        # Identical first batch is a strong matched-protocol control.
        assert reset["rows"][:BUDGET]==mem["rows"][:BUDGET]
        assert all(c["start_parent_count"]==0 for c in reset["curve"])
        assert all(c["start_parent_count"]>0 for c in mem["curve"][1:])
        assert all(c["start_operator_stats"]=={k:[0,0] for k in OPS} for c in reset["curve"])
        assert all(mem["curve"][b]["start_operator_stats"]==mem["curve"][b-1]["end_operator_stats"] for b in range(1,BATCHES))
        for r in results.values():
            best=r["best"]
            assert engine.evaluate(best["candidate"],instances)==best["metrics"]
        delta=reset["best"]["metrics"]["mean_regret"]-mem["best"]["metrics"]["mean_regret"]
        pairs.append({"seed":seed,"arm_order":order,"delta_reset_minus_memory":delta,
                      **{arm:{k:v for k,v in r.items() if k!="rows"} for arm,r in results.items()}})
    deltas=[p["delta_reset_minus_memory"] for p in pairs]
    ci=paired_interval(deltas)
    # Fixed decision rule: a positive lower bound and >=0.01 absolute
    # modeled mean-regret improvement; otherwise retain inconclusive/negative.
    decision=ci[0]>0 and statistics.mean(deltas)>=0.01
    report={"scope":"public R292 development modeled-cost selector; no runtime, blind holdout, or novelty claim",
            "engine_sha256":hashlib.sha256(a.engine.read_bytes()).hexdigest(),
            "benchmark_sha256":hashlib.sha256(bench_path.read_bytes()).hexdigest(),
            "instance_sha256":digest(instances),"instances":len(instances),
            "seeds":SEEDS,"batches":BATCHES,"attempt_budget_per_batch":BUDGET,
            "total_attempts":len(raw),"paired_mean_delta":statistics.mean(deltas),
            "paired_bootstrap_95pct":ci,"screen_memory_improves":decision,
            "baseline_count_only":engine.baseline(instances,"count_only"),
            "oracle_lower_bound":engine.baseline(instances,"oracle"),
            "pairs":pairs}
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"ablation.json").write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    with (a.out/"attempts.jsonl").open("w") as f:
        for r in raw:f.write(json.dumps(r,sort_keys=True,allow_nan=False)+"\n")
    # Feedback digest is computed from actual outcomes, not agent prose.
    digest_rows={}
    for arm in ("reset","memory"):
        rr=[r for r in raw if r["arm"]==arm]
        digest_rows[arm]={op:{"attempts":sum(r["op"]==op for r in rr),
                        "incumbent_improvements":sum(r["reward"] for r in rr if r["op"]==op)}
                          for op in OPS}
    (a.out/"feedback.json").write_text(json.dumps({"scope":report["scope"],"operator_yield":digest_rows,
                 "screen_memory_improves":decision,"paired_mean_delta":report["paired_mean_delta"]},indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="pairs"},sort_keys=True))
if __name__=="__main__":main()
