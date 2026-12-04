"""Frozen development experiment; see experiments/temporal-certificate-coverage/PROTOCOL.md."""
import argparse,hashlib,itertools,json,random,statistics,struct
from collections import Counter,defaultdict
from pathlib import Path
from time import perf_counter_ns
from full_history_matched import load

BUDGETS=(32,128)
def h(v):return hashlib.sha256(repr(v).encode()).hexdigest()
def pairs(q):return set(zip(q,q[1:]))
def intersect(q,post,allmask):
    m=allmask
    for t in set(q):m&=post.get(t,0)
    return m
def greedy(edges,k):
    selected=[];covered={}
    remaining=set(edges)
    while remaining and len(selected)<k:
        def gain(p):return sum((v&~covered.get(i,0)).bit_count() for i,v in edges[p].items())
        p=min(remaining,key=lambda p:(-gain(p),p))
        remaining.remove(p);selected.append(p)
        for i,v in edges[p].items():covered[i]=covered.get(i,0)|v
    return selected
def independent(edges,k):
    return sorted(edges,key=lambda p:(-sum(v.bit_count() for v in edges[p].values()),p))[:k]
def exact_controls():
    rng=random.Random(412);checks=0
    for _ in range(200):
        n=rng.randrange(3,9);k=rng.randrange(1,min(4,n)+1)
        e={(i,i):{j:rng.randrange(256) for j in range(3)} for i in range(n)}
        def brute(s):
            return len({(j,b) for p in s for j,v in e[p].items() for b in range(8) if v&(1<<b)})
        opt=max(brute(s) for s in itertools.combinations(e,k))
        g=brute(greedy(e,k))
        if g>opt or g*k**k<opt*(k**k-(k-1)**k):raise AssertionError("greedy guarantee")
        checks+=1
        # Explicit diminishing returns on independent set-union implementation.
        a=set(rng.sample(list(e),rng.randrange(n)));b=a|set(rng.sample(list(e),rng.randrange(n)))
        for p in set(e)-b:
            if brute(a|{p})-brute(a)<brute(b|{p})-brute(b):raise AssertionError("submodular")
            checks+=1
    return checks
def sample_queries(revs,group):
    by=defaultdict(list)
    for i,(doc,ts) in enumerate(revs):
        if len(ts)>=4:by[doc].append(ts)
    rng=random.Random(20261204+group)
    train=[];test=[];seen=set()
    for split,out in (("train",train),("test",test)):
        for doc,versions in sorted(by.items()):
            assigned="test" if int(h(("split-v1",doc))[:8],16)%3==0 else "train"
            if assigned!=split:continue
            count=0
            for _ in range(72):
                ts=rng.choice(versions);n=rng.choice((2,3,4));i=rng.randrange(len(ts)-n+1);q=ts[i:i+n]
                swapped=bool(rng.getrandbits(1))
                if swapped:q=(q[1],q[0])+q[2:]
                if q in seen:continue
                seen.add(q);out.append((doc,q,swapped));count+=1
                if count==12:break
    if not train or not test or set(d for d,_,_ in train)&set(d for d,_,_ in test) or set(q for _,q,_ in train)&set(q for _,q,_ in test):raise AssertionError("split")
    return train,test
def bootstrap(rows,k):
    clusters=defaultdict(lambda:[0,0])
    for x in rows:
        v=clusters[x["origin"]];v[0]+=x["false"][str(k)]["independent"];v[1]+=x["false"][str(k)]["greedy"]
    vals=list(clusters.values());rng=random.Random(601+k);draws=[];undefined=0
    for _ in range(2000):
        a=b=0
        for _ in vals:
            x,y=rng.choice(vals);a+=x;b+=y
        if a:draws.append(1-b/a)
        else:undefined+=1
    draws.sort()
    return {"clusters":len(vals),"draws":len(draws),"undefined":undefined,
            "interval_95":[draws[int(.025*(len(draws)-1))],draws[int(.975*(len(draws)-1))]] if draws else None}
def run(c,group):
    checks=exact_controls()
    vocabulary={t:i for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    revs=[(r.document_id,tuple(vocabulary[t] for t in r.tokens)) for r in c.revisions]
    n=len(revs);width=(n+7)//8;allmask=(1<<n)-1
    train,test=sample_queries(revs,group)
    pool=set(p for _,q,_ in train for p in pairs(q))
    uni={};bi={p:0 for p in pool};strings=[]
    t=perf_counter_ns()
    for i,(_,ts) in enumerate(revs):
        bit=1<<i
        for u in set(ts):uni[u]=uni.get(u,0)|bit
        for p in pairs(ts)&pool:bi[p]|=bit
        strings.append("|"+"|".join(map(str,ts))+"|")
    build_ns=perf_counter_ns()-t
    def oracle(q):
        needle="|"+"|".join(map(str,q))+"|"
        return sum(1<<i for i,s in enumerate(strings) if needle in s)
    # A separately expressed full-string membership oracle for every stored pair.
    for p,v in bi.items():
        if v!=oracle(p):raise AssertionError("pair oracle")
        checks+=1
    edges={p:{} for p in pool};freq=Counter()
    train_rows=[]
    for i,(_,q,_) in enumerate(train):
        u=intersect(q,uni,allmask);truth=oracle(q)
        if truth&~u:raise AssertionError("unigram false negative")
        checks+=1;train_rows.append((u,truth))
        for p in pairs(q):
            freq[p]+=1
            eliminated=u&~bi[p]
            if eliminated&truth:raise AssertionError("certificate false negative")
            checks+=1
            if eliminated:edges[p][i]=eliminated
    selections={};train_coverage={};storage={};fit_ns={}
    for k in BUDGETS:
        start=perf_counter_ns();g=greedy(edges,k);fit_ns[str(k)]=perf_counter_ns()-start
        rng=random.Random(20261204+k);rr=sorted(pool);rng.shuffle(rr)
        sels={"greedy":g,"independent":independent(edges,k),"frequency":sorted(pool,key=lambda p:(-freq[p],p))[:k],"random":rr[:k],"unigram":[]}
        selections[k]={name:set(v) for name,v in sels.items()};train_coverage[str(k)]={};storage[str(k)]={}
        for name,ps in selections[k].items():
            cov={}
            for p in ps:
                for i,v in edges[p].items():cov[i]=cov.get(i,0)|v
            train_coverage[str(k)][name]=sum(v.bit_count() for v in cov.values())
            blob=struct.pack("<8sII",b"CDGCERT1",n,len(ps))+b"".join(struct.pack("<II",*p)+bi[p].to_bytes(width,"little") for p in sorted(ps))
            if len(blob)!=16+len(ps)*(8+width):raise AssertionError("byte budget")
            # Independent serialization round trip.
            got={}
            for pos in range(16,len(blob),8+width):
                p=struct.unpack_from("<II",blob,pos);got[p]=int.from_bytes(blob[pos+8:pos+8+width],"little")
            if got!={p:bi[p] for p in ps}:raise AssertionError("codec")
            checks+=len(ps)
            storage[str(k)][name]={"bytes":len(blob),"sha256":hashlib.sha256(blob).hexdigest(),"selected":len(ps)}
    rows=[]
    for doc,q,swap in test:
        u=intersect(q,uni,allmask);truth=oracle(q)
        if truth&~u:raise AssertionError("unigram recall")
        row={"origin":h(doc),"query":h(q),"length":len(q),"swapped":swap,"true":truth.bit_count(),"unigram_candidates":u.bit_count(),"false":{}}
        for k in BUDGETS:
            row["false"][str(k)]={}
            for name,ps in selections[k].items():
                m=u
                for p in pairs(q)&ps:m&=bi[p]
                if truth&~m or m&~u:raise AssertionError("filter recall")
                row["false"][str(k)][name]=(m&~truth).bit_count();checks+=1
        rows.append(row)
    summary={}
    for k in BUDGETS:
        totals={name:sum(x["false"][str(k)][name] for x in rows) for name in selections[k]}
        base=totals["independent"];gain=1-totals["greedy"]/base if base else None
        summary[str(k)]={"false_candidates":totals,"relative_reduction_vs_independent":gain,"bootstrap":bootstrap(rows,k)}
    return {"schema":"cdg-temporal-certificate-coverage-v1","source":c.provenance,"histories":len(c.active),"revisions":n,
            "train_queries":len(train),"test_queries":len(test),"train_origins":len(set(d for d,_,_ in train)),
            "test_origins":len(set(d for d,_,_ in test)),"query_overlap":0,"origin_overlap":0,"candidate_pool":len(pool),
            "train_query_hashes":[h(q) for _,q,_ in train],"train_coverage":train_coverage,"storage":storage,"fit_ns":fit_ns,"build_ns":build_ns,
            "test_positive_queries":sum(x["true"]>0 for x in rows),"test_swapped_queries":sum(x["swapped"] for x in rows),
            "summary":summary,"test_rows":rows,"checks":checks,"mismatches":0,
            "limits":["fixed archives, transductive disjoint query origins, exposed source family","candidate count not wall-clock or end-to-end retrieval performance",
                      "equal fixed-size records; no compressed-budget guarantee","trusted immutable index, no update/receipt/corruption claims",
                      "cluster bootstrap conditional on query-generation design; no external generalization"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group);v=run(c,a.group)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({k:x for k,x in v.items() if k not in ("test_rows","train_query_hashes")},sort_keys=True))
