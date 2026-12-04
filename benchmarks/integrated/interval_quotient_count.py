"""Frozen development protocol, not a production index."""
import argparse,bisect,hashlib,itertools,json,random,statistics,struct
from collections import defaultdict
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg.temporal import SharedIndex
from full_history_matched import load

def positions(seq,q):
    return [i for i in range(len(seq)-len(q)+1) if seq[i:i+len(q)]==q]
def weight(a,b,m,o):
    return bisect.bisect_right(o,b-m)-bisect.bisect_left(o,a) if b-a>=m else 0
def build(seqs):
    ref=seqs[0];regions=[];shared=[]
    for i,s in enumerate(seqs):
        if i==0:
            regions.append([(0,len(ref))] if ref else []);shared.append(None)
        else:
            x=SharedIndex.build(ref,s)
            regions.append([(a.ref_start,a.ref_end) for a in x.alignment.regions]);shared.append(x)
    groups=defaultdict(list)
    for i,rs in enumerate(regions):
        for a,b in rs:groups[a,b].append(i)
    quotient=sorted(groups.items())
    # Encode and independently recover the exact extra sidecar.
    raw=struct.pack("<II",len(seqs),len(quotient))+b"".join(
        struct.pack("<III",a,b,len(ids))+b"".join(struct.pack("<I",i) for i in ids)
        for (a,b),ids in quotient)
    pos=8;decoded=[]
    for _ in quotient:
        a,b,k=struct.unpack_from("<III",raw,pos);pos+=12
        ids=list(struct.unpack_from("<"+"I"*k,raw,pos));pos+=4*k
        decoded.append(((a,b),ids))
    if pos!=len(raw) or decoded!=quotient:raise AssertionError("sidecar roundtrip")
    return regions,shared,decoded,raw

def copied(regions,groups,m,o,arm):
    if arm=="baseline":return [sum(weight(a,b,m,o) for a,b in rs) for rs in regions]
    out=[0]*len(regions)
    for (a,b),ids in groups:
        v=weight(a,b,m,o)
        if v:
            for i in ids:out[i]+=v
    return out

def residual(seqs,domains,q):
    return [sum(s[i:i+len(q)]==q for i in starts) for s,starts in zip(seqs,domains)]
def domains(shared,m):return [() if x is None else x.candidate_starts(m) for x in shared]
def exact():
    strings=[s for n in range(5) for s in itertools.product(range(2),repeat=n)]
    qs=[s for n in range(1,4) for s in itertools.product(range(2),repeat=n)]
    checks=0
    for ref in strings:
        seqs=[ref]+strings;regions,shared,groups,raw=build(seqs)
        for q in qs:
            o=positions(ref,q);r=residual(seqs,domains(shared,len(q)),q);truth=[len(positions(s,q)) for s in seqs]
            for arm in ("baseline","quotient"):
                if [x+y for x,y in zip(copied(regions,groups,len(q),o,arm),r)]!=truth:raise AssertionError("exhaustive")
                checks+=len(seqs)
    return checks
def main(c,group):
    rng=random.Random(20261204+group)
    docs=defaultdict(list)
    vocab={t:i for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    for r in c.revisions:docs[r.document_id].append(tuple(vocab[t] for t in r.tokens))
    data=[];stats=defaultdict(int);checks=exact()
    for doc,seqs in sorted(docs.items()):
        if not any(seqs):continue
        t=perf_counter_ns();regions,shared,groups,raw=build(seqs);stats["build_ns"]+=perf_counter_ns()-t
        stats["region_instances"]+=sum(map(len,regions));stats["region_classes"]+=len(groups)
        stats["raw_sidecar_bytes"]+=len(raw);stats["zstd_sidecar_bytes"]+=len(zstd.ZstdCompressor(level=3,write_checksum=True).compress(raw))
        queries=[]
        for m in (1,2,4,8):
            for _ in range(2):
                elig=[s for s in seqs if len(s)>=m]
                if elig:
                    s=rng.choice(elig);i=rng.randrange(len(s)-m+1);q=s[i:i+m]
                    if q not in queries:queries.append(q)
        q=(-1,)
        if q not in queries:queries.append(q)
        t=perf_counter_ns();residual_domains={m:domains(shared,m) for m in set(map(len,queries))};stats["common_domain_build_ns"]+=perf_counter_ns()-t
        stats["common_domain_entries"]+=sum(len(x) for d in residual_domains.values() for x in d)
        for q in queries:
            o=positions(seqs[0],q);truth=[len(positions(s,q)) for s in seqs]
            stats["baseline_rank_calls"]+=2*sum(b-a>=len(q) for rs in regions for a,b in rs)
            stats["quotient_rank_calls"]+=2*sum(b-a>=len(q) for (a,b),_ in groups)
            stats["positive_revisions"]+=sum(x>0 for x in truth)
            stats["revision_query_pairs"]+=len(seqs)
            data.append((doc,seqs,regions,residual_domains[len(q)],groups,q,truth))
    blocks=[]
    for rep in range(5):
        order=list(range(len(data)));rng.shuffle(order);rows=[]
        for j in order:
            doc,seqs,regions,domain,groups,q,truth=data[j]
            arms=["baseline","quotient"];rng.shuffle(arms);row={"doc":hashlib.sha256(doc.encode()).hexdigest(),"job":j}
            for arm in arms:
                t=perf_counter_ns();o=positions(seqs[0],q);t1=perf_counter_ns()
                cp=copied(regions,groups,len(q),o,arm);t2=perf_counter_ns()
                rr=residual(seqs,domain,q);got=[x+y for x,y in zip(cp,rr)];end=perf_counter_ns()
                if got!=truth:raise AssertionError("real query")
                checks+=len(seqs);row[arm]={"full_ns":end-t,"copied_ns":t2-t1}
            rows.append(row)
        blocks.append(rows)
    clusters=defaultdict(lambda:[0,0])
    for rows in blocks:
        for row in rows:
            p=clusters[row["doc"]];p[0]+=row["baseline"]["full_ns"];p[1]+=row["quotient"]["full_ns"]
    vals=list(clusters.values());rr=random.Random(601);draws=[]
    for _ in range(2000):
        v=[rr.choice(vals) for _ in vals];draws.append(sum(x[0] for x in v)/sum(x[1] for x in v))
    draws.sort()
    ratios={metric:[sum(r["baseline"][metric] for r in b)/sum(r["quotient"][metric] for r in b) for b in blocks] for metric in ("full_ns","copied_ns")}
    return {"schema":"cdg-interval-quotient-v1","source":c.provenance,"histories":len(docs),"revisions":len(c.revisions),"queries":len(data),"checks":checks,"mismatches":0,"stats":dict(stats),"ratios":ratios,"median_full":statistics.median(ratios["full_ns"]),"median_copied":statistics.median(ratios["copied_ns"]),"cluster_bootstrap_95":[draws[49],draws[1949]],"clusters":len(vals),"blocks":blocks,"limits":["token-count benchmark only; residual start enumeration is identical, not engine optimized rare-anchor baseline","same exposed source family","sidecar extra bytes, no complete archive or FTS5 comparison","no independent human replication"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    v=main(load(a.root,a.group),a.group);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({k:x for k,x in v.items() if k!="blocks"},sort_keys=True))
