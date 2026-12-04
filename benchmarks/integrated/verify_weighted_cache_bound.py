"""Independent integer certificate and deterministic replay audit.
No scipy, candidate imports, or source decode timing claims."""
import argparse,collections,hashlib,json,statistics
from pathlib import Path
def replay(trace,objects,B,policy):
    held=[];born={};last={};priority={};freq=collections.Counter()
    clock=0.;miss=cost=peak=0
    for t,i in enumerate(trace):
        s,c=objects[i];freq[i]+=1
        if i in held:
            last[i]=t
            if policy=="gds":priority[i]=clock+c/s
            continue
        miss+=1;cost+=c
        if s>B:continue
        while sum(objects[j][0] for j in held)+s>B:
            if policy=="fifo":v=min(held,key=lambda j:(born[j],j))
            elif policy=="lru":v=min(held,key=lambda j:(last[j],j))
            elif policy=="lfu":v=min(held,key=lambda j:(freq[j],last[j],j))
            elif policy=="gds":v=min(held,key=lambda j:(priority[j],j))
            elif policy=="freq_cost_size":v=min(held,key=lambda j:(freq[j]*objects[j][1]/objects[j][0],last[j],j))
            else:raise ValueError(policy)
            if policy=="gds":clock=priority[v]
            held.remove(v)
        held.append(i);born[i]=last[i]=t;priority[i]=clock+c/s
        used=sum(objects[j][0] for j in held)
        assert 0<=used<=B;peak=max(peak,used)
    return miss,cost,peak
def verify(v):
    assert v["schema"]=="cdg-weighted-cache-bound-v1"
    trace=v["trace"];objects=v["objects"];cal=v["calibration"]
    assert len(trace)==min(4096,v["trace_full_requests"]) and set(trace)==set(objects)==set(cal)
    for i,(s,c) in objects.items():
        a=cal[i]
        assert len(a["sizes"])==len(a["costs_ns"])==3
        assert all(type(x)is int and x>0 for x in a["sizes"]+a["costs_ns"])
        assert s==max(a["sizes"]) and c==statistics.median(a["costs_ns"])
    by_object=collections.defaultdict(list)
    for t,i in enumerate(trace):by_object[i].append(t)
    assert set(v["results"])=={"1048576","4194304"}
    checks=0
    for b,z in v["results"].items():
        B=int(b);off=z["offline"];prices=off["prices"];scale=off["scale"]
        assert scale==1000000 and len(prices)==len(trace) and all(type(x)is int and x>=0 for x in prices)
        total=sum(objects[i][1] for i in trace);repeat=0
        numerator=B*sum(prices)
        for i,requests in by_object.items():
            s,c=objects[i]
            if s>B:continue
            for a,d in zip(requests,requests[1:]):
                repeat+=c
                numerator+=max(0,c*scale-s*sum(prices[a:d]))
        upper=min(repeat,(numerator+scale-1)//scale)
        assert (total,repeat,upper,total-upper)==(off["total"],off["repeat_saving"],off["upper_saving"],off["lower_miss"])
        assert set(z["policies"])=={"fifo","lru","lfu","gds","freq_cost_size"}
        for p,w in z["policies"].items():
            assert replay(trace,objects,B,p)==(w["misses"],w["miss_cost"],w["peak_charged_bytes"])
            assert w["miss_cost"]>=total-upper
            checks+=1
        best=min(w["miss_cost"] for w in z["policies"].values())
        assert z["best_miss_cost"]==best
        assert z["headroom_upper"]==(1-(total-upper)/best if best else 0)
    assert v["gate_permits_training"]==(v["results"]["1048576"]["headroom_upper"]>=.15)
    return {"status":"PASS","trace_rows":len(trace),"objects":len(objects),"policy_replays":checks,"integer_dual_certificates":2,"gate_permits_training":v["gate_permits_training"],"limits":"Recomputes certificate and replay from recorded trace/calibration; does not independently measure engine decoding or source memory."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.report.read_bytes();v=verify(json.loads(raw));v["report_sha256"]=hashlib.sha256(raw).hexdigest();a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
