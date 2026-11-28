"""R205: source-disjoint QASPER ML configuration selection.

Use R196's actual materializer/evaluator; no synthetic source or query generation.
Only train-paper labels train the forest. Dev source-only size measurements
are permitted; all dev labels are withheld from the planner.
"""
import argparse,collections,hashlib,itertools,json,random,sys,tempfile,zlib
from pathlib import Path
import numpy as np
from sklearn.ensemble import RandomForestRegressor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"round-196"))
from triple_budget import (materialize,evaluate,fetch_qasper,load_dev,document_bytes,
    independently_trained_samples,train_dictionaries,TRAIN_SHA,DEV_SHA)
from admission import priority,subset,fit_prefix

MODES={"compact_individual":(0,0),"greedy2048":(2048,0),"dp4096_penalty4":(4096,4)}
POLICIES=("global","balanced","section","short")
POOL=list(itertools.product(MODES,(50,70,90),POLICIES))
ANCHORS=[("compact_individual",50,"balanced"),("compact_individual",90,"balanced"),
         ("greedy2048",70,"global"),("dp4096_penalty4",70,"section")]
STEPS=8

def order_for(docs,policy):
    if policy in ("global","balanced"):return priority(docs,205,policy)
    hashes=[hashlib.sha256(("R205|"+str(d["doc_id"])).encode()).digest() for d in docs]
    if policy=="short":return sorted(range(len(docs)),key=lambda i:(len(document_bytes(docs[i])),hashes[i]))
    if policy!="section":raise ValueError("unknown admission")
    # Round robin over papers first, then sections within papers; no labels.
    bypaper=collections.defaultdict(lambda:collections.defaultdict(list))
    for i,d in enumerate(docs):
        p,sec,_=str(d["doc_id"]).rsplit("|",2);bypaper[p][sec].append(i)
    ranks={}
    for sections in bypaper.values():
        for members in sections.values():
            for rank,i in enumerate(sorted(members,key=lambda i:hashes[i])):ranks[i]=rank
    local={}
    for sections in bypaper.values():
        ids=[i for members in sections.values() for i in members]
        for rank,i in enumerate(sorted(ids,key=lambda i:(ranks[i],hashes[i]))):local[i]=rank
    return sorted(range(len(docs)),key=lambda i:(local[i],hashes[i]))

def descriptors(docs):
    raw=[document_bytes(d) for d in docs];n=sum(map(len,raw))
    return [np.log1p(len(raw)),np.log1p(n/len(raw)),sum(len(zlib.compress(r,6)) for r in raw)/max(n,1)]

def feature(c,desc,full_pages):
    mode,pct,policy=c
    return [*desc,np.log1p(full_pages),pct/100,
        *[int(mode==m) for m in MODES],*[int(policy==p) for p in POLICIES]]

def build_trial(folder,docs,cases,d,mode,order,n,want_labels):
    chosen,scoped=subset(docs,cases if want_labels else [],order,n)
    cap,penalty=MODES[mode];path,_=materialize(folder,chosen,d,mode,cap,penalty)
    try:
        size=path.stat().st_size
        assert size%4096==0
        result=dict(bytes=size,retained=n)
        if want_labels:
            v=evaluate(path,chosen,scoped,mode=="compact_individual")
            r=next(x for x in v["rows"] if x["context_budget"]==4096 and x["decode_budget"]==8192)
            result.update(hits=r.get("hits",0),eligible=r["eligible"],
                decoded=r.get("decoded_bytes",0),context=r.get("context_bytes",0),
                complete_union=r.get("complete_union",0),source_checks=v["all_source_checks"]+r.get("source_checks",0),
                hit_bits=r["eligible_hit_bits"],all_budget_rows=v["rows"])
        return result
    finally:path.unlink()

def cohorts(papers,salt,count,n):
    ids=sorted(papers,key=lambda p:hashlib.sha256((salt+"|"+p).encode()).digest())
    assert len(ids)>=count*n
    return [{p:papers[p] for p in ids[i*n:(i+1)*n]} for i in range(count)]

def planner(pool,anchors,prior,cap,seed,get_size,policy,steps=STEPS):
    """No label access: get_size returns only measured physical bytes."""
    rng=random.Random(seed);remaining=list(pool);rng.shuffle(remaining)
    mean=prior.mean(axis=0);idx={c:i for i,c in enumerate(pool)};obs={};trace=[]
    for step in range(steps):
        if step<len(anchors):c=anchors[step]
        elif policy.startswith("random"):c=remaining[0]
        else:
            ids=[idx[c] for c in remaining]
            res=np.array([b/cap-mean[idx[c],1] for c,b in obs.items()])
            bias=float(np.median(res));scale=max(.025,float(np.median(abs(res-bias)))*1.4826)
            pred=prior[:,ids,1]+bias
            pf=np.mean(1/(1+np.exp(np.clip((pred-1)/scale,-60,60))),axis=0)
            hits=prior[:,ids,0].mean(axis=0)
            merit=pf*(hits+.01)
            if policy=="boundary" and step in (5,7):
                merit=np.exp(-abs(pred.mean(axis=0)-1)/scale)
            c=remaining[int(np.argmax(merit))]
        remaining.remove(c);b=get_size(c);obs[c]=b;trace.append(dict(config=list(c),bytes=b,feasible=b<=cap))
    feasible=[c for c,b in obs.items() if b<=cap]
    if not feasible:return None,trace
    if policy=="random_retention":best=max(feasible,key=lambda c:(c[1],-obs[c],c))
    else:best=max(feasible,key=lambda c:(mean[idx[c],0],-obs[c],c))
    return best,trace

def run(train,dev,folder):
    tr=cohorts(train,"R205-train",4,24);te=cohorts(dev,"R205-dev",3,24)
    used=set().union(*(set(p) for p in tr));reserve={p:v for p,v in train.items() if p not in used}
    assert not used&set(reserve) and not set(train)&set(dev)
    samples,info=independently_trained_samples(reserve)
    d=train_dictionaries(samples,(65536,))[65536]
    training=[];models=[];train_checks=0
    for i,papers in enumerate(tr):
        docs,cases,_=load_dev(papers);desc=descriptors(docs);orders={p:order_for(docs,p) for p in POLICIES}
        full=build_trial(folder,docs,[],d,"compact_individual",orders["balanced"],len(docs),False)["bytes"]
        cap=max(4096,int(full*.75)//4096*4096);rows=[]
        for c in POOL:
            mode,pct,policy=c;n=max(1,len(docs)*pct//100)
            r=build_trial(folder,docs,cases,d,mode,orders[policy],n,True)
            r.update(config=list(c),feasible=r["bytes"]<=cap)
            assert r["eligible"]==sum(bool(x["gold_rowids"]) for x in cases)>0
            models.append((feature(c,desc,full/4096),[r["hits"]/r["eligible"],r["bytes"]/cap]))
            train_checks+=r["source_checks"];rows.append(r)
        training.append(dict(cohort=i,papers_sha256=hashlib.sha256("\n".join(sorted(papers)).encode()).hexdigest(),docs=len(docs),cap=cap,rows=rows))
        print("TRAIN_DONE",i,len(docs),flush=True)
    rf=RandomForestRegressor(n_estimators=64,min_samples_leaf=2,random_state=205,n_jobs=1)
    rf.fit([x for x,_ in models],[y for _,y in models])
    output=[]
    for i,papers in enumerate(te):
        docs,cases,_=load_dev(papers);desc=descriptors(docs);orders={p:order_for(docs,p) for p in POLICIES}
        full=build_trial(folder,docs,[],d,"compact_individual",orders["balanced"],len(docs),False)["bytes"]
        cap=max(4096,int(full*.75)//4096*4096)
        pred=np.stack([t.predict([feature(c,desc,full/4096) for c in POOL]) for t in rf.estimators_])
        cache={};plans=[]
        def get(c):
            if c not in cache:
                mode,pct,policy=c
                cache[c]=build_trial(folder,docs,[],d,mode,orders[policy],max(1,len(docs)*pct//100),False)["bytes"]
            return cache[c]
        # Selection frozen before any dev labels are used by an evaluator.
        for seed in (205,206,207):
            for policy in ("random_retention","random_prior","transfer","boundary"):
                chosen,trace=planner(POOL,ANCHORS,pred,cap,seed,get,policy)
                plans.append(dict(seed=seed,policy=policy,chosen=list(chosen) if chosen else None,trace=trace))
        # Strong R196 baseline, not restricted to the candidate grid.
        sizes={}
        def probe(n):
            if n not in sizes:sizes[n]=build_trial(folder,docs,[],d,"compact_individual",orders["balanced"],n,False)["bytes"]
            return sizes[n]
        n,baseline_bytes=fit_prefix(len(docs),cap,probe)
        # Audit the frozen choices using the complete grid after selection.
        # Never update the model using dev relevance.
        grid={}
        for c in POOL:
            mode,pct,policy=c
            r=build_trial(folder,docs,cases,d,mode,orders[policy],max(1,len(docs)*pct//100),True)
            if c in cache:assert r["bytes"]==cache[c]
            r.update(config=list(c),feasible=r["bytes"]<=cap);grid[c]=r
        base=build_trial(folder,docs,cases,d,"compact_individual",orders["balanced"],n,True)
        assert base["bytes"]==baseline_bytes<=cap
        oracle=max((v for v in grid.values() if v["feasible"]),key=lambda r:(r["hits"],-r["bytes"]))
        for plan in plans:
            r=grid[tuple(plan["chosen"])] if plan["chosen"] else None
            assert r is None or r["feasible"]
            plan.update(hits=r["hits"] if r else 0,bytes=r["bytes"] if r else 0,
                regret=oracle["hits"]-(r["hits"] if r else 0),feasible=sum(t["feasible"] for t in plan["trace"]))
        row=dict(cohort=i,papers_sha256=hashlib.sha256("\n".join(sorted(papers)).encode()).hexdigest(),
            docs=len(docs),eligible=sum(bool(c["gold_rowids"]) for c in cases),cap=cap,
            full_bytes=full,plans=plans,grid=list(grid.values()),oracle=oracle,
            baseline=base,baseline_size_probes=len(sizes),unique_planner_size_builds=len(cache))
        output.append(row);print("DEV_DONE",i,json.dumps(dict(cap=cap,eligible=row["eligible"],oracle=oracle["hits"],baseline=base["hits"],plans=[(p["policy"],p["hits"]) for p in plans])),flush=True)
    return dict(round=205,training=training,train_source_checks=train_checks,dev=output,
        dictionary_fit=info,dictionary_sha256=d["sha256"].hex(),
        limitations=["QASPER dev previously studied, new paper-hash cohorts but not a new untouched benchmark",
          "known-paper retrieval; exact source bytes and human evidence hits, not answer correctness",
          "4x24 train papers for relevance fitting; dictionary trained on other train papers; 3x24 dev papers disjoint",
          "dev planner accesses only actual size of chosen configurations, never human relevance until all choices frozen",
          "8 size trials including 4 anchors; full independent baseline size is extra; train grid cost separate",
          "random_prior isolates probe-order effect; random_retention uses a source-only decision rule",
          "post-hoc exhaustive dev grid only for audit, not used in fitting or selection",
          "75% relative physical cap, 4096 context/8192 decompression UTF8 bytes; no token or device I/O claim",
          "seeds share questions, not independent samples; no generalization claim beyond these cohorts"])

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    src=fetch_qasper();assert src["train"]["sha256"]==TRAIN_SHA and src["dev"]["sha256"]==DEV_SHA
    with tempfile.TemporaryDirectory() as tmp:x=run(src["train"]["data"],src["dev"]["data"],Path(tmp))
    a.out.write_text(json.dumps(x,indent=2)+"\n");print("SUMMARY_JSON="+json.dumps([dict(cohort=d["cohort"],eligible=d["eligible"],cap=d["cap"],baseline=d["baseline"]["hits"],oracle=d["oracle"]["hits"],plans=[{k:p[k] for k in ("seed","policy","hits","regret","feasible")} for p in d["plans"]]) for d in x["dev"]]),flush=True)

if __name__=="__main__":main()
