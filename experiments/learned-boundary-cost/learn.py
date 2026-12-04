"""Development: exact fused locate plus a measured ridge cost selector.

Training and evaluation use separate pinned repository families. This is
materialized-token execution, not a claim about persisted engine performance.
"""
import argparse
from bisect import bisect_left, bisect_right
from heapq import merge
import json
import math
from pathlib import Path
import random
import statistics
import sys
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"real-revision-dispatch"))
from run import acquire, postings, locate, align, boundary_anchors, scan_anchors, oracle_starts
ARMS=("scan","seek","fused")
ALL=("positional",*ARMS,"fixed_dispatch","learned")

def features(a,r,l,m):
    return (1., math.log1p(a), math.log1p(r), math.log1p(l), math.log1p(m),
            math.log1p(a)-math.log1p(r))

def solve(a,b):
    """Small dense positive-definite ridge system, partial-pivot elimination."""
    a=[list(row)+[v] for row,v in zip(a,b)]
    n=len(a)
    for i in range(n):
        j=max(range(i,n),key=lambda j:abs(a[j][i]))
        a[i],a[j]=a[j],a[i]
        p=a[i][i]
        if abs(p)<1e-12: raise ValueError("singular ridge system")
        a[i]=[v/p for v in a[i]]
        for j in range(n):
            if j==i:continue
            p=a[j][i]
            a[j]=[x-p*y for x,y in zip(a[j],a[i])]
    return [row[-1] for row in a]

def fit(rows,lam):
    if not rows:raise ValueError("empty training")
    d=len(rows[0]["x"])
    gram=[[sum(row["x"][i]*row["x"][j] for row in rows)+(lam if i==j else 0)
           for j in range(d)] for i in range(d)]
    return {arm:solve(gram,[sum(row["x"][i]*math.log(max(1,row["ns"][arm]))
                              for row in rows) for i in range(d)]) for arm in ARMS}

def choose(model,x):
    return min(ARMS,key=lambda a:sum(w*v for w,v in zip(model[a],x)))

class Pair:
    def __init__(self,ref,rev,seed):
        if not ref or not rev: raise ValueError("empty revision")
        self.ref,self.rev=ref,rev
        self.regions=align(ref,rev)
        mask=bytearray(len(rev))
        for a,b,v in self.regions:
            if ref[a:b]!=rev[v:v+b-a]:raise AssertionError("bad alignment")
            mask[v:v+b-a]=b"\x01"*(b-a)
        self.rp,self.lp,self.vp=postings(ref),postings(rev,mask),postings(rev)
        rng=random.Random(seed);self.qs=[]
        for i in range(48):
            m=min(len(rev),(1,2,4,8)[i%4])
            if i%3==0 and self.regions:
                a,b,v=self.regions[rng.randrange(len(self.regions))]
                s=max(0,min(len(rev)-m,v+b-a-m//2))
            else:s=rng.randrange(len(rev)-m+1)
            q=rev[s:s+m]
            if i%8==7:q=q[:-1]+("\x00UNMATCHABLE",)
            self.qs.append(q)
    def anchor(self,q):
        k=min(range(len(q)),key=lambda i:len(self.rp.get(q[i],()))+len(self.lp.get(q[i],())))
        return k,self.rp.get(q[k],()),self.lp.get(q[k],())
    def fx(self,q,k,ps,lp):
        return features(len(ps),len(self.regions),len(lp),len(q))
    def full(self,q):
        k=min(range(len(q)),key=lambda i:len(self.vp.get(q[i],())))
        return locate(self.rev,self.vp,q,k)
    def compact(self,q,arm,model=None):
        k,ps,lp=self.anchor(q)
        if arm=="learned":
            arm=choose(model,self.fx(q,k,ps,lp))
        elif arm=="fixed_dispatch":
            arm="seek" if len(ps)>=16*max(1,len(self.regions)) else "scan"
        m,n=len(q),len(self.rev)
        if not ps and not lp:return ()
        local=[]
        for p in lp:
            s=p-k
            if 0<=s<=n-m and self.rev[s:s+m]==q:local.append(s)
        if arm=="fused":
            # Every anchor is local or in one equal region. Seek only the
            # reference anchors mapped to valid revision starts, then verify
            # each complete window directly. No duplicate interior/boundary
            # verification and no scanning anchors outside copied regions.
            copied=[]
            for a,b,v in self.regions:
                lo=max(a,a+k-v);hi=min(b,a+k+n-m-v+1)
                if lo>=hi:continue
                i,j=bisect_left(ps,lo),bisect_left(ps,hi)
                for p in ps[i:j]:
                    s=v+p-a-k
                    if self.rev[s:s+m]==q:copied.append(s)
            return tuple(merge(copied,local))
        rr=locate(self.ref,self.rp,q,k)
        result=[]
        for a,b,v in self.regions:
            if b-a<m:continue
            i,j=bisect_left(rr,a),bisect_right(rr,b-m)
            result.extend(v+p-a for p in rr[i:j])
        candidates=(boundary_anchors if arm=="seek" else scan_anchors)(self.regions,ps,k,m,n)
        result.extend(s for s in candidates if self.rev[s:s+m]==q)
        result.extend(local)
        return tuple(sorted(result))
    def check(self,model=None):
        arms=ALL if model else ALL[:-1]
        expected=[oracle_starts(self.rev,q) for q in self.qs]
        for arm in arms:
            for q,want in zip(self.qs,expected):
                got=self.full(q) if arm=="positional" else self.compact(q,arm,model)
                if got!=want:raise AssertionError(("mismatch",arm,q,want,got))
        return expected

def load_family(f):
    data=[];manifest=[]
    for c in f["commits"]:
        tokens,rec=acquire(f["repo"],f["path"],c["sha"])
        if rec["commit"]!=c["sha"] or rec["used_tokens"]==0:raise ValueError("bad source")
        data.append(tokens);manifest.append(rec)
    return data,manifest

def train(cfg,out):
    base=json.loads((HERE.parent/"real-revision-dispatch"/"protocol.json").read_text())
    rows=[];manifests=[];rng=random.Random(cfg["seed"])
    start=perf_counter_ns()
    for f in base["families"]:
        data,manifest=load_family(f)
        manifests.append({"family":f["repo"],"sources":manifest})
        for i,(a,b) in enumerate(zip(data,data[1:])):
            pair=Pair(a,b,cfg["seed"]+i);pair.check()
            for q in pair.qs:
                k,ps,lp=pair.anchor(q);times={arm:[] for arm in ARMS}
                for _ in range(cfg["training_repeats"]):
                    order=list(ARMS);rng.shuffle(order)
                    for arm in order:
                        t=perf_counter_ns();pair.compact(q,arm)
                        times[arm].append(perf_counter_ns()-t)
                rows.append({"family":f["repo"],"pair":i,"x":pair.fx(q,k,ps,lp),
                             "ns":{a:statistics.median(v) for a,v in times.items()}})
    t=perf_counter_ns();model=fit(rows,cfg["ridge"]);fit_ns=perf_counter_ns()-t
    result={"schema":"cdg-boundary-ridge-v1","model":model,"training_rows":rows,
            "train_manifest":manifests,"fit_ns":fit_ns,"total_train_ns":perf_counter_ns()-start}
    out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({"training_rows":len(rows),"fit_ns":fit_ns,"families":len(manifests)}))

def evaluate(cfg,model_path,index,out):
    import hashlib
    raw=model_path.read_bytes();trained=json.loads(raw);model=trained["model"]
    f=cfg["evaluation"][index]
    if f["repo"].lower() in {x["family"].lower() for x in trained["train_manifest"]}:
        raise ValueError("family leakage")
    data,manifest=load_family(f)
    train_hashes={x["source_sha256"] for f in trained["train_manifest"] for x in f["sources"]}
    if train_hashes & {x["source_sha256"] for x in manifest}:raise ValueError("source overlap")
    rng=random.Random(cfg["seed"]);results=[]
    for i,(a,b) in enumerate(zip(data,data[1:])):
        pair=Pair(a,b,cfg["seed"]+i);expected=pair.check(model)
        blocks=[];selected={arm:0 for arm in ARMS}
        for q in pair.qs:
            k,ps,lp=pair.anchor(q);selected[choose(model,pair.fx(q,k,ps,lp))]+=1
        for _ in range(cfg["blocks"]):
            order=list(ALL);rng.shuffle(order);times={}
            for arm in order:
                fn=pair.full if arm=="positional" else lambda q:pair.compact(q,arm,model)
                t=perf_counter_ns();got=[fn(q) for q in pair.qs];times[arm]=perf_counter_ns()-t
                if got!=expected:raise AssertionError("timed mismatch "+arm)
            blocks.append(times)
        results.append({"pair":i,"checks":len(ALL)*len(pair.qs),"selected":selected,"blocks_ns":blocks,
                        "ref_tokens":len(a),"rev_tokens":len(b),"regions":len(pair.regions)})
    result={"family":f["repo"],"manifest":manifest,"model_sha256":hashlib.sha256(raw).hexdigest(),
            "model_bytes":len(json.dumps(model,separators=(",",":")).encode()),
            "results":results,"checks":sum(x["checks"] for x in results),"mismatches":0,
            "limitations":["materialized-token locate only","new family evaluation, not independently sealed",
                           "no persisted storage or full CDG engine latency measured"]}
    out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({"family":f["repo"],"checks":result["checks"],"mismatches":0,
                      "raw_bytes":sum(x["bytes"] for x in manifest)}))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--train",action="store_true")
    p.add_argument("--model",type=Path);p.add_argument("--family",type=int)
    p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    cfg=json.loads((HERE/"protocol.json").read_text())
    a.out.parent.mkdir(parents=True,exist_ok=True)
    if a.train:train(cfg,a.out)
    else:evaluate(cfg,a.model,a.family,a.out)
