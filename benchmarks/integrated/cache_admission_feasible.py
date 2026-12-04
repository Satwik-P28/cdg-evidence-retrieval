"""Exploratory replay on immutable prior traces; not a learned policy."""
import argparse,collections,hashlib,json
from pathlib import Path
from time import perf_counter_ns
from fractions import Fraction
from verify_weighted_cache_bound import verify

def online(trace,objects,B,mode):
    held={};f=collections.Counter();recent=collections.deque();last={};used=miss=cost=bypasses=peak=0
    t0=perf_counter_ns()
    for t,i in enumerate(trace):
        s,c=objects[i];f[i]+=1;last[i]=t
        if mode=="window":
            recent.append(i)
            if len(recent)>256:
                old=recent.popleft();f[old]-=1
                if f[old]==0:del f[old]
        if i in held:continue
        miss+=1;cost+=c
        if s>B:bypasses+=1;continue
        def value(k):
            v=f[k]*objects[k][1]
            return Fraction(v,1+t-last[k]) if mode=="recency" else v
        victims=[];need=max(0,used+s-B);freed=0
        if need:
            for k in sorted(held,key=lambda k:(value(k)/objects[k][0],k)):
                victims.append(k);freed+=objects[k][0]
                if freed>=need:break
            if value(i)<=sum(value(k) for k in victims):
                bypasses+=1;continue
        for k in victims:used-=objects[k][0];del held[k]
        held[i]=True;used+=s;peak=max(peak,used)
        if not 0<=used<=B:raise AssertionError("capacity")
    return {"misses":miss,"miss_cost":cost,"bypasses":bypasses,"peak_charged_bytes":peak,"simulation_ns":perf_counter_ns()-t0}
def feasible(trace,objects,B):
    prior={};intervals=[]
    for b,i in enumerate(trace):
        if i in prior and objects[i][0]<=B:intervals.append((prior[i],b,i))
        prior[i]=b
    results={}
    for mode in ("space_time","size","cost"):
        def key(j):
            a,b,i=intervals[j];s,c=objects[i]
            score=Fraction(c,s*(b-a)) if mode=="space_time" else Fraction(c,s) if mode=="size" else c
            return (-score,a,b,i)
        occupancy=[0]*len(trace);selected=[];saving=0
        for j in sorted(range(len(intervals)),key=key):
            a,b,i=intervals[j];s,c=objects[i]
            if max(occupancy[a:b])+s>B:continue
            for t in range(a,b):occupancy[t]+=s
            selected.append(j);saving+=c
        results[mode]={"selected":selected,"saving":saving,"peak_charged_bytes":max(occupancy,default=0)}
    return results
def run(raw):
    v=json.loads(raw);verify(v);trace=v["trace"];objects=v["objects"];results={}
    for key,old in v["results"].items():
        B=int(key);policies={mode:online(trace,objects,B,mode) for mode in ("all_history","window","recency")}
        online_cost=min([old["best_miss_cost"]]+[x["miss_cost"] for x in policies.values()])
        offline=feasible(trace,objects,B);best_saving=max(x["saving"] for x in offline.values())
        total=old["offline"]["total"];lower=old["offline"]["lower_miss"];feasible_miss=total-best_saving
        if not lower<=feasible_miss or lower>online_cost:raise AssertionError("bound")
        results[key]={"online":policies,"previous_best":old["best_miss_cost"],"best_online_miss":online_cost,
            "offline":offline,"feasible_miss":feasible_miss,"lower_miss":lower,
            "headroom_lower":max(0,1-feasible_miss/online_cost),"headroom_upper":1-lower/online_cost}
    return {"schema":"cdg-cache-admission-feasible-v1","source_report_sha256":hashlib.sha256(raw).hexdigest(),"source":v["source"],
        "results":results,"gate":results["4194304"]["headroom_lower"]>=.15,
        "limits":["same exposed trace prefixes; exploratory follow-up only","payload size estimates; metadata uncharged","simulation not engine latency","no new training or external confirmation"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    v=run(a.input.read_bytes());a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    summary={**v,"results":{k:{**z,"offline":{m:{q:x for q,x in w.items() if q!="selected"} for m,w in z["offline"].items()}} for k,z in v["results"].items()}}
    print(json.dumps(summary,sort_keys=True))
