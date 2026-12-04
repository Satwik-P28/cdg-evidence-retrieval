"""Frozen cost-sensitive policy portfolio; choose on validation only.
Public out-of-family corpora are development transfer tests, not sealed tests.
"""
import argparse,json,time,hashlib
from pathlib import Path
import numpy as np
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
LAMBDAS=(0.,.001,.01,.1,1.)
LEVELS=(1,3,9)
TASKS=("special0","special4","special8","fiqa","scifact","nfcorpus")
def load(root):
    groups={};seen=set();removed={};sources={}
    for task in TASKS:
        p=root/("measured-"+task)/"rows.json"
        m=json.loads(p.read_text())
        if m["task"]!=task or m["checks"]!=9*len(m["rows"]) or m["mismatches"]!=0:raise ValueError("measurement receipt")
        rows=[]
        for v in m["rows"]:
            if v["hash"] in seen:continue
            seen.add(v["hash"]);rows.append(v)
        removed[task]=len(m["rows"])-len(rows)
        if len(rows)<100:raise ValueError("too few disjoint rows")
        groups[task]=(np.array([v["x"] for v in rows]),np.array([v["bytes"] for v in rows],dtype=float),
                      np.array([v["encode_ns"] for v in rows],dtype=float),np.array([v["feature_ns"] for v in rows],dtype=float))
        sources[task]={"source":m["source"],"rows":len(rows),"artifact_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"oracle_checks_before_dedup":m["checks"]}
    return groups,sources,removed
def combine(groups,names):return tuple(np.concatenate([groups[n][i] for n in names]) for i in range(4))
def evaluate(g,lam,fn,rich):
    x,s,t,f=g;c=s+lam*t;times=[]
    for _ in range(5):
        start=time.perf_counter_ns();p=fn(x);times.append(time.perf_counter_ns()-start)
    if p.shape!=(len(x),) or np.any((p<0)|(p>=3)):raise ValueError("choice")
    ix=np.arange(len(x));v=c[ix,p];inf=int(np.median(times));feature=int(f.sum()) if rich else 0
    total=float(v.sum())+lam*(inf+feature)
    return {"rows":len(x),"cost":float(v.sum()),"feature_ns":feature,"batch_inference_ns":inf,"cost_with_overhead":total,
            "oracle_cost":float(c.min(axis=1).sum()),"bytes":int(s[ix,p].sum()),"encode_ns":int(t[ix,p].sum()),
            "action_counts":np.bincount(p,minlength=3).tolist()}
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    groups,sources,removed=load(a.root);train=combine(groups,("special0","special4","fiqa"));val=groups["special8"]
    x,s,t,f=train;result={"schema":"cdg-public-specialized-cost-v2","sources":sources,"exact_content_duplicates_removed":removed,
            "split":{"train":["special0","special4","fiqa"],"validation":["special8"],"transfer":["scifact","nfcorpus"]},"models":[]}
    for lam in LAMBDAS:
        c=s+lam*t;scale=np.maximum(c.max(axis=1),1.);y=(c-c.min(axis=1,keepdims=True))/scale[:,None]
        policies={f"fixed{k}":(lambda z,i=i:np.full(len(z),i,dtype=np.int32),False) for i,k in enumerate(LEVELS)}
        bins=np.clip(np.floor(x[:,0]).astype(int),0,31)
        sums=np.array([np.bincount(bins,weights=c[:,i],minlength=32) for i in range(3)]).T
        counts=np.bincount(bins,minlength=32);default=int(c.sum(axis=0).argmin())
        table=np.where(counts>=64,sums.argmin(axis=1),default)
        policies["length_table"]=(lambda z:table[np.clip(np.floor(z[:,0]).astype(int),0,31)],False)
        params={"length_table":table.tolist()};fit_ns={}
        for name,rich in (("length_tree",False),("rich_tree",True),("rich_boost",True)):
            z=x if rich else x[:,:1];start=time.perf_counter_ns()
            if name=="rich_boost":
                models=[HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=15,min_samples_leaf=64,random_state=20261204,early_stopping=False).fit(z,y[:,i],sample_weight=scale) for i in range(3)]
                def pred(v,models=models):return np.column_stack([m.predict(v) for m in models]).argmin(axis=1)
                # Store metrics and hyperparameters; no unsafe pickled model is published.
                params[name]={"max_iter":60,"max_leaf_nodes":15,"min_samples_leaf":64}
            else:
                m=DecisionTreeRegressor(max_depth=6,min_samples_leaf=64,random_state=20261204).fit(z,y,sample_weight=scale)
                def pred(v,m=m,rich=rich):return m.predict(v if rich else v[:,:1]).argmin(axis=1)
                tr=m.tree_;params[name]={k:getattr(tr,k).tolist() for k in ("feature","threshold","children_left","children_right","value")}
            fit_ns[name]=time.perf_counter_ns()-start;policies[name]=(pred,rich)
        validation={n:evaluate(val,lam,fn,rich) for n,(fn,rich) in policies.items()}
        chosen=min(validation,key=lambda n:validation[n]["cost_with_overhead"])
        best_fixed=min((n for n in validation if n.startswith("fixed")),key=lambda n:validation[n]["cost_with_overhead"])
        transfer={}
        for task in ("scifact","nfcorpus"):
            scores={n:evaluate(groups[task],lam,fn,rich) for n,(fn,rich) in policies.items()}
            transfer[task]={"policies":scores,"validation_selected":chosen,"validation_fixed":best_fixed,
              "selected_gain_vs_validation_fixed":1-scores[chosen]["cost_with_overhead"]/scores[best_fixed]["cost_with_overhead"],
              "selected_gain_vs_best_test_fixed":1-scores[chosen]["cost_with_overhead"]/min(v["cost_with_overhead"] for n,v in scores.items() if n.startswith("fixed"))}
        result["models"].append({"lambda_bytes_per_ns":lam,"chosen_on_validation":chosen,"fixed_on_validation":best_fixed,
                                "params":params,"fit_ns":fit_ns,"validation":validation,"transfer":transfer})
    result["limitations"]=["specialized labels verify raw source identity; only selected rows remeasured with new features",
                           "static compression objective, not temporal query execution or semantic relevance",
                           "exact content dedup, not near-duplicate or page-family grouping; exposed transfer tests",
                           "batch inference and measured feature extraction charged; no scalar deployment claim",
                           "timings across runners may differ; no inference of statistical significance or publication superiority"]
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({"sources":sources,"duplicates_removed":removed,"models":[{"lambda":v["lambda_bytes_per_ns"],"chosen":v["chosen_on_validation"],"transfer":{k:{q:y for q,y in x.items() if q!="policies"} for k,x in v["transfer"].items()}} for v in result["models"]]},sort_keys=True))
if __name__=="__main__":main()
