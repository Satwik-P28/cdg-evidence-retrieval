"""Audit the feasible offline schedule without trusting the candidate's occupancy algorithm."""
import argparse,json,hashlib
from pathlib import Path
from collections import defaultdict
from verify_weighted_cache_bound import verify
def check(original,report):
    verify(original)
    trace=original["trace"];objects=original["objects"]
    assert original["source"]==report["source"]
    checks=0;intervals_checked=0
    for budget,res in report["results"].items():
        B=int(budget);old=original["results"][budget];prior={};ints=[]
        for t,i in enumerate(trace):
            if i in prior and objects[i][0]<=B:ints.append((prior[i],t,i))
            prior[i]=t
        for mode,w in res["offline"].items():
            selected=w["selected"]
            assert len(set(selected))==len(selected) and all(type(j)is int and 0<=j<len(ints) for j in selected)
            incoming={};outgoing={}
            for j in selected:
                a,b,i=ints[j]
                assert a not in outgoing and b not in incoming
                outgoing[a]=i;incoming[b]=i
            held=set();used=peak=savings=misscost=0
            for t,i in enumerate(trace):
                assert (i in held)==(t in incoming)
                if i in held:
                    assert incoming[t]==i
                    savings+=objects[i][1];held.remove(i);used-=objects[i][0]
                else:misscost+=objects[i][1]
                if t in outgoing:
                    assert outgoing[t]==i and i not in held
                    held.add(i);used+=objects[i][0]
                assert 0<=used<=B
                peak=max(peak,used)
            assert not held and savings==w["saving"] and peak==w["peak_charged_bytes"]
            assert misscost+savings==old["offline"]["total"]
            intervals_checked+=len(selected);checks+=1
        best=min([old["best_miss_cost"]]+[v["miss_cost"] for v in res["online"].values()])
        lower=old["offline"]["lower_miss"]
        feasible=old["offline"]["total"]-max(v["saving"] for v in res["offline"].values())
        assert res["best_online_miss"]==best and res["lower_miss"]==lower and res["feasible_miss"]==feasible
        assert lower<=min(best,feasible)
        assert res["headroom_lower"]==max(0,1-feasible/best) and res["headroom_upper"]==1-lower/best
    assert report["gate"]==(report["results"]["4194304"]["headroom_lower"]>=.15)
    return {"status":"PASS","feasible_schedules":checks,"selected_intervals_replayed":intervals_checked,"gate":report["gate"],"limits":"Checks feasible schedules and gap arithmetic; not independent timing or online bypass replay."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--original",type=Path,required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.original.read_bytes();b=a.report.read_bytes();r=json.loads(b)
    assert hashlib.sha256(raw).hexdigest()==r["source_report_sha256"]
    v=check(json.loads(raw),r);v["report_sha256"]=hashlib.sha256(b).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
