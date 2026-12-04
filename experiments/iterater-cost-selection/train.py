"""Group-disjoint development cost-policy evaluation on measured revision pairs.
Conditional costs only: source availability and predecessor archive costs are absent.
"""
import argparse,gzip,hashlib,json,math,statistics
from collections import defaultdict
from pathlib import Path
from time import perf_counter_ns

PIN="5289c2d8c26c63b756812400e6817402678f7be9fabe54d832d5cb3533c3ff56"
# Byte-equivalent cost = compressed bytes + lambda * decode nanoseconds.
# Fixed sensitivity grid, not selected after evaluation.
LAMBDAS=(0.,0.01,0.1,1.,10.)
def digest(b):return hashlib.sha256(b).hexdigest()
def load(p):
    b=p.read_bytes()
    if digest(b)!=PIN:raise ValueError("measurement digest")
    rows=[json.loads(l) for l in b.splitlines()]
    if len(rows)!=29793:raise ValueError("row count")
    return rows
def split(rows):
    parent={}
    def find(x):
        parent.setdefault(x,x)
        while parent[x]!=x:
            parent[x]=parent[parent[x]]
            x=parent[x]
        return x
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    for r in rows:
        d="d:"+r["document_group"]
        union(d,"h:"+r["before_sha256"]);union(d,"h:"+r["after_sha256"])
    groups=defaultdict(list)
    for r in rows:groups[find("d:"+r["document_group"])].append(r)
    parts=[[],[],[]]
    for g,rs in sorted(groups.items()):
        n=int(digest(("cdg-split-v1:"+g).encode())[:8],16)%10
        parts[0 if n<6 else 1 if n<8 else 2].extend(rs)
    def keys(rs):
        return {k+":"+r[k] for r in rs for k in ("document_group",)} | {"h:"+r[k] for r in rs for k in ("before_sha256","after_sha256")}
    for i in range(3):
        for j in range(i):
            if keys(parts[i])&keys(parts[j]):raise AssertionError("leakage")
    if sum(map(len,parts))!=len(rows) or min(map(len,parts))<1000:raise ValueError("split")
    return parts,len(groups)
def features(r):
    # Only metadata available before either encoder is run. No measured size/timing leakage.
    a,b=r["before_bytes"],r["after_bytes"]
    x=math.log1p(a);y=math.log1p(b);ratio=math.log((b+1)/(a+1))
    return (1.,x,y,ratio,abs(ratio))
def costs(r,lam):
    return tuple(r[k+"_bytes"]+lam*statistics.median(r["timings_ns"][k+"_decode_ns"]) for k in ("snapshot","delta"))
def solve(a,b):
    n=len(b);a=[list(r)+[v] for r,v in zip(a,b)]
    for i in range(n):
        j=max(range(i,n),key=lambda j:abs(a[j][i]));a[i],a[j]=a[j],a[i]
        p=a[i][i]
        if abs(p)<1e-12:raise ValueError("singular")
        a[i]=[v/p for v in a[i]]
        for j in range(n):
            if j!=i:
                p=a[j][i];a[j]=[x-p*y for x,y in zip(a[j],a[i])]
    return [r[-1] for r in a]
def fit(rs,lam):
    a=[[0.]*5 for _ in range(5)];b=[0.]*5
    for r in rs:
        x=features(r);s,d=costs(r,lam);y=(d-s)/max(s,d,1)
        for i in range(5):
            b[i]+=x[i]*y
            for j in range(5):a[i][j]+=x[i]*x[j]
    for i in range(5):a[i][i]+=1.
    return solve(a,b)
def pick(w,r):return int(sum(x*y for x,y in zip(w,features(r)))<0)
def bucket(r):
    return (r["before_bytes"].bit_length(),r["after_bytes"].bit_length())
def fit_table(rs,lam):
    # Sum actual conditional costs by length bucket. Shrink sparse cells to
    # the fixed globally best action, with no evaluation data used.
    cells=defaultdict(lambda:[0.,0.,0])
    total=[0.,0.]
    for r in rs:
        s,d=costs(r,lam);v=cells[bucket(r)]
        v[0]+=s;v[1]+=d;v[2]+=1;total[0]+=s;total[1]+=d
    default=int(total[1]<total[0])
    table={k:int(v[1]<v[0]) for k,v in cells.items() if v[2]>=32}
    return table,default
def report(rs,lam,w,table,default):
    arms={"snapshot":lambda r:0,"delta":lambda r:1,"ridge":lambda r:pick(w,r)}
    # Cheap heuristic uses only input lengths, fixed before evaluation.
    arms["length_rule"]=lambda r:int(0.5*r["before_bytes"]<=r["after_bytes"]<=2*r["before_bytes"])
    arms["table"]=lambda r:table.get((r["before_bytes"].bit_length(),r["after_bytes"].bit_length()),default)
    cs=[costs(r,lam) for r in rs];oracle=sum(min(c) for c in cs)
    out={}
    for name,fn in arms.items():
        t=perf_counter_ns();chosen=[fn(r) for r in rs];elapsed=perf_counter_ns()-t
        value=sum(c[k] for c,k in zip(cs,chosen))
        # Charge selector time on the local benchmark runner as a sensitivity term.
        out[name]={"conditional_cost":value,"policy_ns":elapsed,"cost_plus_policy":value+lam*elapsed,
                   "delta_selected":sum(chosen),"oracle_regret":value-oracle,
                   "encoded_bytes":sum(r[("snapshot","delta")[k]+"_bytes"] for r,k in zip(rs,chosen))}
    return {"rows":len(rs),"oracle":oracle,"arms":out}
def main():
    p=argparse.ArgumentParser();p.add_argument("--labels",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    rows=load(a.labels);(train,valid,test),groups=split(rows)
    result={"schema":"cdg-conditional-cost-selector-v1","labels_sha256":PIN,"rows":len(rows),"components":groups,
            "split_sizes":list(map(len,(train,valid,test))),"models":[],
            "limitations":["development split of already exposed corpus; lookup table added after ridge evaluation; no sealed confirmation",
            "conditional cost assumes predecessor available; no full archive or retrieval cost",
            "measured label timings and selector timing from different jobs; overhead sensitivity only",
            "byte lengths only; no compression trial features; no claim of learned superiority unless measured"]}
    for lam in LAMBDAS:
        t=perf_counter_ns();w=fit(train,lam);fit_ns=perf_counter_ns()-t
        t=perf_counter_ns();table,default=fit_table(train,lam);table_fit_ns=perf_counter_ns()-t
        result["models"].append({"lambda_bytes_per_ns":lam,"coefficients":w,"fit_ns":fit_ns,
                                 "table_fit_ns":table_fit_ns,"table_default":default,
                                 "table":[[a,b,k] for (a,b),k in sorted(table.items())],
                                 "validation":report(valid,lam,w,table,default),"evaluation":report(test,lam,w,table,default)})
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
