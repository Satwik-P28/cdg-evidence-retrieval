"""Actual task-specific training on verified measured labels. No raw text or token.
Static source shards kept disjoint; sentence rewrites split by row block only.
All are exposed development data, NOT independent confirmation.
"""
import argparse,gzip,hashlib,json,struct,time
from pathlib import Path
import numpy as np
from sklearn.tree import DecisionTreeClassifier
LAMBDAS=(0.,.001,.01,.1,1.)
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def read_rows(p,cols,expected,cap):
    chunks=[];n=0
    with gzip.open(p,"rb") as f:
        while True:
            b=f.read(56*65536 if cols==7 else 36*65536)
            if not b:break
            width=cols*(8 if cols==7 else 4)
            if len(b)%width:raise ValueError("truncated records")
            a=np.frombuffer(b,dtype="<u8" if cols==7 else "<u4").reshape(-1,cols)
            chunks.append(a);n+=len(a)
            if n>cap:raise ValueError("row cap")
    if n!=expected:raise ValueError("count")
    a=np.concatenate(chunks)
    if not np.all(a[1:,0]>a[:-1,0]) or np.any(a[:,1:]==0):raise ValueError("row bounds")
    return a
def static(root):
    parts=[[],[],[]];sources=[]
    for i in range(10):
        p=next(root.glob(f"*/bulk-stage-{i}"))
        pub=next(root.glob(f"*/bulk-publish-{i}/receipt.json"))
        m=json.loads((p/"summary.json").read_text());v=json.loads(pub.read_text())
        f=p/"costs.bin.gz";s=m["source"]
        if m["schema"]!="cdg-structured-static-cost-v1" or m["mismatches"]!=0 or m["oracle_checks"]!=2*m["valid_rows"]:raise ValueError("static receipt")
        if v["status"]!="PASSED" or not v["exact_readback"] or v["sha256"]!=sha(f) or m["labels"]["sha256"]!=v["sha256"] or m["valid_rows"]!=v["rows"] or s["sha256"] not in v["path"]:raise ValueError("private receipt mismatch")
        a=read_rows(f,7,m["valid_rows"],1000000)
        if dict(zip(m["labels"]["fields"][1:],map(int,a[:,1:].sum(axis=0))))!=m["totals"]:raise ValueError("aggregate")
        # metadata known before compression, no outcome leakage
        x=np.floor(np.log2(a[:,1])).astype(np.int32).reshape(-1,1)
        parts[0 if i<6 else 1 if i<8 else 2].append((x,a[:,2:4].astype(float),a[:,4:6].astype(float)))
        sources.append({"shard":i,"source":s,"labels_sha256":sha(f),"rows":len(a)})
    if len({x["source"]["sha256"] for x in sources})!=10:raise ValueError("duplicate source shards")
    return [tuple(np.concatenate([v[j] for v in p]) for j in range(3)) for p in parts],sources
def wiki(root):
    p=root/"wiki"/"pair-costs.bin.gz";m=json.loads((p.parent/"summary.json").read_text())
    if sha(p)!="bd56f62863b93917c1fd0da07a88b3fab079487694265b6684827d7bdb6649dd" or m["valid_pairs"]!=989944 or m["oracle_checks"]!=6*989944 or m["mismatches"]!=0:raise ValueError("wiki pinned labels")
    a=read_rows(p,9,989944,1000000)
    x=np.floor(np.log2(a[:,1:3])).astype(np.int32)
    # Disjoint contiguous source-row blocks, not a document-group holdout.
    group=(a[:,0]//4096)%10
    parts=[]
    for mask in (group<6,(group>=6)&(group<8),group>=8):
        parts.append((x[mask],a[mask,3:5].astype(float),a[mask,7:9].astype(float)))
    return parts,[{"labels_sha256":sha(p),"rows":len(a),"source_commit":m["source_commit"]}]
def evaluate(data,lam,policies):
    x,sz,t=data;c=sz+lam*t;oracle=float(c.min(axis=1).sum());out={}
    for name,fn in policies.items():
        times=[]
        for _ in range(5):
            start=time.perf_counter_ns();choice=fn(x);times.append(time.perf_counter_ns()-start)
        if choice.shape!=(len(x),) or np.any((choice<0)|(choice>1)):raise ValueError("decision")
        i=np.arange(len(x));actual=float(c[i,choice].sum());overhead=int(np.median(times))
        out[name]={"bytes":int(sz[i,choice].sum()),"time_ns":int(t[i,choice].sum()),
            "cost":actual,"oracle_regret":actual-oracle,"batch_inference_ns":overhead,
            "cost_including_batch_inference":actual+lam*overhead,"alternative_rows":int(choice.sum())}
    return {"rows":len(x),"oracle_cost":oracle,"policies":out}
def train(parts,sources,task):
    x,sz,t=parts[0];report={"task":task,"sources":sources,"split_rows":[len(z[0]) for z in parts],"models":[]}
    for lam in LAMBDAS:
        costs=sz+lam*t;labels=(costs[:,1]<costs[:,0]).astype(np.int32);weights=np.abs(costs[:,0]-costs[:,1])
        # Weight decisions by observed cost regret, not raw classification accuracy.
        start=time.perf_counter_ns()
        clf=DecisionTreeClassifier(max_depth=5,min_samples_leaf=256,random_state=20261204)
        clf.fit(x,labels,sample_weight=weights)
        tree_ns=time.perf_counter_ns()-start
        # Cheap lookup policy from the same pre-encoding length bins.
        keys=np.ravel_multi_index(tuple(x.T),(32,)*x.shape[1])
        n=32**x.shape[1]
        sums=[np.bincount(keys,weights=costs[:,j],minlength=n) for j in (0,1)]
        counts=np.bincount(keys,minlength=n)
        default=int(costs[:,1].sum()<costs[:,0].sum());table=np.where(counts>=256,sums[1]<sums[0],default).astype(np.int32)
        def tab(z):return table[np.ravel_multi_index(tuple(z.T),(32,)*z.shape[1])]
        policies={"always_first":lambda z:np.zeros(len(z),dtype=np.int32),"always_second":lambda z:np.ones(len(z),dtype=np.int32),
                  "tree":lambda z:clf.predict(z).astype(np.int32),"table":tab}
        tr=clf.tree_
        model={"lambda_bytes_per_ns":lam,"fit_ns":tree_ns,"table":table.tolist(),"tree":{"feature":tr.feature.tolist(),"threshold":tr.threshold.tolist(),
                "children_left":tr.children_left.tolist(),"children_right":tr.children_right.tolist(),"value":tr.value.tolist(),"classes":clf.classes_.tolist()},
               "validation":evaluate(parts[1],lam,policies),"evaluation":evaluate(parts[2],lam,policies)}
        report["models"].append(model)
    report["limitations"]=["development only, no independently sealed source family","batch inference measured, not online scalar latency",
        "cross-run timing differences; objective sensitivity not hardware-invariant","no model default promotion or full archive retrieval claim",
        "static: Zstd levels 3/9 build time; sentence: conditional snapshot/dictionary decode time; separate tasks"]
    return report
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--task",choices=["static","wiki"],required=True);a=p.parse_args()
    parts,sources=(static if a.task=="static" else wiki)(a.root)
    report=train(parts,sources,a.task);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({"task":a.task,"split_rows":report["split_rows"],"models":[{"lambda":m["lambda_bytes_per_ns"],"fit_ns":m["fit_ns"],"evaluation":m["evaluation"]} for m in report["models"]]},sort_keys=True))
