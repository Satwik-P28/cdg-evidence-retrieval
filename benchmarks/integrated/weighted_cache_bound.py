"""Real CDG decode trace and weighted byte-capacity offline bound."""
import argparse,hashlib,itertools,json,math,random,statistics,sys,tempfile,dataclasses
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from time import perf_counter_ns
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csc_matrix
from cdg import Scope
from full_history_matched import load,norm_count
from exact_copied_locate import build,expected

def deep_size(obj):
    seen=set()
    def rec(x):
        if id(x) in seen:return 0
        seen.add(id(x));n=sys.getsizeof(x)
        if isinstance(x,Mapping):return n+sum(rec(k)+rec(v) for k,v in x.items())
        if isinstance(x,(list,tuple,set,frozenset)):return n+sum(map(rec,x))
        if dataclasses.is_dataclass(x):return n+sum(rec(getattr(x,f.name)) for f in dataclasses.fields(x))
        if hasattr(x,"__dict__"):return n+rec(vars(x))
        return n
    return rec(obj)
def intervals(trace,objects,B):
    prev={};out=[]
    for b,i in enumerate(trace):
        if i in prev and objects[i][0]<=B:out.append((prev[i],b,i))
        prev[i]=b
    return out
def bound(trace,objects,B):
    ints=intervals(trace,objects,B);total=sum(objects[i][1] for i in trace)
    if not ints:return {"total":total,"repeat_saving":0,"upper_saving":0,"lower_miss":total,"prices":[0]*len(trace),"scale":1000000,"lp":0.}
    # Each column is an interval occupying all gaps a..b-1.
    ptr=[0];rows=[];values=[]
    for a,b,i in ints:
        rows.extend(range(a,b));values.extend([objects[i][0]]*(b-a));ptr.append(len(rows))
    A=csc_matrix((np.asarray(values,dtype=float),np.asarray(rows,dtype=np.int32),np.asarray(ptr,dtype=np.int32)),shape=(len(trace),len(ints)))
    costs=np.asarray([objects[i][1] for a,b,i in ints],dtype=float)
    res=linprog(-costs,A_ub=A,b_ub=np.full(len(trace),B,dtype=float),bounds=(0,1),method="highs",options={"time_limit":60})
    if not res.success:raise RuntimeError("LP: "+res.message)
    scale=1000000;prices=[max(0,math.ceil(-float(v)*scale)) for v in res.ineqlin.marginals]
    # Any nonnegative prices are feasible in this certificate, regardless of numerical solver tolerance.
    pref=[0]
    for v in prices:pref.append(pref[-1]+v)
    repeat=sum(objects[i][1] for _,_,i in ints)
    num=B*pref[-1]+sum(max(0,objects[i][1]*scale-objects[i][0]*(pref[b]-pref[a])) for a,b,i in ints)
    upper=min(repeat,(num+scale-1)//scale)
    return {"total":total,"repeat_saving":repeat,"upper_saving":upper,"lower_miss":total-upper,"prices":prices,"scale":scale,"lp":float(-res.fun)}
def replay(trace,objects,B,policy):
    cache={};freq=Counter();used=0;peak=0;miss=0;cost=0;clock=0.;t=perf_counter_ns()
    for ix,i in enumerate(trace):
        s,c=objects[i];freq[i]+=1
        if i in cache:
            born,_,priority=cache[i]
            cache[i]=(born,ix,clock+c/s if policy=="gds" else priority);continue
        miss+=1;cost+=c
        if s>B:continue
        while used+s>B:
            def key(k):
                born,last,h=cache[k];size,co=objects[k]
                return ((born,) if policy=="fifo" else (last,) if policy=="lru" else (freq[k],last) if policy=="lfu" else (h,) if policy=="gds" else (freq[k]*co/size,last))+(k,)
            v=min(cache,key=key)
            if policy=="gds":clock=cache[v][2]
            used-=objects[v][0];del cache[v]
        cache[i]=(ix,ix,clock+c/s);used+=s;peak=max(peak,used)
        if not 0<=used<=B:raise AssertionError("capacity")
    return {"misses":miss,"miss_cost":cost,"peak_charged_bytes":peak,"simulation_ns":perf_counter_ns()-t}
POLICIES=("fifo","lru","lfu","gds","freq_cost_size")
def controls():
    rng=random.Random(764);checks=0
    for _ in range(48):
        objects={str(i):(rng.randint(1,7),rng.randint(1,100)) for i in range(4)}
        trace=[rng.choice(list(objects)) for _ in range(10)];B=rng.randint(2,10);ints=intervals(trace,objects,B)
        opt=0
        for mask in range(1<<len(ints)):
            occupancy=[0]*len(trace);saving=0
            for j,(a,b,i) in enumerate(ints):
                if mask>>j&1:
                    s,c=objects[i];saving+=c
                    for t in range(a,b):occupancy[t]+=s
            if max(occupancy)<=B:opt=max(opt,saving)
        v=bound(trace,objects,B);total=v["total"]
        # Independent demand-state DP with bypass; enumerate all retained subsets after request.
        states={frozenset():0}
        for i in trace:
            nxt={}
            for state,cost in states.items():
                pool=sorted(state|{i});newcost=cost+(0 if i in state else objects[i][1])
                for n in range(len(pool)+1):
                    for sub in itertools.combinations(pool,n):
                        if sum(objects[k][0] for k in sub)<=B:
                            ss=frozenset(sub);nxt[ss]=min(nxt.get(ss,10**20),newcost)
            states=nxt
        if min(states.values())!=total-opt or not opt<=v["upper_saving"]<=total:raise AssertionError("offline bound")
        for p in POLICIES:
            if replay(trace,objects,B,p)["miss_cost"]<total-opt:raise AssertionError("online better than OPT")
        checks+=1
    return checks
def run(c,root,group):
    e,build_ns,reopen_ns=build(root/"archive",c,True)
    trace=[];records={};methods={};checks=controls()
    for name,key,cache in (("_frame","frame_sha256","_frame_cache"),("_shared","shared_sha256","_shared_cache")):
        orig=getattr(e,name);methods[name]=(orig,cache)
        def wrap(record,orig=orig,name=name,key=key):
            i=name+":"+record[key];trace.append(i);records.setdefault(i,record)
            return orig(record)
        setattr(e,name,wrap)
    qs=random.Random(541).sample(list(c.queries),12)
    if "cdgabsenttoken9347" not in qs:qs.append("cdgabsenttoken9347")
    jobs=[(q,a) for q in qs for a in (True,False)]
    truth={}
    for q,a in jobs:
        _,rows=expected(c,q,a);truth[q,a]={(x[0],x[1]):x[3] for x in rows}
    rng=random.Random(20261204+group);query_checks=0
    try:
        for _ in range(2):
            rng.shuffle(jobs)
            for q,a in jobs:
                if norm_count(e,q,Scope.active() if a else Scope.all_history())!=truth[q,a]:raise AssertionError("engine oracle")
                query_checks+=1
        full=len(trace);trace=trace[:4096];objects={};calibration={}
        for i in sorted(set(trace)):
            name=i.split(":")[0];orig,cache=methods[name];samples=[];sizes=[]
            for _ in range(3):
                getattr(e,cache).clear()
                t=perf_counter_ns();obj=orig(records[i]);samples.append(max(1,perf_counter_ns()-t));sizes.append(deep_size(obj))
            objects[i]=(max(sizes),int(statistics.median(samples)));calibration[i]={"sizes":sizes,"costs_ns":samples}
        results={}
        for B in (1048576,4194304):
            v=bound(trace,objects,B);pol={p:replay(trace,objects,B,p) for p in POLICIES}
            best=min(x["miss_cost"] for x in pol.values())
            if v["lower_miss"]>best:raise AssertionError("bound invalid")
            results[str(B)]={"offline":v,"policies":pol,"best_miss_cost":best,"headroom_upper":1-v["lower_miss"]/best if best else 0}
        return {"schema":"cdg-weighted-cache-bound-v1","source":c.provenance,"query_checks":query_checks,"small_exact_controls":checks,
            "trace_full_requests":full,"trace":trace,"objects":objects,"calibration":calibration,"results":results,
            "gate_permits_training":results["1048576"]["headroom_upper"]>=.15,"limits":["trace conditional on fixed higher-level caches and synthetic query workload","retained Python size estimate, excludes metadata/native/process overhead","warm OS page cache; miss cost replay not end-to-end latency","fractional upper bound cannot establish attainable improvement","same exposed source family"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,1,2,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    with tempfile.TemporaryDirectory() as t:v=run(load(a.root,a.group),Path(t),a.group)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    summary={k:x for k,x in v.items() if k not in ("trace","objects","calibration","results")}
    summary["trace_requests"]=len(v["trace"]);summary["unique_objects"]=len(v["objects"])
    summary["results"]={b:{**x,"offline":{k:y for k,y in x["offline"].items() if k!="prices"}} for b,x in v["results"].items()}
    print(json.dumps(summary,sort_keys=True))
