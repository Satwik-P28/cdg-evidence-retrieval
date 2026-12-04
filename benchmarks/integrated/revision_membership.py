"""Exact-recall global routing: document union vs revision-level membership.
Offline source-derived reference index, not a production sidecar.
"""
import argparse,hashlib,json,random,statistics,struct,tempfile,sys
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg import Scope
from document_directory import Directory
from bound_hybrid_directory import pack,unpack
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build,expected

def make_directory(c,e,revision):
    keys=sorted(r.key for r in c.revisions) if revision else sorted({r.document_id for r in c.revisions})
    # Canonical JSON pair prevents delimiter ambiguity.
    names=[json.dumps(k,separators=(",",":"),ensure_ascii=True) for k in keys]
    if len(set(names))!=len(names):raise AssertionError("duplicate keys")
    ords={k:i for i,k in enumerate(keys)};post={}
    for r in c.revisions:
        k=r.key if revision else r.document_id
        bit=1<<ords[k]
        for tok in set(r.tokens):
            tid=e._vocab_index[tok];post[tid]=post.get(tid,0)|bit
    return keys,ords,post

def blob(keys,post):
    names=json.dumps(keys,separators=(",",":"),ensure_ascii=True).encode()
    width=(len(keys)+7)//8
    raw=struct.pack("<III",len(keys),len(post),len(names))+names+b"".join(
        struct.pack("<I",k)+v.to_bytes(width,"little") for k,v in sorted(post.items()))
    return zstd.ZstdCompressor(level=3,write_checksum=True).compress(raw)

def decode(b,keys):
    raw=zstd.ZstdDecompressor().decompress(b,max_output_size=64*1024*1024,allow_extra_data=False)
    n,nt,l=struct.unpack_from("<III",raw)
    width=(n+7)//8
    if n!=len(keys) or json.loads(raw[12:12+l])!=json.loads(json.dumps(keys)) or len(raw)!=12+l+nt*(4+width):raise ValueError("shape")
    pos=12+l;post={};last=-1
    for _ in range(nt):
        t=struct.unpack_from("<I",raw,pos)[0];v=int.from_bytes(raw[pos+4:pos+4+width],"little");pos+=4+width
        if t<=last or not v or v>>n:raise ValueError("posting")
        post[t]=v;last=t
    return post

def run(c,root):
    e,_,_=build(root/"archive",c,True)
    try:
        arms={};maps={};checks=0
        for name in ("doc","revision"):
            t=perf_counter_ns();keys,ords,post=make_directory(c,e,name=="revision");build_ns=perf_counter_ns()-t
            b=blob(keys,post);p=root/(name+".zst");p.write_bytes(b)
            t=perf_counter_ns();other=decode(p.read_bytes(),keys);reopen=perf_counter_ns()-t
            if other!=post:raise AssertionError("roundtrip")
            checks+=len(post)
            maps[name]=(ords,other,(1<<len(keys))-1)
            arms[name]={"bytes":len(b),"build_ns":build_ns,"reopen_ns":reopen,"postings":len(post),
                "keys":len(keys),"memory_estimate":sys.getsizeof(ords)+sys.getsizeof(other)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in other.items())}
        original=e._select
        rng=random.Random(20261204);qs=random.Random(541).sample(list(c.queries),min(12,len(c.queries)))
        jobs=[];candidate_counts={"scan":0,"doc":0,"revision":0}
        for q in qs:
            for active in (True,False):
                scope=Scope.active() if active else Scope.all_history()
                _,rr=expected(c,q,active)
                wants=({(x[0],x[1]):x[3] for x in rr},{(x[0],x[1]):x[4] for x in rr})
                rows=original(scope,e.current_generation);_,ids=e._phrase(q);candidate_counts["scan"]+=len(rows)
                for name,(ords,posts,mask) in maps.items():
                    for tok in set(ids):mask &= posts.get(tok,0)
                    filtered={(r["document_id"],r["revision_id"]) for r in rows if mask&(1<<ords[(r["document_id"],r["revision_id"]) if name=="revision" else r["document_id"]])}
                    if not set(wants[0])<=filtered:raise AssertionError("false negative")
                    candidate_counts[name]+=len(filtered);checks+=1
                for mode in (0,1):jobs.append((q,scope,mode,wants[mode]))
        def call(name,q,scope,mode):
            if name!="scan":
                ords,posts,mask=maps[name];_,ids=e._phrase(q)
                for t in set(ids):mask &= posts.get(t,0)
                e._select=lambda s,g:[r for r in original(s,g) if mask&(1<<ords[(r["document_id"],r["revision_id"]) if name=="revision" else r["document_id"]])]
            try:return (norm_count if mode==0 else norm_matches)(e,q,scope)
            finally:e._select=original
        blocks=[]
        for _ in range(3):
            order=["scan","doc","revision"];rng.shuffle(order);rng.shuffle(jobs);row={}
            for name in order:
                t=perf_counter_ns()
                for q,scope,mode,want in jobs:
                    if call(name,q,scope,mode)!=want:raise AssertionError("engine oracle")
                    checks+=1
                row[name]=perf_counter_ns()-t
            blocks.append(row)
        return {"schema":"cdg-revision-membership-v1","source":c.provenance,"revisions":len(c.revisions),
            "histories":len(c.active),"base_archive_bytes":e.storage_stats().durable_bytes,"arms":arms,
            "candidate_counts":candidate_counts,"blocks_ns":blocks,"checks":checks,"mismatches":0,
            "limits":["exact membership built offline from source tokens, not incrementally maintained",
                "no manifest binding or production receipt semantics for this experiment",
                "compressed storage measured, shallow in-memory estimates; warm shared engine caches",
                "exposed development source, no external baseline in this ablation"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as t:report=run(c,Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n");print(json.dumps(report,sort_keys=True))
