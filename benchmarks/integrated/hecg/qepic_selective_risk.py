"""Predeclared synthetic risk/coverage development experiment.

Independent fit/evaluation seeds. Fit a finite threshold grid using exact
one-sided binomial upper limits with Bonferroni correction across methods
and thresholds. Guarantees require independent trials from the SAME fit
distribution; shifted regimes are diagnostics, not guaranteed coverage.
No CTI calibration or real-world ground-truth claim.
"""
import argparse
import json
import math
import random
import statistics
from pathlib import Path

from cdg.hecg.epistemic import scalable_partition_bounds

METHODS=("naive","must_only","interval_midpoint","robust","oracle")
GRID=(0.55,0.60,0.65,0.70,0.75,0.80,0.85,0.90,0.95,0.975,0.99,0.995,0.999)
FIT_N=2500
EVAL_N=2000
TARGET=0.10
ALPHA=0.05
REGIMES={
    "matched":dict(),
    "missing_links":dict(missing=0.35),
    "spurious_links":dict(spurious=0.18),
    "false_attestation":dict(false_attestation=0.30),
    "weak_sources":dict(reliability=0.60),
    "common_failure":dict(shock=0.15),
    "combined_shift":dict(missing=0.20,spurious=0.10,false_attestation=0.15,
                          reliability=0.65,shock=0.10),
}


def probability(m):
    return 1/(1+math.exp(-m*math.log(3)))


def score_point(p):
    return (1 if p>0.5 else -1 if p<0.5 else 0,max(p,1-p))


def score_interval(lo,hi):
    if lo>0.5:
        return 1,lo
    if hi<0.5:
        return -1,1-hi
    return 0,0.5


def grouped_margin(votes,edges):
    groups=[{k} for k in votes]
    for a,b in edges:
        x=next(g for g in groups if a in g)
        y=next(g for g in groups if b in g)
        if x is not y:
            groups.remove(y);x.update(y)
    return sum(next(iter(s)) for g in groups if len(s:={votes[k] for k in g})==1)


def trial(rng,missing=0.0,spurious=0.02,false_attestation=0.0,
          reliability=0.75,shock=0.0):
    truth=rng.choice((-1,1))
    common_wrong=rng.random()<shock
    votes={};roots=[];must=[];possible=[]
    root_vote={}
    contained=True
    for root in range(5):
        sign=-truth if common_wrong else truth if rng.random()<reliability else -truth
        root_vote[root]=sign
        base=f"{root}:0";group=[base];votes[base]=sign
        for j in range(1,rng.randrange(1,4)):
            item=f"{root}:{j}";group.append(item);votes[item]=sign
            u=rng.random()
            if u<missing:
                contained=False
            elif rng.random()<0.5:
                must.append((base,item))
            else:
                possible.append((base,item))
        roots.append(group)
    for i in range(len(roots)):
        for j in range(i):
            if rng.random()<spurious:
                possible.append((roots[i][0],roots[j][0]))
    if rng.random()<false_attestation:
        a,b=rng.sample(range(len(roots)),2)
        must.append((roots[a][0],roots[b][0]))
        contained=False
    interval=scalable_partition_bounds(votes,must_link=must,possible_link=possible,
                                        exact_component_cap=8)
    oracle_margin=sum(root_vote.values())
    # This is a structural contract, independent of probability calibration.
    if contained and not interval["lower_margin"]<=oracle_margin<=interval["upper_margin"]:
        raise ValueError("true partition margin escaped certified interval")
    lo,hi=interval["lower"],interval["upper"]
    scores={
        "naive":score_point(probability(sum(votes.values()))),
        "must_only":score_point(probability(grouped_margin(votes,must))),
        "interval_midpoint":score_point((lo+hi)/2),
        "robust":score_interval(lo,hi),
        "oracle":score_point(probability(oracle_margin)),
    }
    return {"truth":truth,"scores":scores,"contained":contained,"exact":interval["exact"],
            "reports":len(votes),"width":hi-lo,
            "oracle_in_interval":interval["lower_margin"]<=oracle_margin<=interval["upper_margin"]}


def binomial_cdf(k,n,p):
    if p<=0:return 1.0
    if p>=1:return float(k==n)
    if k==n:return 1.0
    # log-domain sum avoids numerical overflow. Use the shorter tail
    # when the desired cdf is near one; direct logsum is sufficient here.
    logp=math.log(p);logq=math.log1p(-p)
    logs=[math.lgamma(n+1)-math.lgamma(i+1)-math.lgamma(n-i+1)
          +i*logp+(n-i)*logq for i in range(k+1)]
    m=max(logs)
    return min(1.0,math.exp(m)*math.fsum(math.exp(x-m) for x in logs))


def upper(k,n,alpha):
    """Clopper-Pearson one-sided upper endpoint; n=0 is uninformative."""
    if not 0<=k<=n or not 0<alpha<1:
        raise ValueError("invalid binomial inputs")
    if not n or k==n:return 1.0
    if k==0:return -math.expm1(math.log(alpha)/n)
    lo,hi=k/n,1.0
    for _ in range(40):
        mid=(lo+hi)/2
        if binomial_cdf(k,n,mid)>alpha:lo=mid
        else:hi=mid
    return hi


def metrics(rows,method,threshold,alpha=0.05):
    accepted=wrong=0
    for row in rows:
        decision,confidence=row["scores"][method]
        if decision and confidence>=threshold:
            accepted+=1
            wrong+=decision!=row["truth"]
    return {"threshold":threshold,"accepted":accepted,"wrong":wrong,
            "coverage":accepted/len(rows),"selective_risk":wrong/accepted if accepted else None,
            "wrong_unconditional":wrong/len(rows),
            "risk_upper":upper(wrong,accepted,alpha)}


def generate(n,seed,kwargs):
    rng=random.Random(seed)
    return [trial(rng,**kwargs) for _ in range(n)]


def run():
    # Analytical zero-failure controls and monotonicity for confidence limits.
    for n in (1,5,100,1000):
        if abs(upper(0,n,0.05)-(1-0.05**(1/n)))>1e-12:
            raise ValueError("zero-failure endpoint mismatch")
        values=[upper(k,n,0.05) for k in sorted({0,n//4,n//2,n})]
        if values!=sorted(values):raise ValueError("nonmonotone binomial upper bound")
    fit=generate(FIT_N,621218,REGIMES["matched"])
    corrected=ALPHA/(len(METHODS)*len(GRID))
    selected={};fit_curves={}
    for method in METHODS:
        curve=[metrics(fit,method,t,corrected) for t in GRID]
        fit_curves[method]=curve
        eligible=[r for r in curve if r["accepted"] and r["risk_upper"]<=TARGET]
        selected[method]=max(eligible,key=lambda r:(r["accepted"],r["threshold"]))["threshold"] if eligible else 1.1
    evaluations={}
    for i,(regime,kwargs) in enumerate(REGIMES.items()):
        rows=generate(EVAL_N,621219+i,kwargs)
        evaluations[regime]={
            "configuration":kwargs,"trials":len(rows),
            "true_partition_contained":sum(r["contained"] for r in rows),
            "oracle_margin_contained":sum(r["oracle_in_interval"] for r in rows),
            "exact":sum(r["exact"] for r in rows),
            "mean_reports":statistics.mean(r["reports"] for r in rows),
            "mean_interval_width":statistics.mean(r["width"] for r in rows),
            "selected":{m:metrics(rows,m,selected[m]) for m in METHODS},
            "fixed_095":{m:metrics(rows,m,0.95) for m in METHODS},
            "curve":{m:[metrics(rows,m,t) for t in GRID] for m in METHODS},
        }
        print("QEPIC_SELECTIVE_REGIME",regime,json.dumps({
            k:v for k,v in evaluations[regime].items() if k!="curve"},sort_keys=True),flush=True)
    return {"scope":"synthetic IID trials and controlled distribution shifts; no real-world claim accuracy",
            "protocol":{"fit_seed":621218,"evaluation_seeds":list(range(621219,621219+len(REGIMES))),
                        "fit_trials":FIT_N,"evaluation_trials_per_regime":EVAL_N,
                        "target_risk":TARGET,"familywise_alpha":ALPHA,
                        "fit_per_comparison_alpha":corrected,"threshold_grid":GRID,
                        "fit_distribution":"matched","methods":METHODS,
                        "evaluation_bounds":"pointwise one-sided 95%; not simultaneous",
                        "oracle":"privileged true roots; unattainable reference baseline"},
            "chosen_thresholds":selected,"fit_curves":fit_curves,"evaluation":evaluations}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_SELECTIVE_SELECTED",json.dumps(result["chosen_thresholds"],sort_keys=True),flush=True)
