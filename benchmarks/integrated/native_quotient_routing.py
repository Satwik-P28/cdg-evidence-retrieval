"""Compare actual upstream PyRoaring with integer and quotient revision routing."""
import argparse,hashlib,importlib.metadata,json,random,statistics,struct,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from pyroaring import BitMap
from cdg import Scope
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build,expected
from revision_direct_routing import encode,decode,bits,meet,binding,HEAD,CAP,sha
MAGIC=b"CDGQRD01"
def pack_body(body,e):
    if not 0<len(body)<=CAP:raise ValueError("body cap")
    return HEAD.pack(MAGIC,binding(e),sha(body),len(body))+zstd.ZstdCompressor(level=3,write_checksum=True).compress(body)
def quotient_body(keys,post):
    masks=sorted(set(post.values()));classes={m:i for i,m in enumerate(masks)}
    names=json.dumps(keys,separators=(",",":"),ensure_ascii=True).encode();width=(len(keys)+7)//8
    return (struct.pack("<IIII",len(keys),len(post),len(masks),len(names))+names+
        b"".join(struct.pack("<II",t,classes[m]) for t,m in sorted(post.items()))+
        b"".join(m.to_bytes(width,"little") for m in masks))
def quotient_decode(blob,keys,e):
    if not HEAD.size<len(blob)<=HEAD.size+CAP:raise ValueError("container")
    magic,manifest,digest,n=HEAD.unpack_from(blob)
    if magic!=MAGIC or manifest!=binding(e) or not 16<=n<=CAP:raise ValueError("header")
    frame=blob[HEAD.size:]
    if zstd.frame_content_size(frame)!=n:raise ValueError("frame length")
    body=zstd.ZstdDecompressor().decompress(frame,max_output_size=n,allow_extra_data=False)
    if len(body)!=n or sha(body)!=digest:raise ValueError("digest")
    nr,nt,nc,l=struct.unpack_from("<IIII",body);width=(nr+7)//8
    if nr!=len(keys) or not 0<nc<=nt<=10000000 or l>n-16 or n!=16+l+nt*8+nc*width:raise ValueError("shape")
    if body[16:16+l]!=json.dumps(keys,separators=(",",":"),ensure_ascii=True).encode():raise ValueError("domain")
    mapping={};pos=16+l;last=-1;used=set()
    for _ in range(nt):
        t,k=struct.unpack_from("<II",body,pos);pos+=8
        if t<=last or k>=nc:raise ValueError("mapping")
        mapping[t]=k;last=t;used.add(k)
    if len(used)!=nc:raise ValueError("unused class")
    masks=[];last=0
    for _ in range(nc):
        m=int.from_bytes(body[pos:pos+width],"little");pos+=width
        if m<=last or m>>nr:raise ValueError("mask")
        masks.append(m);last=m
    return mapping,masks
def route(arm,ids,scope,post,mapping,masks,native,native_q,scope_native):
    if arm=="dense":return tuple(bits(meet(ids,post,scope)))
    if arm=="quotient":
        m=scope
        for k in set(ids):
            ix=mapping.get(k)
            if ix is None:return ()
            m&=masks[ix]
            if not m:break
        return tuple(bits(m))
    m=scope_native.copy()
    for t in set(ids):
        if arm=="roaring":
            x=native.get(t)
            if x is None:return ()
        else:
            ix=mapping.get(t)
            if ix is None:return ()
            x=native_q[ix]
        m&=x
        if not m:break
    return tuple(m)
def run(c,root):
    e,build_ns,reopen_ns=build(root/"archive",c,True);g=e.current_generation;original=e._select
    records=original(Scope.all_history(),g);keys=[(r["document_id"],r["revision_id"]) for r in records];ords={k:i for i,k in enumerate(keys)}
    source={r.key:r for r in c.revisions}
    if len(keys)!=len(ords) or set(keys)!=set(source):raise AssertionError("domain")
    post={};sets={};checks=0;t=perf_counter_ns()
    for i,k in enumerate(keys):
        ids={e._vocab_index[t] for t in source[k].tokens};r=records[i]
        if r["frame_sha256"] is not None:actual=set(e._frame(r).positions)
        else:
            ref=e._records[(k[0],e._documents[k[0]]["reference"])]
            actual=set(e._compact_token_array(r,e._shared(r),e._token_array(ref)))
        if ids!=actual:raise AssertionError("source/index")
        checks+=1
        for token in ids:post[token]=post.get(token,0)|(1<<i);sets.setdefault(token,set()).add(i)
    build_post_ns=perf_counter_ns()-t;t=perf_counter_ns()
    dense_blob=encode(keys,post,e);dense_encode_ns=perf_counter_ns()-t;t=perf_counter_ns()
    body=quotient_body(keys,post);qblob=pack_body(body,e);quotient_encode_ns=perf_counter_ns()-t
    (root/"dense").write_bytes(dense_blob);(root/"quotient").write_bytes(qblob)
    t=perf_counter_ns();dense=decode((root/"dense").read_bytes(),keys,e);dense_open_ns=perf_counter_ns()-t
    t=perf_counter_ns();mapping,masks=quotient_decode((root/"quotient").read_bytes(),keys,e);quotient_open_ns=perf_counter_ns()-t
    t=perf_counter_ns();native={k:BitMap(bits(v)) for k,v in dense.items()};native_open_ns=perf_counter_ns()-t
    t=perf_counter_ns();native_q=[BitMap(bits(v)) for v in masks];native_q_open_ns=perf_counter_ns()-t
    for k,v in sets.items():
        if set(bits(dense[k]))!=v or set(bits(masks[mapping[k]]))!=v or set(native[k])!=v or set(native_q[mapping[k]])!=v:raise AssertionError("exact posting")
        checks+=4
    # Rehash malformed inputs to exercise parser, not just transport checksum.
    _,nt,nc,l=struct.unpack_from("<IIII",body);p=16+l
    bad_index=bytearray(body);struct.pack_into("<I",bad_index,p+4,nc)
    bad_mask=bytearray(body);w=(len(keys)+7)//8;bad_mask[p+nt*8:p+nt*8+w]=bytes(w)
    variants=[qblob[:HEAD.size],qblob[:-1],bytes([qblob[0]^1])+qblob[1:],qblob[:10]+bytes([qblob[10]^1])+qblob[11:],pack_body(bytes(bad_index),e),pack_body(bytes(bad_mask),e)]
    corruption=0
    for bad in variants:
        try:quotient_decode(bad,keys,e)
        except (ValueError,zstd.ZstdError,struct.error):corruption+=1
        else:raise AssertionError("malformed input accepted")
    scopes={"active":Scope.active(),"all":Scope.all_history()}
    scope_sets={n:{ords[(r["document_id"],r["revision_id"])] for r in original(s,g)} for n,s in scopes.items()}
    scope_masks={n:sum(1<<i for i in v) for n,v in scope_sets.items()};scope_native={n:BitMap(v) for n,v in scope_sets.items()}
    def route_one(arm,ids,n):return route(arm,ids,scope_masks[n],dense,mapping,masks,native,native_q,scope_native[n])
    arms=("dense","quotient","roaring","quotient_roaring");rng=random.Random(20261204)
    population=sorted(post)+[-1];micro=[]
    for i in range(5000):
        ids=tuple(rng.choice(population) for _ in range(rng.randrange(1,9)));n=rng.choice(tuple(scopes))
        want=set(scope_sets[n])
        for k in ids:want.intersection_update(sets.get(k,()))
        micro.append((ids,n,tuple(sorted(want))))
    micro_blocks=[]
    for _ in range(5):
        order=list(arms);rng.shuffle(order);rng.shuffle(micro);block={}
        for arm in order:
            t=perf_counter_ns()
            for ids,n,want in micro:
                if route_one(arm,ids,n)!=want:raise AssertionError("route oracle")
                checks+=1
            block[arm]=perf_counter_ns()-t
        micro_blocks.append(block)
    qs=random.Random(541).sample(list(c.queries),12)+["cdgabsenttoken9347"]
    jobs=[]
    for q in qs:
        for n,s in scopes.items():
            _,rows=expected(c,q,n=="active");jobs.append((q,n,0,{(x[0],x[1]):x[3] for x in rows}));jobs.append((q,n,1,{(x[0],x[1]):x[4] for x in rows}))
    blocks=[]
    try:
        for _ in range(5):
            order=list(arms);rng.shuffle(order);rng.shuffle(jobs);b={}
            for arm in order:
                times=[]
                for q,n,mode,want in jobs:
                    t=perf_counter_ns();_,ids=e._phrase(q);cand=route_one(arm,ids,n);s=scopes[n]
                    e._select=lambda s2,g2:[records[i] for i in cand] if s2==s and g2==g else original(s2,g2)
                    try:got=(norm_count if mode==0 else norm_matches)(e,q,s)
                    finally:e._select=original
                    times.append(perf_counter_ns()-t)
                    if got!=want:raise AssertionError("exact query")
                    checks+=1
                b[arm]=times
            blocks.append(b)
        base=e.storage_stats().durable_bytes
        med={a:statistics.median(sum(b[a]) for b in blocks) for a in arms}
        return {"source":c.provenance,"revisions":len(keys),"tokens":len(post),"classes":len(masks),"checks":checks,"corruption_rejections":corruption,"mismatches":0,
            "sidecar_bytes":{"dense":len(dense_blob),"quotient":len(qblob)},"archive_bytes":base,
            "build_ns":{"archive":build_ns,"post":build_post_ns,"dense_encode":dense_encode_ns,"quotient_encode":quotient_encode_ns},
            "open_ns":{"archive":reopen_ns,"dense":dense_open_ns,"quotient":quotient_open_ns,"roaring_conversion":native_open_ns,"quotient_roaring_conversion":native_q_open_ns},
            "shallow_memory_bytes":{"dense":sys.getsizeof(dense)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in dense.items()),
                "quotient":sys.getsizeof(mapping)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in mapping.items())+sys.getsizeof(masks)+sum(map(sys.getsizeof,masks)),
                "roaring":sys.getsizeof(native)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in native.items()),
                "quotient_roaring":sys.getsizeof(mapping)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in mapping.items())+sys.getsizeof(native_q)+sum(map(sys.getsizeof,native_q))},
            "micro_blocks_ns":micro_blocks,"blocks_ns":blocks,"median_full_ns":med,"primary_gate":len(qblob)<=.85*len(dense_blob) and med["quotient_roaring"]<=1.10*med["dense"],
            "pyroaring":importlib.metadata.version("pyroaring"),"limits":["immutable source-derived routing, not receipt/update/corruption equivalence","shared warm engine caches; no process RSS","native conversion charged at open, persisted representation is integer quotient","shallow size estimates not allocator measurements; exposed source family"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    with tempfile.TemporaryDirectory() as t:v=run(load(a.root,a.group),Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({k:x for k,x in v.items() if k!="blocks_ns"},sort_keys=True))
