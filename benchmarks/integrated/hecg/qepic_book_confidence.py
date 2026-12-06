"""Follow-up on exposed Book-Author results: ranking vs acceptance.

Strict exact normalized equality remains the primary outcome. Initial-
compatible author matching is a secondary diagnostic, not a replacement
gold label. Source grouping is a training-derived shared-error proxy.
All threshold selection is nested within the outer book folds; source
reuse and small sample size preclude a distribution-free risk guarantee.
"""
import argparse
import collections
import itertools
import json
import math
from pathlib import Path

from qepic_book_real import load,collapse,fit,score,digest

METHODS=("row_plurality","source_plurality","weighted_sources",
         "group_share","group_all_mass","group_margin",
         "group_consensus","group_support_floor")
GRID=(0.0,0.10,0.20,0.30,0.40,0.50,0.60,0.70,0.80,0.90,0.95)
BUDGETS=(10,20,30,40,50,60,70,80,90,100)
TARGET=0.10
MIN_ACCEPTED=10


def bijection(left,right,compatible):
    if len(left)!=len(right):
        return False
    # Independent deterministic augmenting-path matching.
    match={}
    def augment(i,seen):
        for j,r in enumerate(right):
            if j in seen or not compatible(left[i],r):continue
            seen.add(j)
            if j not in match or augment(match[j],seen):
                match[j]=i
                return True
        return False
    return all(augment(i,set()) for i in range(len(left)))


def alias_name(a,b):
    aa=a.split();bb=b.split()
    # Equal token counts and at least one full shared token. No transitive
    # closure: initial-based similarity is not an equivalence relation.
    if not any(x==y and len(x)>1 for x in aa for y in bb):return False
    return bijection(aa,bb,lambda x,y:x==y or (min(len(x),len(y))==1 and x[0]==y[0]))


def alias_list(a,b):
    return a is not None and bijection(a,b,alias_name)


def features(rows,weights,edges):
    base=score(rows,weights,edges)
    votes=collapse(rows)
    # Include every observed source in the confidence mass, including sources
    # that abstained because of internally contradictory reports.
    all_sources={s for s,_ in rows}
    parent={s:s for s in all_sources}
    def root(s):
        while parent[s]!=s:
            parent[s]=parent[parent[s]];s=parent[s]
        return s
    for a,b in edges:
        if a in parent and b in parent:parent[root(a)]=root(b)
    groups=collections.defaultdict(list)
    for s in all_sources:groups[root(s)].append(s)
    sc=collections.defaultdict(float)
    total=0.0;support_groups=collections.Counter()
    for group in groups.values():
        mass=max(weights.get(s,0.5) for s in group)
        total+=mass
        v={votes[s] for s in group if s in votes}
        if len(v)==1 and all(s in votes for s in group):
            candidate=next(iter(v));sc[candidate]+=mass
            support_groups[candidate]+=1
    # Keep original grouping ranking fixed across confidence comparisons.
    winner,share=base["error_group_weighted"]
    w=sc.get(winner,0.0)
    runner=max((v for k,v in sc.items() if k!=winner),default=0.0)
    weighted_winner=base["weighted_sources"][0]
    source_winner=base["source_plurality"][0]
    result={m:base[m] for m in METHODS[:3]}
    result["group_share"]=(winner,share)
    result["group_all_mass"]=(winner,w/total if total else 0.0)
    result["group_margin"]=(winner,max(0,w-runner)/total if total else 0.0)
    result["group_consensus"]=(winner,share if winner is not None and
                               winner==weighted_winner==source_winner else 0.0)
    # Penalize singleton groups without pretending the score is a posterior.
    count=support_groups[winner]
    result["group_support_floor"]=(winner,(w/total if total else 0.0)*count/(count+2))
    return result


def predict(books,gold,train,test):
    weights,edges,_=fit(books,gold,train)
    result=[]
    for k in sorted(test):
        rows=books.get(k,[])
        prediction=features(rows,weights,edges)
        truth=gold[k]
        result.append({"book":k,"strict_candidate":any(v==truth for _,v in rows),
                       "alias_candidate":any(alias_list(v,truth) for _,v in rows),
                       "methods":{m:{"eligible":v is not None,"score":s,
                                     "strict":v==truth,"alias":alias_list(v,truth)}
                                  for m,(v,s) in prediction.items()}})
    return result


def threshold_metrics(rows,m,t):
    accepted=[r["methods"][m] for r in rows if r["methods"][m]["eligible"]
              and r["methods"][m]["score"]>=t]
    wrong=sum(not r["strict"] for r in accepted)
    return {"threshold":t,"accepted":len(accepted),"wrong":wrong,
            "strict_error":wrong/len(accepted) if accepted else None,
            "alias_error":sum(not r["alias"] for r in accepted)/len(accepted) if accepted else None,
            "coverage":len(accepted)/len(rows)}


def choose(inner,m):
    candidates=[threshold_metrics(inner,m,t) for t in GRID]
    eligible=[x for x in candidates if x["accepted"]>=MIN_ACCEPTED
              and x["strict_error"]<=TARGET]
    return max(eligible,key=lambda x:(x["accepted"],x["threshold"]))["threshold"] if eligible else 1.1


def matched_coverage(rows,m):
    # Stable hash order breaks score ties without labels; no best-case
    # ordering using ground truth. Report only feasible budgets.
    ranked=sorted((r for r in rows if r["methods"][m]["eligible"]),
                  key=lambda r:(-r["methods"][m]["score"],digest(("qepic-rank-v2:"+r["book"]).encode())))
    result=[]
    for n in BUDGETS:
        if n>len(ranked):continue
        chosen=ranked[:n]
        wrong=sum(not r["methods"][m]["strict"] for r in chosen)
        result.append({"accepted":n,"coverage":n/len(rows),"strict_error":wrong/n,
                       "alias_error":sum(not r["methods"][m]["alias"] for r in chosen)/n})
    return result


def evaluate(books,gold):
    folds={k:int(digest(("qepic-book-v1:"+k).encode())[:8],16)%5 for k in gold}
    outer=[];nested={m:[] for m in METHODS};selections=[]
    for fold in range(5):
        train={k for k in gold if folds[k]!=fold};test=set(gold)-train
        inner=[]
        innerfold={k:int(digest(("qepic-inner-v2:"+str(fold)+":"+k).encode())[:8],16)%4 for k in train}
        for j in range(4):
            subtest={k for k in train if innerfold[k]==j};subtrain=train-subtest
            if subtest and subtrain:
                inner.extend(predict(books,gold,sorted(subtrain),subtest))
        if {r["book"] for r in inner}!=train:raise ValueError("inner coverage mismatch")
        thresholds={m:choose(inner,m) for m in METHODS}
        pred=predict(books,gold,sorted(train),test);outer.extend(pred)
        selections.append({"fold":fold,"train":len(train),"test":len(test),"thresholds":thresholds})
        for m in METHODS:
            nested[m].extend(r["methods"][m] for r in pred
                             if r["methods"][m]["eligible"] and r["methods"][m]["score"]>=thresholds[m])
    if len(outer)!=len(gold) or len({r["book"] for r in outer})!=len(gold):
        raise ValueError("outer coverage mismatch")
    return {"books":len(outer),"strict_candidate_recall":sum(r["strict_candidate"] for r in outer)/len(outer),
            "alias_candidate_recall":sum(r["alias_candidate"] for r in outer)/len(outer),
            "nested_thresholds":selections,
            "nested_selected":{m:{"accepted":len(v),"wrong":sum(not r["strict"] for r in v),
                                  "coverage":len(v)/len(outer),
                                  "strict_error":sum(not r["strict"] for r in v)/len(v) if v else None,
                                  "alias_error":sum(not r["alias"] for r in v)/len(v) if v else None}
                               for m,v in nested.items()},
            "matched_coverage":{m:matched_coverage(outer,m) for m in METHODS},
            "fixed_thresholds":{m:[threshold_metrics(outer,m,t) for t in GRID] for m in METHODS},
            "per_book":outer}


def controls():
    assert alias_name("john smith","j smith")
    assert not alias_name("john smith","j jones")
    assert not alias_name("john smith","j s")
    assert not alias_list(("john smith","jane doe"),("j smith",))
    assert alias_list(("john smith","jane doe"),("j doe","j smith"))
    assert not alias_list(("john smith","jane smith"),("j smith","p smith"))
    # A contradictory source group must not inflate all-mass confidence.
    rows=[("a",("x",)),("b",("x",)),("b",("y",)),("c",("x",))]
    f=features(rows,{},[("a","b")])
    assert f["group_share"][0]==("x",) and f["group_all_mass"][1]<f["group_share"][1]
    # Matching algorithm must find a non-greedy perfect matching.
    assert bijection([0,1],[0,1],lambda a,b:a==0 or b==0)
    return 8


def main():
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    n=controls();books,gold,meta=load(args.cache)
    evaluation=evaluate(books,gold)
    result={"scope":"exposed-data follow-up, nested book-fold selection; exact primary and relaxed alias diagnostic; no IID or real CTI guarantee",
            "dataset":meta,"controls":n,"target_empirical_error":TARGET,
            "minimum_inner_acceptances":MIN_ACCEPTED,"evaluation":evaluation}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    compact={k:v for k,v in evaluation.items() if k not in ("per_book","fixed_thresholds")}
    print("QEPIC_BOOK_CONFIDENCE",json.dumps(compact,sort_keys=True),flush=True)


if __name__=="__main__":main()
