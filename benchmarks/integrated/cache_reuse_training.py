"""Frozen causal reuse prediction experiment, development replay only."""
import argparse,hashlib,json,math,random,statistics
from collections import Counter
from pathlib import Path
from time import perf_counter_ns
from sklearn.tree import DecisionTreeClassifier
from weighted_cache_bound import replay,POLICIES
from cache_admission_feasible import online
from verify_weighted_cache_bound import verify
from full_history_matched import load
B=4194304
def feat(i,t,objects,freq,last):
    s,c=objects[i]
    return (math.log2(s),math.log2(c),math.log2(freq[i]),math.log2(max(1,t-last.get(i,t-4096))),int(i.startswith("_shared:")))
def fit(v):
    trace=v["trace"];objects=v["objects"];next_pos={};gaps=[None]*len(trace)
    for t in range(len(trace)-1,-1,-1):
        i=trace[t];gaps[t]=next_pos[i]-t if i in next_pos else None;next_pos[i]=t
    f=Counter();last={};X=[]
    for t,i in enumerate(trace):
        f[i]+=1;X.append(feat(i,t,objects,f,last));last[i]=t
    models={};counts={};times={}
    for h in (128,512):
        n=len(trace)-h
        if n<=0:raise ValueError("trace too short")
        y=[int(gaps[t] is not None and gaps[t]<=h) for t in range(n)]
        w=[objects[i][1] for i in trace[:n]]
        for depth in (2,4):
            start=perf_counter_ns();m=DecisionTreeClassifier(max_depth=depth,min_samples_leaf=32,random_state=20261204)
            m.fit(X[:n],y,sample_weight=w);tr=m.tree_
            prob=[float(z[0][list(m.classes_).index(1)])/float(sum(z[0])) if 1 in m.classes_ else 0. for z in tr.value]
            name=f"tree{depth}_h{h}";models[name]={"left":tr.children_left.tolist(),"right":tr.children_right.tolist(),"feature":tr.feature.tolist(),"threshold":tr.threshold.tolist(),"p":prob}
            times[name]=perf_counter_ns()-start;counts[name]={"rows":n,"positive":sum(y)}
    return models,counts,times
def predict(model,x):
    j=0
    while model["left"][j]!=-1:
        j=model["left"][j] if x[model["feature"][j]]<=model["threshold"][j] else model["right"][j]
    return model["p"][j]
def reuse(v,model):
    trace=v["trace"];objects=v["objects"];f=Counter();last={};held={};used=peak=miss=cost=bypass=0;t0=perf_counter_ns()
    for t,i in enumerate(trace):
        s,c=objects[i];f[i]+=1
        if isinstance(model,int):
            gap=t-last.get(i,t-4096);p=min(1.,model/max(1,gap))
        else:p=predict(model,feat(i,t,objects,f,last))
        last[i]=t;value=p*c
        if i in held:held[i]=value;continue
        miss+=1;cost+=c
        if s>B:bypass+=1;continue
        need=max(0,used+s-B);victims=[];free=0
        if need:
            for k in sorted(held,key=lambda k:(held[k]/objects[k][0],k)):
                victims.append(k);free+=objects[k][0]
                if free>=need:break
            if value<=sum(held[k] for k in victims):bypass+=1;continue
        for k in victims:used-=objects[k][0];del held[k]
        held[i]=value;used+=s;peak=max(peak,used)
        if not 0<=used<=B:raise AssertionError("capacity")
    return {"miss_cost":cost,"misses":miss,"peak_charged_bytes":peak,"bypasses":bypass,"simulation_ns":perf_counter_ns()-t0}
def evaluate(v,models,seed):
    arms={p:("prior",p) for p in POLICIES}|{p:("bypass",p) for p in ("all_history","window","recency")}|{"gap128":("reuse",128),"gap512":("reuse",512)}|{k:("reuse",m) for k,m in models.items()}
    rng=random.Random(seed);out={k:[] for k in arms}
    for _ in range(3):
        order=list(arms);rng.shuffle(order)
        for k in order:
            kind,p=arms[k]
            w=replay(v["trace"],v["objects"],B,p) if kind=="prior" else online(v["trace"],v["objects"],B,p) if kind=="bypass" else reuse(v,p)
            if w["peak_charged_bytes"]>B or w["miss_cost"]<v["results"][str(B)]["offline"]["lower_miss"]:raise AssertionError("invalid policy")
            out[k].append(w)
    summary={}
    for k,rows in out.items():
        assert len({(x["miss_cost"],x["misses"],x["peak_charged_bytes"]) for x in rows})==1
        dt=statistics.median(x["simulation_ns"] for x in rows)
        summary[k]={"miss_cost":rows[0]["miss_cost"],"simulation_ns":dt,"combined_ns":rows[0]["miss_cost"]+dt,"raw":rows}
    return summary
def main(root,inputs):
    data={};hashes={}
    for g,p in inputs.items():
        b=p.read_bytes();v=json.loads(b);verify(v)
        assert v["source"]["group"]==g
        data[g]=v;hashes[g]=hashlib.sha256(b).hexdigest()
    seen=set();overlap={}
    for g in (0,3,1,2):
        c=load(root,g)
        assert c.provenance==data[g]["source"]
        d={hashlib.sha256(repr(r.tokens).encode()).hexdigest() for r in c.revisions}
        overlap[g]=len(d&seen);seen|=d
    if any(overlap.values()):raise ValueError("cross-group exact revision overlap")
    models,counts,times=fit(data[0]);val=evaluate(data[3],models,601)
    det=min((k for k in val if k not in models),key=lambda k:(val[k]["combined_ns"],k))
    learned=min(models,key=lambda k:(val[k]["combined_ns"],k))
    test={}
    for g in (1,2):
        w=evaluate(data[g],models,601+g);test[g]={"arms":w,"ratio":w[det]["combined_ns"]/w[learned]["combined_ns"]}
    return {"schema":"cdg-cache-reuse-training-v1","report_hashes":hashes,"exact_revision_overlaps":overlap,
        "training":counts,"fit_ns":times,"models":models,"model_bytes":{k:len(json.dumps(v,separators=(",",":")).encode()) for k,v in models.items()},
        "validation":val,"deterministic_selected":det,"learned_selected":learned,"evaluation":test,
        "gate":all(v["ratio"]>=1.10 for v in test.values()),"limits":["same exposed corpus family, fresh evaluation cache traces","simulation includes measured replay overhead but not actual engine latency","prior calibrated costs assumed available; metadata not charged","only two evaluation groups, no population inference"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--inputs",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    v=main(a.root,{g:a.inputs/f"trace-{g}"/"results.json" for g in range(4)})
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({**{k:x for k,x in v.items() if k not in ("models","validation","evaluation")},"validation":{k:x["combined_ns"] for k,x in v["validation"].items()},"evaluation":{g:{"ratio":z["ratio"],"arms":{k:{q:y for q,y in x.items() if q!="raw"} for k,x in z["arms"].items()}} for g,z in v["evaluation"].items()}},sort_keys=True))
