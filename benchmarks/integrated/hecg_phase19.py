"""Frozen learned sentence ranking, group calibration and matched controls."""
import collections,hashlib,json,math,os,pathlib,sys,time,urllib.request
sys.path.insert(0,os.environ["HECG_CORRECTED_SOURCE"])
import hecg_phase1 as p
import hecg_phase3 as s3
import hecg_phase17 as s17
def require(ok,msg):
    if not ok:raise ValueError(msg)
def titles(gold,docs):
    return {" ".join(docs[d][0].casefold().split()) for d,j in gold}
def main():
    import tiktoken
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    tokenizer=tiktoken.get_encoding("cl100k_base")
    with urllib.request.urlopen(p.URL,timeout=120) as response:raw=response.read(p.SIZE+1)
    require(len(raw)==p.SIZE and hashlib.sha256(raw).hexdigest()==p.DIGEST,"source")
    docs,queries,rejected=s3.materialize(json.loads(raw),1280)
    old=set().union(*(titles(g,docs) for _,_,g in queries[:640]))
    new=[q for q in queries[640:] if not titles(q[2],docs)&old]
    groups=s17.group_queries(new,docs)
    split={k:"fit" if int(k[:8],16)%10<6 else "cal" if int(k[:8],16)%10<8 else "eval" for k in groups}
    require(all(sum(x==s for x in split.values())>=10 for s in ("fit","cal","eval")),"insufficient groups")
    t={d:set(p.tokens(title)) for d,(title,_) in docs.items()}
    st={};df=collections.Counter()
    for d,(_,ss) in docs.items():
        for j,b in enumerate(ss):
            c=collections.Counter(p.tokens(b.decode()));st[d,j]=c;df.update(c.keys())
    avg=sum(sum(c.values()) for c in st.values())/len(st);N=len(st)
    idf={x:math.log1p((N-f+.5)/(f+.5)) for x,f in df.items()}
    db=s17.pool_index(docs);data={};X=[];Y=[]
    for g,qs in sorted(groups.items()):
        for qid,q,gold in qs:
            require(qid not in data,"duplicate query")
            top,lex,_=s17.ranks(db,docs,q);qt=set(p.tokens(q));qnorm=" ".join(p.tokens(q));rank={d:i+1 for i,d in enumerate(top)}
            features={}
            for d,j in lex:
                c=st[d,j];length=sum(c.values());inter=qt&set(c)
                bm=sum(idf[x]*c[x]*2.2/(c[x]+1.2*(.25+.75*length/avg)) for x in inter)
                title=" ".join(p.tokens(docs[d][0]))
                features[d,j]=[s3.lexical(q,docs[d][0],docs[d][1][j]),bm,len(qt&t[d]),1/rank[d],1/(j+1),math.log1p(length),float(bool(title) and title in qnorm),len(inter)/max(1,len(qt)),len(inter)/max(1,len(c))]
                if split[g]=="fit":X.append(features[d,j]);Y.append(int((d,j) in gold))
            data[qid]=(g,top,lex,gold,features)
    db.close();require(len(set(Y))==2,"training classes")
    start=time.perf_counter()
    model=make_pipeline(StandardScaler(),LogisticRegression(C=1,class_weight="balanced",max_iter=1000,random_state=20261204))
    model.fit(X,Y);fit_seconds=time.perf_counter()-start
    orders={}
    for qid,(g,top,lex,gold,features) in data.items():
        scores=model.decision_function([features[k] for k in lex]) if lex else []
        orders[qid]={"lexical":lex,"bm25":sorted(lex,key=lambda k:(-features[k][1],k)),"learned":sorted(lex,key=lambda k:k)}
        orders[qid]["learned"]=[k for k,_ in sorted(zip(lex,scores),key=lambda x:(-x[1],x[0]))]
    thresholds={};calibration={}
    for method in ("lexical","bm25","learned"):
        vals=[]
        for g in sorted(groups):
            if split[g]!="cal":continue
            ranks=[]
            for qid,q,gold in groups[g]:
                order=orders[qid][method];pos={k:i+1 for i,k in enumerate(order)}
                if gold<=set(pos):ranks.append(max(pos[k] for k in gold))
            if ranks:vals.append(max(ranks))
        th=s17.threshold(vals);thresholds[method]=th;calibration[method]=dict(eligible_groups=len(vals),threshold=th)
    store=s3.Store(docs)
    for d,(_,ss) in docs.items():
        for j,b in enumerate(ss):
            for shared in (False,True):require(store.read(store.receipt((d,j)),shared)==b,"exact source")
    rows=[]
    for qid,(g,top,lex,gold,features) in data.items():
        if split[g]!="eval":continue
        arms={"full":lex}
        for method,order in orders[qid].items():
            arms[method+"_10"]=order[:10];th=thresholds[method];arms[method+"_cal"]=order if th is None else order[:th]
        for arm,keys in arms.items():
            for k in keys:require(store.read(store.receipt(k),True)==docs[k[0]][1][k[1]],"exact selected")
            rows.append(dict(qid=qid,group=g,arm=arm,eligible=gold<=set(lex),complete=gold<=set(keys),found=len(gold&set(keys)),gold=len(gold),tokens=len(tokenizer.encode_ordinary(s17.render(docs,top,keys))),shared_bytes=store.cost(keys,True),independent_bytes=store.cost(keys,False),sentences=len(keys)))
    full={r["qid"]:r for r in rows if r["arm"]=="full"};base={r["qid"]:r for r in rows if r["arm"]=="lexical_cal"};summary={}
    for arm in sorted({r["arm"] for r in rows}):
        rr=[r for r in rows if r["arm"]==arm];elig=[r for r in rr if r["eligible"]];gg=collections.defaultdict(list)
        for r in elig:gg[r["group"]].append(r["complete"])
        summary[arm]=dict(n=len(rr),complete=sum(r["complete"] for r in rr),eligible=len(elig),eligible_groups=len(gg),complete_groups=sum(all(v) for v in gg.values()),**{k:sum(r[k] for r in rr) for k in ("tokens","shared_bytes","independent_bytes","sentences","found","gold")},vs_full=s17.paired_boot(rr,full),vs_lexical_cal=s17.paired_boot(rr,base))
    result=dict(scope="transductive development; group separated labels, no answer quality",source=p.DIGEST,documents=len(docs),excluded_old_title=640-len(new),groups=dict(collections.Counter(split.values())),queries={s:sum(len(groups[g]) for g in groups if split[g]==s) for s in ("fit","cal","eval")},fit_rows=len(X),fit_positives=sum(Y),fit_seconds=fit_seconds,coefficients=model[-1].coef_.tolist(),calibration=calibration,summary=summary,rows=rows)
    out=pathlib.Path("evidence/hecg19/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n");print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
if __name__=="__main__":main()
