"""Frozen development ablation: scan, direct document/revision routing, native FTS5.
A trusted, immutable source-derived candidate sidecar. Not a production API.
No receipt or skipped-source-corruption equivalence claim.
"""
import argparse,hashlib,json,random,statistics,struct,tempfile
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg import Scope,tokenizer
from corpus import Corpus,Revision
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build,expected
from equiv_arms import FTS5EquivArm
from bound_hybrid_directory import binding
HEAD=struct.Struct("<8s32s32sQ")
MAGIC=b"CDGRDIR1"
CAP=64*1024*1024
def sha(b):return hashlib.sha256(b).digest()
def encode(keys,post,e):
    names=json.dumps(keys,separators=(",",":"),ensure_ascii=True).encode()
    width=(len(keys)+7)//8
    b=struct.pack("<III",len(keys),len(post),len(names))+names+b"".join(
        struct.pack("<I",k)+v.to_bytes(width,"little") for k,v in sorted(post.items()))
    if not 0<len(b)<=CAP:raise ValueError("body cap")
    return HEAD.pack(MAGIC,binding(e),sha(b),len(b))+zstd.ZstdCompressor(level=3,write_checksum=True).compress(b)
def decode(blob,keys,e):
    if not HEAD.size<len(blob)<=HEAD.size+CAP:raise ValueError("container cap")
    magic,manifest,digest,n=HEAD.unpack_from(blob)
    if magic!=MAGIC or manifest!=binding(e) or not 0<n<=CAP:raise ValueError("manifest")
    frame=blob[HEAD.size:]
    if zstd.frame_content_size(frame)!=n:raise ValueError("frame size")
    b=zstd.ZstdDecompressor().decompress(frame,max_output_size=n,allow_extra_data=False)
    if len(b)!=n or sha(b)!=digest:raise ValueError("digest")
    nr,nt,l=struct.unpack_from("<III",b);w=(nr+7)//8
    if nr!=len(keys) or not 0<nt<=10000000 or l>len(b)-12 or len(b)!=12+l+nt*(4+w):raise ValueError("shape")
    if json.loads(b[12:12+l])!=json.loads(json.dumps(keys)):raise ValueError("domain")
    post={};pos=12+l;last=-1
    for _ in range(nt):
        t,=struct.unpack_from("<I",b,pos);v=int.from_bytes(b[pos+4:pos+4+w],"little");pos+=4+w
        if t<=last or not v or v>>nr:raise ValueError("posting")
        post[t]=v;last=t
    return post
def bits(mask):
    while mask:
        low=mask&-mask;yield low.bit_length()-1;mask^=low
def meet(ids,post,all_mask):
    mask=all_mask
    for t in set(ids):
        mask &= post.get(t,0)
        if not mask:break
    return mask
def run(c,root):
    by_key={r.key:r for r in c.revisions}
    compact,build_ns,reopen_ns=build(root/"compact",c,True)
    e=compact;g=e.current_generation;original=e._select
    records=original(Scope.all_history(),g)
    keys=[(r["document_id"],r["revision_id"]) for r in records];ords={k:i for i,k in enumerate(keys)}
    if len(ords)!=len(keys) or set(keys)!=set(by_key):raise AssertionError("revision domain")
    docs=sorted({k[0] for k in keys});dord={d:i for i,d in enumerate(docs)}
    doc_to_rev=[0]*len(docs)
    for i,k in enumerate(keys):doc_to_rev[dord[k[0]]]|=1<<i
    scopes={"active":Scope.active(),"all_history":Scope.all_history()}
    smasks={n:sum(1<<ords[(r["document_id"],r["revision_id"])] for r in original(s,g)) for n,s in scopes.items()}
    if smasks["all_history"]!=(1<<len(keys))-1:raise AssertionError("scope mask")
    t=perf_counter_ns();rev={};doc={};checks=0
    for i,k in enumerate(keys):
        rec=records[i];source=by_key[k];ids={e._vocab_index[t] for t in source.tokens}
        if rec["frame_sha256"] is not None:
            actual=set(e._frame(rec).positions)
        else:
            ref=e._records[(k[0],e._documents[k[0]]["reference"])]
            actual=set(e._compact_token_array(rec,e._shared(rec),e._token_array(ref)))
        if actual!=ids:raise AssertionError("source/index token set")
        checks+=1
        for token in ids:
            rev[token]=rev.get(token,0)|(1<<i)
            doc[token]=doc.get(token,0)|(1<<dord[k[0]])
    dir_build=perf_counter_ns()-t;directory={};sizes={};open_ns={};encode_ns={}
    for name,domain,post in (("document",docs,doc),("revision",keys,rev)):
        t=perf_counter_ns();b=encode(domain,post,e);encode_ns[name]=perf_counter_ns()-t
        p=root/(name+".zst");p.write_bytes(b);sizes[name]=p.stat().st_size
        t=perf_counter_ns();directory[name]=decode(p.read_bytes(),domain,e);open_ns[name]=perf_counter_ns()-t
        if directory[name]!=post:raise AssertionError("codec")
        checks+=len(post)
        for j in (0,20,45,len(b)-1):
            bad=bytearray(b);bad[j]^=1
            try:decode(bytes(bad),domain,e)
            except (ValueError,zstd.ZstdError,struct.error):checks+=1
            else:raise AssertionError("corruption accepted")
    vocab={t:"t"+format(i+1,"x") for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    fc=Corpus(c.name,tuple(Revision(r.document_id,r.revision_id,r.source,tuple(vocab[t] for t in r.tokens)) for r in c.revisions),c.active,c.queries,c.provenance)
    vb=json.dumps(vocab,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    t=perf_counter_ns();f=FTS5EquivArm(fc,root,build=True)
    vp=f.root/"token-vocabulary.json";vp.write_bytes(vb);f.close();fts_build=perf_counter_ns()-t
    t=perf_counter_ns();f=FTS5EquivArm(fc,root,build=False);vocab=json.loads(vp.read_bytes());fts_open=perf_counter_ns()-t
    jobs=[];candidate_counts={k:0 for k in ("scan","document","revision")}
    rng=random.Random(20261204)
    qs=random.Random(541).sample(list(c.queries),min(12,len(c.queries)))
    if "cdgabsenttoken9347" not in qs:qs.append("cdgabsenttoken9347")
    def mask(name,ids,scope):
        if name=="scan":return smasks[scope]
        if name=="document":
            dm=meet(ids,directory[name],(1<<len(docs))-1);rm=0
            for i in bits(dm):rm|=doc_to_rev[i]
            return rm&smasks[scope]
        return meet(ids,directory[name],(1<<len(keys))-1)&smasks[scope]
    for q in qs:
        for name,s in scopes.items():
            _,rr=expected(c,q,name=="active")
            want=({(x[0],x[1]):x[3] for x in rr},{(x[0],x[1]):x[4] for x in rr})
            _,ids=e._phrase(q)
            for arm in candidate_counts:
                m=mask(arm,ids,name);candidate_counts[arm]+=m.bit_count()
                if any(not m&(1<<ords[k]) for k in want[0]):raise AssertionError("false negative")
                checks+=1
            for mode in (0,1):jobs.append((q,name,mode,want[mode]))
    def call(arm,q,name,mode):
        s=scopes[name]
        if arm=="fts5":
            f.active=set(c.active) if name=="active" else set(by_key)
            ts=tuple(vocab.get(t,"t0") for t in tokenizer.tokenize_phrase(q))
            return (f.count if mode==0 else f.matches)(q,ts)
        if arm!="scan":
            _,ids=e._phrase(q);m=mask(arm,ids,name)
            e._select=lambda s2,g2:[records[i] for i in bits(m)] if g2==g and s2==s else original(s2,g2)
        try:return (norm_count if mode==0 else norm_matches)(e,q,s)
        finally:e._select=original
    arms=("scan","document","revision","fts5");blocks=[]
    try:
        for _ in range(5):
            order=list(arms);rng.shuffle(order);rng.shuffle(jobs);block={}
            for arm in order:
                times={name+"_"+mode:[] for name in scopes for mode in ("count","locate")}
                for q,name,mode,want in jobs:
                    t=perf_counter_ns();actual=call(arm,q,name,mode);dt=perf_counter_ns()-t
                    if actual!=want:raise AssertionError("query "+arm)
                    checks+=1;times[name+"_"+("count" if mode==0 else "locate")].append(dt)
                block[arm]=times
            blocks.append(block)
        base=e.storage_stats().durable_bytes
        return {"schema":"cdg-revision-direct-routing-v1","source":c.provenance,
                "histories":len(c.active),"revisions":len(keys),"source_bytes":sum(len(r.source) for r in c.revisions),
                "candidate_counts":candidate_counts,"query_count":len(qs),"checks":checks,"mismatches":0,
                "durable_bytes":{"scan":base,"document":base+sizes["document"],"revision":base+sizes["revision"],"fts5":f.storage()["durable_bytes"]+vp.stat().st_size},
                "directory_bytes":sizes,"shared_directory_build_ns":dir_build,"directory_encode_ns":encode_ns,
                "directory_open_ns":open_ns,"engine_build_ns":build_ns,"engine_reopen_ns":reopen_ns,
                "fts_build_ns":fts_build,"fts_open_ns":fts_open,"blocks":blocks,
                "limitations":["offline source-derived immutable candidate index, no production receipt or corruption equivalence",
                    "precomputed active/all-history current-generation scope masks; older/range scopes not accelerated here",
                    "same compact engine and warm caches shared across arms; exposed development source",
                    "FTS5 uses reversible token IDs and same CDC4096 source/byte span storage",
                    "no standalone RSS or isolated engine memory claim"]}
    finally:e.close();f.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as t:v=run(c,Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,indent=2)+"\n")
    summary={k:y for k,y in v.items() if k!="blocks"}
    summary["median_total_ns"]={arm:{k:statistics.median(sum(b[arm][k]) for b in v["blocks"]) for k in v["blocks"][0][arm]} for arm in v["blocks"][0]}
    print(json.dumps(summary,sort_keys=True))
