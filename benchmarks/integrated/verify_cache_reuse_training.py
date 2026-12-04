"""Separate source-trace feature/label reconstruction and model refit.
Validates selection and measured replay arithmetic; not independent wall timing."""
import argparse,json,hashlib,math,statistics
from pathlib import Path
from collections import Counter,defaultdict
from sklearn.tree import DecisionTreeClassifier
def verify(report,data):
    t=data[0]["trace"];objects=data[0]["objects"]
    future=defaultdict(list)
    for ix,k in enumerate(t):future[k].append(ix)
    row_index={};freq=Counter();last={};X=[];gaps=[]
    for ix,k in enumerate(t):
        size,cost=objects[k];freq[k]+=1
        X.append([math.log2(size),math.log2(cost),math.log2(freq[k]),math.log2(max(1,ix-last.get(k,ix-4096))),int(k.startswith("_shared:"))])
        last[k]=ix;j=row_index.get(k,0)+1;row_index[k]=j
        gaps.append(future[k][j]-ix if j<len(future[k]) else None)
    for horizon in (128,512):
        n=len(t)-horizon;y=[int(g is not None and g<=horizon) for g in gaps[:n]]
        for depth in (2,4):
            name=f"tree{depth}_h{horizon}";clf=DecisionTreeClassifier(max_depth=depth,min_samples_leaf=32,random_state=20261204)
            clf.fit(X[:n],y,sample_weight=[objects[k][1] for k in t[:n]])
            tr=clf.tree_
            pred=[float(v[0][list(clf.classes_).index(1)])/float(sum(v[0])) if 1 in clf.classes_ else 0. for v in tr.value]
            want={"left":tr.children_left.tolist(),"right":tr.children_right.tolist(),"feature":tr.feature.tolist(),"threshold":tr.threshold.tolist(),"p":pred}
            assert report["training"][name]=={"rows":n,"positive":sum(y)}
            assert want==report["models"][name]
    def summarize(v,group):
        for k,x in v.items():
            raw=x["raw"]
            assert len(raw)==3
            assert len({(r["miss_cost"],r["misses"],r["peak_charged_bytes"]) for r in raw})==1
            assert all(0<=r["peak_charged_bytes"]<=4194304 and r["miss_cost"]>=data[group]["results"]["4194304"]["offline"]["lower_miss"] for r in raw)
            assert x["miss_cost"]==raw[0]["miss_cost"]
            assert x["simulation_ns"]==statistics.median(r["simulation_ns"] for r in raw)
            assert x["combined_ns"]==x["miss_cost"]+x["simulation_ns"]
    val=report["validation"];summarize(val,3)
    models=set(report["models"]);det=min(set(val)-models,key=lambda k:(val[k]["combined_ns"],k));learn=min(models,key=lambda k:(val[k]["combined_ns"],k))
    assert det==report["deterministic_selected"] and learn==report["learned_selected"]
    # Independently replay selected learned arm, using simple set state.
    def learned_replay(v,m):
        held=set();scores={};freq=Counter();last={};miss=cost=peak=0
        for i,k in enumerate(v["trace"]):
            s,c=v["objects"][k];freq[k]+=1
            f=(math.log2(s),math.log2(c),math.log2(freq[k]),math.log2(max(1,i-last.get(k,i-4096))),int(k.startswith("_shared:")))
            last[k]=i;node=0
            while m["left"][node]>=0:node=m["left"][node] if f[m["feature"][node]]<=m["threshold"][node] else m["right"][node]
            value=m["p"][node]*c;scores[k]=value
            if k in held:continue
            miss+=1;cost+=c
            if s>4194304:continue
            used=sum(v["objects"][j][0] for j in held);need=max(0,used+s-4194304)
            victims=[];freed=0
            if need:
                for j in sorted(held,key=lambda j:(scores[j]/v["objects"][j][0],j)):
                    victims.append(j);freed+=v["objects"][j][0]
                    if freed>=need:break
                if value<=sum(scores[j] for j in victims):continue
            held.difference_update(victims);held.add(k)
            size=sum(v["objects"][j][0] for j in held)
            assert size<=4194304;peak=max(peak,size)
        return miss,cost,peak
    ratios=[]
    for g in (1,2):
        x=report["evaluation"][str(g)];arms=x["arms"];summarize(arms,g)
        ratio=arms[det]["combined_ns"]/arms[learn]["combined_ns"];assert ratio==x["ratio"];ratios.append(ratio)
        actual=learned_replay(data[g],report["models"][learn]);r=arms[learn]["raw"][0]
        assert actual==(r["misses"],r["miss_cost"],r["peak_charged_bytes"])
    assert report["gate"]==all(v>=1.10 for v in ratios)
    return {"status":"PASS","models_refit":4,"eval_requests":sum(len(data[g]["trace"]) for g in (1,2)),"ratios":ratios,"gate":report["gate"],"limits":"Same sklearn and recorded traces; independently rebuilt features and labels, refit and selected learned replay; not timing replication or human independence."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--report",type=Path,required=True);p.add_argument("--inputs",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.report.read_bytes();r=json.loads(raw);d={}
    for g in range(4):
        b=(a.inputs/f"trace-{g}"/"results.json").read_bytes();assert hashlib.sha256(b).hexdigest()==r["report_hashes"][str(g)];d[g]=json.loads(b)
    v=verify(r,d);v["report_sha256"]=hashlib.sha256(raw).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
