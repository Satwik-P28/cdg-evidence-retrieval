"""Reliability and common-mode failure sensitivity under explicit models.

New seeds after exposed selective-risk results. Uniform binary prior;
homogeneous copies of a root; independent root errors outside a common
shock that reverses all roots. The confidence envelope is conditional
on these assumptions, not a distribution-free or real CTI guarantee.
"""
import argparse
import functools
import itertools
import json
import math
import random
import statistics
from pathlib import Path

from qepic_selective_risk import REGIMES,score_interval,score_point,probability,metrics,upper
from cdg.hecg.epistemic import scalable_partition_bounds

RANGE=(0.60,0.75)
SHOCK=(0.0,0.15)
FIT_N=1500
EVAL_N=2500
GRID=(0.55,0.60,0.65,0.70,0.75,0.80,0.85,0.90,0.95,0.975,0.99)
METHODS=("original_robust","graph_envelope","untrusted_lineage_envelope",
         "known_root_count_envelope","oracle_model_envelope")


def posterior(p,n,r,s):
    if p+n<1 or min(p,n)<0 or not 0.5<r<1 or not 0<=s<1:
        raise ValueError("invalid model")
    # Likelihood for the particular root sign vector, not its multiplicity.
    a=(1-s)*r**p*(1-r)**n + (s if p==0 else 0.0)
    b=(1-s)*r**n*(1-r)**p + (s if n==0 else 0.0)
    return a/(a+b)


@functools.lru_cache(maxsize=None)
def envelope(pairs):
    if not pairs:raise ValueError("empty count-pair set")
    # Mixed signs exclude a common all-wrong shock, so posterior is monotonic
    # in reliability (direction determined by p-n). Unanimous evidence's
    # posterior is monotone in reliability and oppositely in shock rate.
    # Therefore the extrema over the continuous rectangle occur at corners.
    vals=[posterior(p,n,r,s) for p,n in pairs for r,s in itertools.product(RANGE,SHOCK)]
    return min(vals),max(vals)


def sign_ranges(votes,must,possible):
    """Exact marginal root-count ranges under homogeneous connected blocks.

    Contract trusted same-sign must-links, then connect allowed same-sign
    edges. Minimum count is the number of connected components; maximum is
    the number of contracted units. All intermediate counts can be attained
    by deleting spanning-forest edges. No cannot-links in this generator.
    Cross-sign must-links are incompatible with the homogeneous-copy model.
    """
    if any(votes[a]!=votes[b] for a,b in must):
        return None
    bounds=[]
    for sign in (1,-1):
        ids=[k for k,v in votes.items() if v==sign]
        parent={k:k for k in ids}
        def root(k):
            while parent[k]!=k:
                parent[k]=parent[parent[k]]
                k=parent[k]
            return k
        def join(a,b):
            if a in parent and b in parent:
                parent[root(a)]=root(b)
        for a,b in must:join(a,b)
        hi=len({root(k) for k in ids})
        for a,b in possible:join(a,b)
        lo=len({root(k) for k in ids})
        bounds.append((lo,hi))
    return tuple(bounds)


def count_pairs(bounds,known_count=None):
    (p0,p1),(n0,n1)=bounds
    return tuple((p,n) for p in range(p0,p1+1) for n in range(n0,n1+1)
                 if p+n and (known_count is None or p+n==known_count))


def control():
    # Dense numerical checks of analytic corner extrema, symmetry, and
    # independent-source limit. Also exhaust all simple graphs on 5 nodes
    # and compare count ranges to edge-subset union oracle.
    count=0
    for p in range(16):
        for n in range(16-p):
            if p+n==0:continue
            lo,hi=envelope(((p,n),))
            for i in range(11):
                for j in range(11):
                    r=RANGE[0]+(RANGE[1]-RANGE[0])*i/10
                    s=SHOCK[0]+(SHOCK[1]-SHOCK[0])*j/10
                    actual=posterior(p,n,r,s)
                    if not lo-1e-12<=actual<=hi+1e-12:
                        raise ValueError("corner envelope violation")
                    if abs(actual+posterior(n,p,r,s)-1)>1e-12:
                        raise ValueError("posterior symmetry violation")
                    count+=1
            if abs(posterior(p,n,0.75,0)-probability(p-n))>1e-12:
                raise ValueError("independent limit mismatch")
    rng=random.Random(621230)
    graphs=0
    for _ in range(600):
        n=rng.randrange(1,7);votes={i:rng.choice((-1,1)) for i in range(n)}
        edges=[(i,j) for i in votes for j in range(i) if votes[i]==votes[j]]
        must=[];possible=[]
        for edge in edges:
            k=rng.random()
            if k<0.2:must.append(edge)
            elif k<0.6:possible.append(edge)
        oracle=set()
        for mask in range(1<<len(possible)):
            groups=[{i} for i in votes]
            for a,b in must+[e for j,e in enumerate(possible) if mask>>j&1]:
                x=next(g for g in groups if a in g);y=next(g for g in groups if b in g)
                if x is not y:groups.remove(y);x.update(y)
            p=sum(votes[next(iter(g))]==1 for g in groups)
            oracle.add((p,len(groups)-p))
        if set(count_pairs(sign_ranges(votes,must,possible)))!=oracle:
            raise ValueError("root-count range oracle mismatch")
        graphs+=1
    return {"posterior_grid_checks":count,"independent_graph_oracles":graphs}


def trial(rng,missing=0.0,spurious=0.02,false_attestation=0.0,reliability=0.75,shock=0.0):
    truth=rng.choice((-1,1));common=rng.random()<shock
    votes={};must=[];possible=[];bases=[];true_signs=[];contained=True
    for root in range(5):
        sign=-truth if common else truth if rng.random()<reliability else -truth
        true_signs.append(sign);base=f"{root}:0";bases.append(base);votes[base]=sign
        for j in range(1,rng.randrange(1,4)):
            key=f"{root}:{j}";votes[key]=sign
            if rng.random()<missing:contained=False
            elif rng.random()<0.5:must.append((base,key))
            else:possible.append((base,key))
    for i,a in enumerate(bases):
        for b in bases[:i]:
            if rng.random()<spurious:possible.append((a,b))
    if rng.random()<false_attestation:
        must.append(tuple(rng.sample(bases,2)));contained=False
    p=true_signs.count(1);n=len(true_signs)-p
    counts=(sum(v==1 for v in votes.values()),sum(v==-1 for v in votes.values()))
    broad=tuple((int(k>0),k) for k in counts)
    graph=sign_ranges(votes,must,possible)
    # Detect incompatible attestations, but missing or same-sign false
    # links cannot always be detected. Broad arm trusts no lineage edges.
    graph_pairs=count_pairs(graph if graph is not None else broad)
    all_pairs=count_pairs(broad)
    known_pairs=count_pairs(broad,5) # privileged simulator-only metadata
    if (p,n) not in all_pairs or (p,n) not in known_pairs:
        raise ValueError("true count excluded from conservative set")
    if contained and (p,n) not in graph_pairs:
        raise ValueError("trusted graph excluded true count")
    interval=scalable_partition_bounds(votes,must_link=must,possible_link=possible,
                                       exact_component_cap=8)
    pairs_by_method={"graph_envelope":graph_pairs,"untrusted_lineage_envelope":all_pairs,
                     "known_root_count_envelope":known_pairs,"oracle_model_envelope":((p,n),)}
    scores={"original_robust":score_interval(interval["lower"],interval["upper"])}
    in_model=RANGE[0]<=reliability<=RANGE[1] and SHOCK[0]<=shock<=SHOCK[1]
    actual=posterior(p,n,reliability,shock)
    covered={}
    for method,pairs in pairs_by_method.items():
        lo,hi=envelope(pairs)
        covers=lo-1e-12<=actual<=hi+1e-12
        if in_model and (p,n) in pairs and not covers:
            raise ValueError("posterior envelope excluded model probability")
        scores[method]=score_interval(lo,hi)
        covered[method]=covers
    return {"truth":truth,"scores":scores,"covered":covered,"graph_contains":(p,n) in graph_pairs}


def generate(n,seed,config):
    rng=random.Random(seed)
    return [trial(rng,**config) for _ in range(n)]


def run():
    controls=control()
    fit={name:generate(FIT_N,621231+i,cfg) for i,(name,cfg) in enumerate(REGIMES.items())}
    # Joint calibration: one threshold per method, valid only for these
    # seven fixed synthetic distributions. Familywise correction across
    # regimes, methods and thresholds; no empirical post-selection claims
    # on out-of-envelope evaluation distributions.
    alpha=0.05/(len(fit)*len(METHODS)*len(GRID))
    selected={};fit_summary={}
    for method in METHODS:
        candidates=[]
        for threshold in GRID:
            rows={name:metrics(sample,method,threshold,alpha) for name,sample in fit.items()}
            if all(row["accepted"] and row["risk_upper"]<=0.10 for row in rows.values()):
                candidates.append((min(row["coverage"] for row in rows.values()),threshold,rows))
        if candidates:
            _,threshold,rows=max(candidates,key=lambda x:(x[0],x[1]))
            selected[method]=threshold;fit_summary[method]=rows
        else:
            selected[method]=1.1;fit_summary[method]={"status":"no qualifying nonzero-coverage threshold"}
    regimes=dict(REGIMES,outside_model={"reliability":0.55,"shock":0.25})
    result={}
    for i,(name,cfg) in enumerate(regimes.items()):
        rows=generate(EVAL_N,621241+i,cfg)
        result[name]={"trials":len(rows),"graph_true_count_contained":sum(r["graph_contains"] for r in rows),
                      "posterior_containment":{m:sum(r["covered"].get(m,False) for r in rows)
                                               for m in METHODS if m!="original_robust"},
                      "fixed_090":{m:metrics(rows,m,0.90) for m in METHODS},
                      "joint_selected":{m:metrics(rows,m,selected[m]) for m in METHODS},
                      "curve":{m:[metrics(rows,m,t) for t in GRID] for m in METHODS}}
        print("QEPIC_RELIABILITY_REGIME",name,json.dumps(
            {k:v for k,v in result[name].items() if k!="curve"},sort_keys=True),flush=True)
    return {"scope":"synthetic posterior sensitivity; model assumptions not validated for CTI",
            "controls":controls,"reliability_range":RANGE,"shock_range":SHOCK,
            "fit_trials_per_regime":FIT_N,"eval_trials_per_regime":EVAL_N,
            "fit_seeds":list(range(621231,621231+len(fit))),
            "eval_seeds":list(range(621241,621241+len(regimes))),
            "familywise_fit_alpha":0.05,"per_comparison_alpha":alpha,"threshold_grid":GRID,
            "selected":selected,"fit_summary":fit_summary,"evaluations":result,
            "privileged_arms":["known_root_count_envelope","oracle_model_envelope"],
            "coverage_warning":"zero accepted means no evidence of low selective error; risk bound is 1"}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True)
    args=p.parse_args();result=run()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_RELIABILITY_SELECTED",json.dumps({"selected":result["selected"],"controls":result["controls"]},sort_keys=True),flush=True)
