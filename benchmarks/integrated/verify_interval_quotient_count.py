"""Separate verification: reconstruct matching blocks and classify all true
occurrences by their target-region ownership. Recompute summary statistics
from immutable raw timing rows. Same source loader, not human independence."""
import argparse,difflib,hashlib,json,random,statistics
from collections import Counter,defaultdict
from pathlib import Path
from full_history_matched import load

def verify(c,group,report):
    docs=defaultdict(list);vocab={t:i for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    for r in c.revisions:docs[r.document_id].append(tuple(vocab[t] for t in r.tokens))
    assert c.provenance==report["source"] and len(c.revisions)==report["revisions"]
    rng=random.Random(20261204+group);stats=Counter();jobs=[];checks=0
    for doc,seqs in sorted(docs.items()):
        if not any(seqs):continue
        ref=seqs[0];allregions=[]
        for i,s in enumerate(seqs):
            regs=[(0,0,len(ref))] if i==0 and ref else [] if i==0 else [(b.a,b.b,b.size) for b in difflib.SequenceMatcher(None,ref,s,autojunk=False).get_matching_blocks() if b.size]
            allregions.append(regs)
        unique={(a,a+l) for rs in allregions for a,_,l in rs}
        stats["region_instances"]+=sum(len(x) for x in allregions);stats["region_classes"]+=len(unique)
        qs=[]
        for m in (1,2,4,8):
            for _ in range(2):
                elig=[s for s in seqs if len(s)>=m]
                if elig:
                    s=rng.choice(elig);i=rng.randrange(len(s)-m+1);q=s[i:i+m]
                    if q not in qs:qs.append(q)
        if (-1,) not in qs:qs.append((-1,))
        for q in qs:
            m=len(q);stats["baseline_rank_calls"]+=2*sum(l>=m for rs in allregions for _,_,l in rs)
            stats["quotient_rank_calls"]+=2*sum(b-a>=m for a,b in unique)
            # Direct sets of matching positions, not the tested rank algorithm.
            def match(s):return {i for i in range(len(s)-m+1) if all(s[i+j]==v for j,v in enumerate(q))}
            ref_hits=match(ref);weights={(a,b):sum(a<=i and i+m<=b for i in ref_hits) for a,b in unique}
            for s,rs in zip(seqs,allregions):
                hits=match(s);owned={i for i in hits if any(b<=i and i+m<=b+l for a,b,l in rs)}
                translated=set()
                for a,b,l in rs:
                    translated.update(b+i-a for i in ref_hits if a<=i and i+m<=a+l)
                assert translated==owned
                assert sum(weights[a,a+l] for a,b,l in rs)==len(owned)
                assert len(owned)+len(hits-owned)==len(hits)
                stats["positive_revisions"]+=bool(hits);stats["revision_query_pairs"]+=1;checks+=1
            jobs.append(hashlib.sha256(doc.encode()).hexdigest())
    for k,v in stats.items():assert report["stats"][k]==v,(k,v,report["stats"][k])
    assert len(jobs)==report["queries"]
    blocks=report["blocks"];assert len(blocks)==5
    cluster=defaultdict(lambda:[0,0]);ratios=defaultdict(list)
    for b in blocks:
        assert sorted(r["job"] for r in b)==list(range(len(jobs)))
        for r in b:
            assert r["doc"]==jobs[r["job"]]
            for arm in ("baseline","quotient"):
                assert 0<r[arm]["copied_ns"]<=r[arm]["full_ns"]
            v=cluster[r["doc"]];v[0]+=r["baseline"]["full_ns"];v[1]+=r["quotient"]["full_ns"]
        for metric in ("full_ns","copied_ns"):
            ratios[metric].append(sum(r["baseline"][metric] for r in b)/sum(r["quotient"][metric] for r in b))
    assert dict(ratios)==report["ratios"]
    assert statistics.median(ratios["full_ns"])==report["median_full"]
    assert statistics.median(ratios["copied_ns"])==report["median_copied"]
    vals=list(cluster.values());rng=random.Random(601);draws=[]
    for _ in range(2000):
        picked=[vals[rng.randrange(len(vals))] for v in vals];draws.append(sum(x[0] for x in picked)/sum(x[1] for x in picked))
    draws.sort();assert [draws[49],draws[1949]]==report["cluster_bootstrap_95"]
    return {"status":"PASS","group":group,"independent_partition_checks":checks,"timing_rows_recomputed":sum(map(len,blocks)),"bootstrap_draws":2000,"gate_passed":report["median_full"]>=1.15,"limits":"Same loader, alignment algorithm and authoring agent. Recomputes independent occurrence sets and report arithmetic, not actual timing measurement or human replication."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    b=a.report.read_bytes();v=verify(load(a.root,a.group),a.group,json.loads(b));v["report_sha256"]=hashlib.sha256(b).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
