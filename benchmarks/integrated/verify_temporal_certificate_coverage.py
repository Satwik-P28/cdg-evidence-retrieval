"""Independent computational cross-check of frozen v1; no import of candidate code.
Uses Python sets of (query, revision) pairs, not candidate bitmap arithmetic.
Same authorship context and loader: this is not independent human replication.
"""
import argparse,hashlib,json,random,struct,itertools
from collections import Counter,defaultdict
from pathlib import Path
from full_history_matched import load
def digest(x):return hashlib.sha256(repr(x).encode()).hexdigest()
def adjacent(q):return frozenset((q[i],q[i+1]) for i in range(len(q)-1))
def verify(c,group,report):
    vocab={t:i for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    docs=defaultdict(list);tokens=[]
    for r in c.revisions:
        seq=tuple(vocab[t] for t in r.tokens);tokens.append(seq)
        if len(seq)>=4:docs[r.document_id].append(seq)
    rng=random.Random(20261204+group);split={};seen=set()
    for name in ("train","test"):
        rows=[]
        for d in sorted(docs):
            is_test=int(digest(("split-v1",d))[:8],16)%3==0
            if is_test!=(name=="test"):continue
            accepted=0
            for _ in range(72):
                s=rng.choice(docs[d]);length=rng.choice((2,3,4));j=rng.randrange(len(s)-length+1);q=s[j:j+length]
                swap=bool(rng.getrandbits(1))
                if swap:q=(q[1],q[0])+q[2:]
                if q in seen:continue
                seen.add(q);rows.append((d,q,swap));accepted+=1
                if accepted==12:break
        split[name]=rows
    assert report["train_query_hashes"]==[digest(q) for _,q,_ in split["train"]]
    assert report["train_queries"]==len(split["train"]) and report["test_queries"]==len(split["test"])
    assert report["train_origins"]==len({d for d,_,_ in split["train"]}) and report["test_origins"]==len({d for d,_,_ in split["test"]})
    assert report["source"]==c.provenance and report["revisions"]==len(tokens)
    assert not ({d for d,_,_ in split["train"]}&{d for d,_,_ in split["test"]})
    assert not ({q for _,q,_ in split["train"]}&{q for _,q,_ in split["test"]})
    u=defaultdict(set);p=defaultdict(set)
    pool=set().union(*(adjacent(q) for _,q,_ in split["train"]))
    for i,s in enumerate(tokens):
        for t in set(s):u[t].add(i)
        for pair in adjacent(s)&pool:p[pair].add(i)
    def candidates(q):return set.intersection(*(u[t] for t in set(q)))
    # Source tuple comparison, independent of delimiter-string oracle.
    def truth(q,cand):
        return {r for r in cand if any(tokens[r][j:j+len(q)]==q for j,t in enumerate(tokens[r]) if t==q[0])}
    edges={pair:set() for pair in pool};freq=Counter()
    for i,(_,q,_) in enumerate(split["train"]):
        cand=candidates(q)
        for pair in adjacent(q):
            freq[pair]+=1;edges[pair].update((i,r) for r in cand-p[pair])
    selections={}
    for k in (32,128):
        cover=set();remaining=set(pool);g=[]
        for _ in range(min(k,len(pool))):
            pair=min(remaining,key=lambda a:(-len(edges[a]-cover),a))
            cover.update(edges[pair]);remaining.remove(pair);g.append(pair)
        rr=sorted(pool);random.Random(20261204+k).shuffle(rr)
        selected={"greedy":g,"independent":sorted(pool,key=lambda a:(-len(edges[a]),a))[:k],
                  "frequency":sorted(pool,key=lambda a:(-freq[a],a))[:k],"random":rr[:k],"unigram":[]}
        selections[k]={name:set(v) for name,v in selected.items()}
        for name,sel in selections[k].items():
            covered=set().union(*(edges[a] for a in sel)) if sel else set()
            assert len(covered)==report["train_coverage"][str(k)][name]
            n=len(tokens);width=(n+7)//8
            raw=struct.pack("<8sII",b"CDGCERT1",n,len(sel))
            for a in sorted(sel):
                bitmap=bytearray(width)
                for i in p[a]:bitmap[i//8]|=1<<(i%8)
                raw+=struct.pack("<II",*a)+bitmap
            assert len(raw)==report["storage"][str(k)][name]["bytes"]
            assert hashlib.sha256(raw).hexdigest()==report["storage"][str(k)][name]["sha256"]
    totals={str(k):Counter() for k in (32,128)}
    clusters={str(k):defaultdict(lambda:[0,0]) for k in (32,128)}
    assert len(report["test_rows"])==len(split["test"])
    comparisons=0
    for (d,q,swap),row in zip(split["test"],report["test_rows"]):
        cand=candidates(q);positive=truth(q,cand)
        assert (row["origin"],row["query"],row["length"],row["swapped"],row["true"],row["unigram_candidates"])==(digest(d),digest(q),len(q),swap,len(positive),len(cand))
        for k in (32,128):
            for name,sel in selections[k].items():
                got=set(cand)
                for a in adjacent(q)&sel:got.intersection_update(p[a])
                assert positive<=got
                false=len(got-positive);assert row["false"][str(k)][name]==false
                totals[str(k)][name]+=false;comparisons+=1
            v=clusters[str(k)][digest(d)];v[0]+=row["false"][str(k)]["independent"];v[1]+=row["false"][str(k)]["greedy"]
    for k in (32,128):
        key=str(k);v=report["summary"][key];assert dict(totals[key])==v["false_candidates"]
        base=totals[key]["independent"];gain=1-totals[key]["greedy"]/base if base else None
        assert v["relative_reduction_vs_independent"]==gain
        vals=list(clusters[key].values());rng=random.Random(601+k);out=[];undefined=0
        for _ in range(2000):
            pairs=[vals[rng.randrange(len(vals))] for __ in vals]
            a=sum(x[0] for x in pairs);b=sum(x[1] for x in pairs)
            if a:out.append(1-b/a)
            else:undefined+=1
        out.sort();ci=[out[int(.025*(len(out)-1))],out[int(.975*(len(out)-1))]] if out else None
        assert v["bootstrap"]=={"clusters":len(vals),"draws":len(out),"undefined":undefined,"interval_95":ci}
    return {"status":"PASS","group":group,"test_arm_comparisons":comparisons,"train_selection_digests_verified":10,
            "bootstrap_draws_reproduced":4000,"limits":"Separate implementation, same authoring agent and source loader; not independent human replication. Tuple oracle checks unigram candidates; logical unigram necessity excludes other revisions."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    b=a.report.read_bytes();v=verify(load(a.root,a.group),a.group,json.loads(b));v["report_sha256"]=hashlib.sha256(b).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
