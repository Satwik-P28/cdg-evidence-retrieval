"""Verify recorded training medians, model-selection rule, raw paired timing and bootstrap.
This independently checks report arithmetic, not timing validity or human replication."""
import argparse,json,random,statistics,hashlib
from collections import Counter,defaultdict
from pathlib import Path

def check(blocks,n,arms):
    assert len(blocks)==3
    identity={}
    totals=Counter()
    for b in blocks:
        assert len(b)==n and sorted(r["i"] for r in b)==list(range(n))
        for r in b:
            key=(r["doc"],r["revision"],r["query"])
            assert identity.setdefault(r["i"],key)==key
            assert set(r["times"])==arms and set(r["choice"])==arms
            assert all(type(t)is int and t>0 for t in r["times"].values())
            assert all(m in ("scan","seek","adaptive") for m in r["choice"].values())
            totals.update(r["times"])
    return dict(totals),identity
def verify(report):
    groups=report["groups"]
    assert len(groups)==4
    n=report["train_rows"];m=report["validation_rows"]
    assert n==groups[0]["cases"] and m==groups[1]["cases"]
    _,train=check(report["train_blocks"],n,{"scan","seek"})
    costs=defaultdict(lambda:[[],[]])
    for b in report["train_blocks"]:
        for r in b:
            costs[r["i"]][0].append(r["times"]["scan"]);costs[r["i"]][1].append(r["times"]["seek"])
    s=Counter()
    for a,b in costs.values():
        x,y=statistics.median(a),statistics.median(b)
        s.update({"scan":x,"seek":y,"oracle":min(x,y)})
    assert dict(s)==report["training_costs_ns"]
    deterministic={"scan","seek","adaptive"}|{"threshold"+str(k) for k in (1,2,4,8,16,32,64,128)}
    learned={"tree2","tree4","tree6"}
    v,val=check(report["validation_blocks"],m,deterministic|learned)
    assert v==report["validation_costs_ns"]
    assert min(deterministic,key=lambda k:(v[k],k))==report["deterministic_selected"]
    assert min(learned,key=lambda k:(v[k],k))==report["learned_selected"]
    ids=[train,val];gates=[]
    for i,(blocks,summary) in enumerate(zip(report["test_blocks"],report["evaluation"]),2):
        t,identity=check(blocks,groups[i]["cases"],{"scan","seek","adaptive","deterministic","learned"})
        ids.append(identity)
        assert t==summary["totals_ns"]
        ratios=[];samples=defaultdict(lambda:[0,0]);ts=defaultdict(list)
        for b in blocks:
            ratios.append(sum(r["times"]["deterministic"] for r in b)/sum(r["times"]["learned"] for r in b))
            for r in b:
                s=samples[r["doc"]];s[0]+=r["times"]["deterministic"];s[1]+=r["times"]["learned"]
                for k,v in r["times"].items():ts[k].append(v)
        assert ratios==summary["ratios"]
        assert statistics.median(ratios)==summary["median_speedup"]
        assert len(samples)==summary["clusters"]==groups[i]["histories"]
        assert {k:sorted(v)[int(.95*(len(v)-1))] for k,v in ts.items()}==summary["p95_ns"]
        rng=random.Random(601);vals=list(samples.values());draws=[]
        for _ in range(2000):
            picked=[vals[rng.randrange(len(vals))] for v in vals]
            draws.append(sum(a for a,b in picked)/sum(b for a,b in picked))
        draws.sort();ci=[draws[49],draws[1949]]
        assert ci==summary["cluster_bootstrap_95"]
        gates.append(statistics.median(ratios)>=1.10 and ci[0]>1)
    docs=[{x[0] for x in d.values()} for d in ids]
    for i,d in enumerate(docs):
        for j in range(i):assert not d&docs[j]
    query={x[2] for x in train.values()}
    assert [len(query&{x[2] for x in d.values()}) for d in ids[1:]]==report["query_overlap_counts"]
    assert all(gates)==report["gate"]
    return {"status":"PASS","rows":sum(map(len,ids)),"timing_rows":3*sum(map(len,ids)),"bootstrap_draws":4000,"gate":all(gates),"limits":"Independent report arithmetic and document-ID split checks only; does not reconstruct source token hashes or retrain models."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    b=a.report.read_bytes();v=verify(json.loads(b));v["report_sha256"]=hashlib.sha256(b).hexdigest();a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
