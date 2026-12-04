"""Cost-sensitive scan/seek training. Read the frozen protocol before interpreting results."""
import argparse,hashlib,json,random,statistics
from collections import Counter,defaultdict
from pathlib import Path
from time import perf_counter_ns
from sklearn.tree import DecisionTreeClassifier
from cdg.temporal import SharedIndex
from full_history_matched import load

def hashobj(x):return hashlib.sha256(repr(x).encode()).hexdigest()
def features(x,o,k,m):
    h=len(o);r=len(x.alignment.regions)
    return (h,r,m,k,x.rev_len,h/max(1,r))
def oracle(x,o,k,m,ref,seq,q):
    out=[]
    for a in x.alignment.regions:
        for p in o:
            if a.ref_start<=p<a.ref_end:
                j=a.rev_start+p-a.ref_start-k
                if 0<=j<=len(seq)-m and not (a.rev_start<=j and j+m<=a.rev_end):
                    out.append(j)
    # Also ensure each true residual occurrence with a copied anchor appears.
    out=tuple(sorted(out))
    for j in range(len(seq)-m+1):
        if seq[j:j+m]!=q:continue
        if any(a.rev_start<=j and j+m<=a.rev_end for a in x.alignment.regions):continue
        if x.alignment.rev_to_ref(j+k) is not None and j not in out:raise AssertionError("missing copied residual")
    return out
def case_groups(root):
    prior=set();groups=[];meta=[]
    for g in range(4):
        c=load(root,g);docs=defaultdict(list)
        for r in c.revisions:docs[r.document_id].append(tuple(r.tokens))
        rng=random.Random(20261204+g);cases=[];excluded=0;new=set()
        for doc,seqs in sorted(docs.items()):
            hashes={hashobj(s) for s in seqs}
            if prior&hashes:excluded+=1;continue
            new.update(hashes)
            vocab={t:i for i,t in enumerate(sorted(set().union(*(set(s) for s in seqs))))}
            seqs=[tuple(vocab[t] for t in s) for s in seqs];ref=seqs[0];post=defaultdict(list)
            for i,t in enumerate(ref):post[t].append(i)
            for v,seq in enumerate(seqs[1:],1):
                if not seq:continue
                x=SharedIndex.build(ref,seq);qs=set()
                for m in (2,4,8,16):
                    if len(seq)>=m:
                        for _ in range(2):
                            j=rng.randrange(len(seq)-m+1);qs.add(seq[j:j+m])
                if ref:
                    t=Counter(ref).most_common(1)[0][0];qs.add((t,t))
                if len(seq)>=2:qs.add((seq[1],seq[0]))
                reverse={i:t for t,i in vocab.items()}
                for q in sorted(qs):
                    m=len(q);k=min(range(m),key=lambda i:len(post[q[i]]));o=tuple(post[q[k]])
                    want=oracle(x,o,k,m,ref,seq,q)
                    for method in ("scan","seek"):
                        if tuple(sorted(x._copied_boundary_starts(o,k,m,method=method)))!=want:raise AssertionError("oracle")
                    cases.append((doc,v,hashobj(tuple(reverse[t] for t in q)),x,o,k,m,want))
        prior.update(new);groups.append(cases);meta.append({"source":c.provenance,"excluded_histories":excluded,"cases":len(cases),"histories":len({x[0] for x in cases})})
    return groups,meta
def tree_repr(clf):
    t=clf.tree_
    return {"feature":t.feature.tolist(),"threshold":t.threshold.tolist(),"left":t.children_left.tolist(),"right":t.children_right.tolist(),"label":[int(clf.classes_[int(v[0].argmax())]) for v in t.value]}
def choose(policy,x,o,k,m):
    if policy=="adaptive":return "adaptive"
    if policy in ("scan","seek"):return policy
    if isinstance(policy,int):return "seek" if len(o)>=policy*len(x.alignment.regions) else "scan"
    f=features(x,o,k,m);i=0
    while policy["left"][i]!=-1:
        i=policy["left"][i] if f[policy["feature"][i]]<=policy["threshold"][i] else policy["right"][i]
    return "seek" if policy["label"][i] else "scan"
def measure(cases,policies,seed):
    rng=random.Random(seed);blocks=[]
    for _ in range(3):
        order=list(range(len(cases)));rng.shuffle(order);rows=[]
        for i in order:
            doc,v,q,x,o,k,m,want=cases[i];names=list(policies);rng.shuffle(names);row={"i":i,"doc":doc,"revision":v,"query":q,"times":{},"choice":{}}
            for name in names:
                t=perf_counter_ns();method=choose(policies[name],x,o,k,m);got=tuple(x._copied_boundary_starts(o,k,m,method=method));dt=perf_counter_ns()-t
                if tuple(sorted(got))!=want:raise AssertionError("timed oracle")
                row["times"][name]=max(dt,1);row["choice"][name]=method
            rows.append(row)
        blocks.append(rows)
    return blocks
def totals(blocks):
    result=Counter()
    for b in blocks:
        for row in b:result.update(row["times"])
    return dict(result)
def evaluate(blocks):
    agg=defaultdict(lambda:[0,0]);ratios=[];alltimes=defaultdict(list)
    for b in blocks:
        a=sum(r["times"]["deterministic"] for r in b);z=sum(r["times"]["learned"] for r in b);ratios.append(a/z)
        for r in b:
            v=agg[r["doc"]];v[0]+=r["times"]["deterministic"];v[1]+=r["times"]["learned"]
            for k,vv in r["times"].items():alltimes[k].append(vv)
    vals=list(agg.values());rng=random.Random(601);draws=[]
    for _ in range(2000):
        sampled=[rng.choice(vals) for _ in vals];draws.append(sum(a for a,b in sampled)/sum(b for a,b in sampled))
    draws.sort()
    return {"ratios":ratios,"median_speedup":statistics.median(ratios),"cluster_bootstrap_95":[draws[49],draws[1949]],"clusters":len(vals),"totals_ns":totals(blocks),
            "p95_ns":{k:sorted(v)[int(.95*(len(v)-1))] for k,v in alltimes.items()}}
def run(root):
    groups,meta=case_groups(root)
    tr=measure(groups[0],{"scan":"scan","seek":"seek"},841)
    lookup=defaultdict(lambda:defaultdict(list))
    for b in tr:
        for row in b:
            for name,dt in row["times"].items():lookup[row["i"]][name].append(dt)
    features_train=[];ys=[];weights=[];costs=Counter()
    for i,(_,_,_,x,o,k,m,want) in enumerate(groups[0]):
        a,b=(statistics.median(lookup[i][name]) for name in ("scan","seek"))
        features_train.append(features(x,o,k,m));ys.append(int(b<a));weights.append(abs(b-a))
        costs.update({"scan":a,"seek":b,"oracle":min(a,b)})
    det={"scan":"scan","seek":"seek","adaptive":"adaptive"}|{"threshold"+str(k):k for k in (1,2,4,8,16,32,64,128)}
    models={};fit={}
    for depth in (2,4,6):
        t=perf_counter_ns();clf=DecisionTreeClassifier(max_depth=depth,min_samples_leaf=32,random_state=20261204)
        clf.fit(features_train,ys,sample_weight=weights);model=tree_repr(clf);name="tree"+str(depth);models[name]=model;fit[name]=perf_counter_ns()-t
    val=measure(groups[1],det|models,842);vc=totals(val)
    d=min(det,key=lambda k:(vc[k],k));l=min(models,key=lambda k:(vc[k],k))
    # The policy is frozen by validation cost before any test timings.
    policies={"scan":"scan","seek":"seek","adaptive":"adaptive","deterministic":det[d],"learned":models[l]}
    tests=[measure(groups[g],policies,842+g) for g in (2,3)]
    summary=[evaluate(b) for b in tests]
    tq={x[2] for x in groups[0]}
    return {"schema":"cdg-residual-policy-rigor-v1","groups":meta,"train_rows":len(groups[0]),"validation_rows":len(groups[1]),
            "training_costs_ns":dict(costs),"model_fit_ns":fit,"models":models,"model_bytes":{k:len(json.dumps(v,separators=(",",":")).encode()) for k,v in models.items()},
            "validation_costs_ns":vc,"deterministic_selected":d,"learned_selected":l,"evaluation":summary,
            "query_overlap_counts":[len(tq&{x[2] for x in g}) for g in groups[1:]],"train_blocks":tr,"validation_blocks":val,"test_blocks":tests,
            "mismatches":0,"gate":all(x["median_speedup"]>=1.10 and x["cluster_bootstrap_95"][0]>1 for x in summary),
            "limits":["boundary kernel only, not full retrieval","same exposed source family","exact revision digest leakage gate, no near-duplicate exclusion","cluster CI conditional on fixed corpus and measurement","no human independence"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    v=run(a.root);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({k:x for k,x in v.items() if k not in ("train_blocks","validation_blocks","test_blocks","models")},sort_keys=True))
