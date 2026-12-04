"""Development-only matched-budget evidence granularity comparison."""
import argparse
import hashlib
import itertools
import json
import pathlib
import time
import urllib.request
import os
import sys
sys.path.insert(0,os.environ['HECG_CORRECTED_SOURCE'])
import hecg_phase1 as p
import hecg_phase3 as s3

BUDGETS=(256,512,768,1024)
MODES=("independent","shared","adaptive")

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def dp(groups, budget):
    # Each option: token count, integer objective, tuple of evidence keys.
    # Exactly one option per group, including empty.
    states={0:(0,(),())}
    for group in groups:
        new={}
        for used,(score,choices,keys) in states.items():
            for option,(n,v,k) in enumerate(group):
                require(n>=0,"negative token cost")
                t=used+n
                if t>budget:
                    continue
                candidate=(score+v,choices+(option,),keys+k)
                old=new.get(t)
                if old is None or candidate[0]>old[0] or (candidate[0]==old[0] and candidate[1]<old[1]):
                    new[t]=candidate
        require(bool(new),"no feasible option")
        states=new
    t,(v,_,keys)=min(states.items(),key=lambda item:(-item[1][0],item[0],item[1][1]))
    return t,v,keys

def smoke():
    gs=[[(0,0,()),(2,5,("a",)),(4,8,("a","b"))],
        [(0,0,()),(1,2,("c",)),(3,9,("d",))],
        [(0,0,()),(3,8,("e",))]]
    for budget in range(11):
        choices=[]
        for inds in itertools.product(*(range(len(g)) for g in gs)):
            opts=[g[i] for g,i in zip(gs,inds)]
            n=sum(o[0] for o in opts)
            if n<=budget:
                choices.append((n,sum(o[1] for o in opts),inds,sum((o[2] for o in opts),())))
        expected=min(choices,key=lambda x:(-x[1],x[0],x[2]))
        require(dp(gs,budget)==(expected[0],expected[1],expected[3]),"DP parity")
    docs={}
    for title,ss in [("a",(b"same",b"same",b"")),("b",(b"x"*500,b"y")),("c",(b"z"*1000,))]:
        docs[s3.identity(title,ss)]=(title,ss)
    store=s3.Store(docs)
    keys=list(store.frames)
    for mask in range(1<<len(keys)):
        chosen=[k for j,k in enumerate(keys) if mask>>j&1]
        groups={}
        for k in chosen:groups.setdefault(k[0],[]).append(k)
        i,s,a=acquisition(store,chosen)
        require((i,s,a)==acquisition(store,chosen+chosen),"duplicate accounting")
        if not chosen:
            require((i,s,a)==(0,0,0),"empty cost");continue
        for mode,actual in [(False,i),(True,s)]:
            require(actual==56+sum(store.cost(ks,mode)-56 for ks in groups.values()),"envelope decomposition")
        expected=min(56+sum(store.cost(ks,mode)-56+1 for ks,mode in zip(groups.values(),assignment))
                     for assignment in itertools.product((False,True),repeat=len(groups)))
        require(a==expected,"mixed mode optimum")
    print("DP and 64-subset framed accounting controls passed")

def contains(haystack,needle):
    return bool(needle) and any(haystack[i:i+len(needle)]==needle for i in range(len(haystack)-len(needle)+1))

def features(query,topdocs,docs):
    q=set(p.tokens(query))
    titles={i:p.tokens(docs[i][0]) for i in topdocs}
    values={}; lexical={}; tokens={}; bydoc={}
    for i in topdocs:
        ranked=[]
        for j,raw in enumerate(docs[i][1]):
            key=(i,j)
            terms=p.tokens(raw.decode())
            tokens[key]=len(terms)
            bridges=sum(1 for d,t in titles.items() if d!=i and (len(t)>1 or (t and len(t[0])>=4)) and contains(terms,t))
            lexical[key]=1+8*len(q&set(terms))
            values[key]=lexical[key]+12*bridges
            ranked.append(key)
        bydoc[i]=sorted(ranked,key=lambda k:(-values[k],k))
    return values,lexical,tokens,bydoc

def pack_greedy(order,tokens,budget):
    chosen=[]; used=0
    for k in order:
        if used+tokens[k]<=budget:
            used+=tokens[k];chosen.append(k)
    return tuple(chosen)

def acquisition(store,keys):
    bydoc={}
    for k in keys:
        bydoc.setdefault(k[0],[]).append(k)
    independent=store.cost(keys,False)
    shared=store.cost(keys,True)
    adaptive=56+sum(min(store.cost(ks,False),store.cost(ks,True))-56+1 for ks in bydoc.values()) if bydoc else 0
    return independent,shared,adaptive

def options(store,values,tokens,bydoc,mode):
    out=[]
    for i,ranked in bydoc.items():
        group=[(0,0,())];total=0;reward=12
        for n,k in enumerate(ranked,1):
            total+=tokens[k];reward+=values[k]
            prefix=tuple(ranked[:n])
            cost=acquisition(store,prefix)[MODES.index(mode)]-56
            group.append((total,reward-(cost+63)//64,prefix))
        out.append(group)
    return out

def evaluate(records,limit):
    docs,queries,rejected=s3.materialize(records,limit)
    store=s3.Store(docs)
    state=p.build({i:(title,b" ".join(ss)) for i,(title,ss) in docs.items()})
    rows=[]
    for qid,q,gold in queries:
        t0=time.perf_counter_ns()
        topdocs,_,_,_=p.rank(state,q,"zlib_flat",10)
        values,lexical,tokens,bydoc=features(q,topdocs,docs)
        allkeys=tuple(k for ks in bydoc.values() for k in ks)
        lex=sorted(allkeys,key=lambda k:(-lexical[k],k))
        first=[min(ks,key=lambda k:(-lexical[k],k)) for ks in bydoc.values() if ks]
        seen=set(first)
        diverse=first+[k for k in lex if k not in seen]
        prep=time.perf_counter_ns()-t0
        def record(arm,budget,keys,ns):
            unique=set(keys)
            require(len(unique)==len(keys) and unique<=set(allkeys),"invalid keys")
            used=sum(tokens[k] for k in keys)
            require(budget is None or used<=budget,"budget exceeded")
            # Reconstruct exact bytes, not timed as part of selection.
            for k in keys:
                expected=docs[k[0]][1][k[1]]
                require(store.read(store.receipt(k),False)==expected,"independent mismatch")
                require(store.read(store.receipt(k),True)==expected,"shared mismatch")
            i,s,a=acquisition(store,keys)
            rows.append(dict(qid=qid,arm=arm,budget=budget,complete=gold<=unique,
                found=len(gold&unique),gold=len(gold),tokens=used,
                independent_bytes=i,shared_bytes=s,adaptive_bytes=a,selection_ns=ns,
                keys=keys))
        record("full_top10",None,allkeys,prep)
        for budget in BUDGETS:
            for arm,order in (("lexical",lex),("diversity",diverse)):
                start=time.perf_counter_ns()
                keys=pack_greedy(order,tokens,budget)
                record(arm,budget,keys,prep+time.perf_counter_ns()-start)
            for mode in MODES:
                start=time.perf_counter_ns()
                groups=options(store,values,tokens,bydoc,mode)
                _,_,keys=dp(groups,budget)
                record("dp_"+mode,budget,keys,prep+time.perf_counter_ns()-start)
    baseline={r["qid"]:r["complete"] for r in rows if r["arm"]=="full_top10"}
    summary={}
    for arm,budget in sorted({(r["arm"],r["budget"]) for r in rows},key=lambda x:(x[0],x[1] or 0)):
        rr=[r for r in rows if r["arm"]==arm and r["budget"]==budget]
        summary[arm+":"+str(budget)]={"queries":len(rr),"complete":sum(r["complete"] for r in rr),
            "lost_complete_vs_full":sum(baseline[r["qid"]] and not r["complete"] for r in rr),
            "gained_complete_vs_full":sum(r["complete"] and not baseline[r["qid"]] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("found","gold","tokens","independent_bytes","shared_bytes","adaptive_bytes","selection_ns")}}
    return dict(scope="exposed development; corrected framed logical request bytes with mixed-mode discriminator; regex tokens; no LLM or disk I/O",
        queries=limit,documents=len(docs),duplicate_title_rejections=rejected,generation=store.generation,
        independent_store_bytes=store.bytes(False),shared_store_bytes=store.bytes(True),
        dual_store_bytes_upper=store.bytes(False)+store.bytes(True),
        summary=summary,rows=rows)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke",action="store_true")
    ap.add_argument("--output",default="evidence/hecg4-framed/results.json")
    args=ap.parse_args()
    smoke()
    if args.smoke:
        return
    with urllib.request.urlopen(p.URL,timeout=90) as response:
        raw=response.read(p.SIZE+1)
    require(len(raw)==p.SIZE and hashlib.sha256(raw).hexdigest()==p.DIGEST,"dataset identity")
    result=evaluate(json.loads(raw),128)
    result["dataset_sha256"]=p.DIGEST
    path=pathlib.Path(args.output)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))

if __name__=="__main__":
    main()
