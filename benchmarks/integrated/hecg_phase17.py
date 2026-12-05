"""Group-calibrated complete-evidence context selection, exposed development."""
import collections, fractions, hashlib, json, math, os, pathlib, random, sqlite3, sys, time, urllib.request
sys.path.insert(0,os.environ["HECG_CORRECTED_SOURCE"])
import hecg_phase1 as p
import hecg_phase3 as s3

def require(ok,msg):
    if not ok:raise ValueError(msg)
def group_queries(queries,docs):
    parent=list(range(len(queries)))
    def find(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    owner={}
    for i,(_,_,gold) in enumerate(queries):
        for d,_ in gold:
            title=" ".join(docs[d][0].casefold().split())
            if title in owner:union(i,owner[title])
            else:owner[title]=i
    groups=collections.defaultdict(list)
    for i,q in enumerate(queries):groups[find(i)].append(q)
    out={}
    for g in groups.values():
        key=p.sha(p.encoded(sorted(q[0] for q in g)));out[key]=g
    return out
def pool_index(docs):
    db=sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE ft USING fts5(id UNINDEXED,title,body)")
    db.executemany("INSERT INTO ft VALUES(?,?,?)",[(d,t,b" ".join(ss).decode()) for d,(t,ss) in sorted(docs.items())])
    db.commit();return db
def ranks(db,docs,q):
    expr=" OR ".join('"'+t.replace('"','""')+'"' for t in sorted(set(p.tokens(q))))
    top=[r[0] for r in db.execute("SELECT id FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),id LIMIT 10",(expr,))] if expr else []
    pool=[(d,j) for d in top for j in range(len(docs[d][1]))]
    score=lambda k:(-s3.lexical(q,docs[k[0]][0],docs[k[0]][1][k[1]]),k)
    lexical=sorted(pool,key=score)
    perdoc=[sorted([(d,j) for j in range(len(docs[d][1]))],key=score) for d in top]
    diverse=[r[i] for i in range(max(map(len,perdoc),default=0)) for r in perdoc if i<len(r)]
    require(set(lexical)==set(diverse)==set(pool),"rank coverage")
    return top,lexical,diverse
def threshold(values):
    n=len(values);k=(9*(n+1)+9)//10
    return sorted(values)[k-1] if n and k<=n else None
def count(t,n,kind):
    if t is None:return n
    return min(n,(t.numerator*n)//t.denominator if kind=="fraction" else int(t))
def render(docs,top,keys):
    selected=set(keys)
    return json.dumps([[docs[d][0],[[j,s.decode()] for j,s in enumerate(docs[d][1]) if (d,j) in selected]] for d in top if any(k[0]==d for k in selected)],ensure_ascii=False,separators=(",",":"))
def paired_boot(rows,base):
    groups=collections.defaultdict(list)
    for r in rows:groups[r["group"]].append((r,base[r["qid"]]))
    ag=[]
    for g in groups.values():
        ag.append((len(g),sum(int(r["complete"])-int(b["complete"]) for r,b in g),sum(r["tokens"] for r,b in g),sum(b["tokens"] for r,b in g)))
    rng=random.Random(20261204);diff=[];saving=[]
    for _ in range(2000):
        sample=[ag[rng.randrange(len(ag))] for _ in ag]
        diff.append(sum(x[1] for x in sample)/sum(x[0] for x in sample))
        denom=sum(x[3] for x in sample);saving.append(1-sum(x[2] for x in sample)/denom if denom else 0.)
    diff.sort();saving.sort()
    return dict(complete_diff_ci=[diff[49],diff[1949]],token_reduction_ci=[saving[49],saving[1949]])
def main():
    import tiktoken
    tokenizer=tiktoken.get_encoding("cl100k_base")
    with urllib.request.urlopen(p.URL,timeout=90) as response:raw=response.read(p.SIZE+1)
    require(len(raw)==p.SIZE and hashlib.sha256(raw).hexdigest()==p.DIGEST,"pinned source")
    docs,queries,rejected=s3.materialize(json.loads(raw),640);queries=queries[128:]
    groups=group_queries(queries,docs);require(sum(map(len,groups.values()))==512,"group coverage")
    train={k for k in groups if int(k[:8],16)%2==0};test=set(groups)-train
    require(len(train)>=10 and len(test)>=10,"group count")
    db=pool_index(docs);store=s3.Store(docs)
    for d,(_,ss) in docs.items():
        for j,b in enumerate(ss):
            for shared in (False,True):require(store.read(store.receipt((d,j)),shared)==b,"source readback")
    ranked={};by_group={}
    for g,qs in groups.items():
        for qid,q,gold in qs:
            top,lex,div=ranks(db,docs,q);ranked[qid]=(top,lex,div,gold);by_group[qid]=g
    db.close()
    methods={"lex_absolute":(1,"absolute"),"lex_fraction":(1,"fraction"),"diverse_fraction":(2,"fraction")}
    thresholds={};calibration={}
    for arm,(idx,kind) in methods.items():
        scores=[]
        for g in sorted(train):
            eligible=[]
            for qid,_,gold in groups[g]:
                order=ranked[qid][idx];pos={k:i+1 for i,k in enumerate(order)}
                if gold<=set(pos):
                    m=max(pos[k] for k in gold)
                    eligible.append(fractions.Fraction(m,len(order)) if kind=="fraction" else m)
            if eligible:scores.append(max(eligible))
        t=threshold(scores);thresholds[arm]=t;calibration[arm]=dict(groups=len(scores),threshold=str(t) if t is not None else "all",target=.9)
    rows=[]
    for g in sorted(test):
        for qid,_,gold in groups[g]:
            top,lex,div,_=ranked[qid];eligible=gold<=set(lex)
            arms={"full":lex,"fixed10":lex[:10]}
            for arm,(idx,kind) in methods.items():
                order=ranked[qid][idx];arms[arm]=order[:count(thresholds[arm],len(order),kind)]
            for arm,keys in arms.items():
                for k in keys:require(store.read(store.receipt(k),True)==docs[k[0]][1][k[1]],"selected readback")
                rows.append(dict(qid=qid,group=g,arm=arm,eligible=eligible,complete=gold<=set(keys),found=len(gold&set(keys)),gold=len(gold),sentences=len(keys),tokens=len(tokenizer.encode_ordinary(render(docs,top,keys))),shared_bytes=store.cost(keys,True),independent_bytes=store.cost(keys,False)))
    base={r["qid"]:r for r in rows if r["arm"]=="full"};summary={}
    for arm in ("full","fixed10",*methods):
        rr=[r for r in rows if r["arm"]==arm];eligible=[r for r in rr if r["eligible"]]
        gg=collections.defaultdict(list)
        for r in eligible:gg[r["group"]].append(r["complete"])
        summary[arm]=dict(n=len(rr),eligible=len(eligible),complete=sum(r["complete"] for r in rr),conditional_complete=sum(r["complete"] for r in eligible),eligible_groups=len(gg),complete_eligible_groups=sum(all(v) for v in gg.values()),
            **{k:sum(r[k] for r in rr) for k in ("found","gold","sentences","tokens","shared_bytes","independent_bytes")},**paired_boot(rr,base))
    result=dict(scope="development transductive, group-calibration diagnostic; no established exchangeability or answer quality",source=p.DIGEST,documents=len(docs),rejected=rejected,calibration_groups=len(train),evaluation_groups=len(test),calibration_queries=sum(len(groups[g]) for g in train),evaluation_queries=len(base),calibration=calibration,summary=summary,rows=rows)
    out=pathlib.Path("evidence/hecg17/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
if __name__=="__main__":main()
