"""Development-only, manifest-bound exact-recall membership directory.

A trusted build from the verified archive is required. A checksum detects
accidental corruption, not an adversary able to replace both data and checksum.
No production receipt, update or crash-durability equivalence claim.
"""
import argparse,hashlib,json,random,struct,tempfile,statistics
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg import Engine,Scope
from document_directory import Directory
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build,expected

HEADER=struct.Struct("<8s32sQ32s")
MAGIC=b"CDGHD1\0\0"
DENSE_MAGIC=b"CDGDD1\0\0"
CAP=64*1024*1024
def sha(b):return hashlib.sha256(b).digest()
def binding(e):
    if e.write:raise ValueError("read-only engine required")
    raw=(e.root/"manifest.json").read_bytes()
    if len(raw)>CAP or json.loads(raw)!=e._manifest():raise ValueError("reader snapshot differs from disk manifest")
    return sha(raw)
def encode(d):
    n=len(d.docs);width=(n+7)//8
    out=bytearray(struct.pack("<II",n,len(d.postings)))
    for name in d.docs:
        s=name.encode("utf8");out.extend(struct.pack("<H",len(s)));out.extend(s)
    idwidth=2 if n<=65536 else 4
    for t,v in sorted(d.postings.items()):
        k=v.bit_count()
        out.extend(struct.pack("<I",t))
        if 4+k*idwidth<width:
            out.append(1);out.extend(struct.pack("<I",k))
            while v:
                bit=v&-v;out.extend((bit.bit_length()-1).to_bytes(idwidth,"little"));v^=bit
        else:
            out.append(0);out.extend(v.to_bytes(width,"little"))
    if len(out)>CAP:raise ValueError("directory cap")
    return bytes(out)
def decode(b):
    if not 8<=len(b)<=CAP:raise ValueError("body cap")
    n,nt=struct.unpack_from("<II",b)
    if not 0<n<=1000000 or nt>10000000:raise ValueError("shape")
    pos=8;docs=[];posts={};width=(n+7)//8;idwidth=2 if n<=65536 else 4
    def take(k):
        nonlocal pos
        if k<0 or pos+k>len(b):raise ValueError("truncated")
        x=b[pos:pos+k];pos+=k;return x
    for _ in range(n):
        k=int.from_bytes(take(2),"little")
        if not 0<k<=4096:raise ValueError("doc length")
        docs.append(take(k).decode("utf8"))
    if docs!=sorted(set(docs)):raise ValueError("docs")
    last=-1
    for _ in range(nt):
        t=int.from_bytes(take(4),"little");mode=take(1)[0]
        if t<=last:raise ValueError("token order")
        if mode==0:v=int.from_bytes(take(width),"little")
        elif mode==1:
            k=int.from_bytes(take(4),"little")
            if not 0<k<=n or 4+k*idwidth>=width:raise ValueError("sparse size")
            v=0;prev=-1
            for _ in range(k):
                i=int.from_bytes(take(idwidth),"little")
                if not prev<i<n:raise ValueError("sparse id")
                v|=1<<i;prev=i
        else:raise ValueError("codec")
        if not v or v>>n:raise ValueError("bitmap")
        posts[t]=v;last=t
    if pos!=len(b):raise ValueError("trailing")
    return Directory(docs,posts)
def pack(d,e,*,dense=False):
    b=d.serialized() if dense else encode(d)
    if not 0<len(b)<=CAP:raise ValueError("body cap")
    return HEADER.pack(DENSE_MAGIC if dense else MAGIC,binding(e),len(b),sha(b))+zstd.ZstdCompressor(level=3,write_checksum=True).compress(b)
def unpack(data,e):
    if not HEADER.size<len(data)<=CAP+HEADER.size:raise ValueError("container cap")
    magic,manifest,n,digest=HEADER.unpack_from(data)
    if magic not in (MAGIC,DENSE_MAGIC) or manifest!=binding(e) or not 0<n<=CAP:raise ValueError("stale or invalid directory")
    compressed=data[HEADER.size:]
    if zstd.frame_content_size(compressed)!=n:raise ValueError("declared frame size")
    payload=zstd.ZstdDecompressor().decompress(compressed,max_output_size=n,allow_extra_data=False)
    if len(payload)!=n or sha(payload)!=digest:raise ValueError("body digest")
    d=Directory.deserialize(payload) if magic==DENSE_MAGIC else decode(payload)
    if tuple(sorted({r["document_id"] for r in e._select(Scope.all_history(),e.current_generation)}))!=d.docs:raise ValueError("document domain")
    return d
def query(e,d,q,scope,mode):
    original=e._select
    _,ids=e._phrase(q);mask=d.mask(ids)
    e._select=lambda s,g:[r for r in original(s,g) if d.bits[r["document_id"]]&mask]
    try:return (norm_count if mode==0 else norm_matches)(e,q,scope)
    finally:e._select=original
def must_reject(data,e):
    try:unpack(data,e)
    except (ValueError,zstd.ZstdError,struct.error):return
    raise AssertionError("accepted invalid sidecar")
def controls(root):
    rng=random.Random(541);checks=0
    # Dense and sparse boundary cases, including 65536/65537 document IDs.
    for n in (1,7,8,9,63,64,65,120,1000,65536,65537):
        docs=[f"d{i:06d}" for i in range(n)]
        posts={i:sum(1<<k for k in rng.sample(range(n),min(n,i+1))) for i in range(9)}
        d=Directory(docs,posts);got=decode(encode(d))
        if got.docs!=d.docs or got.postings!=posts:raise AssertionError("hybrid codec")
        checks+=len(posts)
    with Engine(root,write=True,shared_index=True,compact_shared=True) as e:
        e.add_revision("a","r0",b"alpha alpha beta")
        e.add_revision("b","r0",b"gamma delta")
        g1=e.commit_generation()
        e.add_revision("a","r1",b"alpha epsilon")
        g2=e.commit_generation()
    with Engine(root,write=False,query_cache=False) as e:
        d=Directory.build(e);blob=pack(d,e);d=unpack(blob,e)
        for q in ("alpha","alpha alpha","beta","gamma","epsilon","missing"):
            for s in (Scope.active(g1),Scope.active(g2),Scope.all_history(g1),Scope.all_history(g2),Scope.revision_range(0,2),Scope.revision_range(1,3)):
                for mode,fn in enumerate((norm_count,norm_matches)):
                    if query(e,d,q,s,mode)!=fn(e,q,s):raise AssertionError("scope")
                    checks+=1
        for pos in (0,12,40,len(blob)-1):
            bad=bytearray(blob);bad[pos]^=1;must_reject(bytes(bad),e);checks+=1
        for bad in (blob[:-1],blob[:HEADER.size],blob+b"x"):
            must_reject(bad,e);checks+=1
    with Engine(root,write=False,query_cache=False) as old:
        d_old=Directory.build(old);dense_blob=pack(d_old,old,dense=True)
        if unpack(dense_blob,old).postings!=d_old.postings:raise AssertionError("dense roundtrip")
        checks+=1
        with Engine(root,write=True) as e:
            e.add_revision("c","r0",b"new alpha")
            e.commit_generation()
        must_reject(dense_blob,old);checks+=1
        try:pack(d_old,old,dense=True)
        except ValueError:checks+=1
        else:raise AssertionError("old reader rebound to new manifest")
    with Engine(root,write=False,query_cache=False) as e:
        must_reject(blob,e);checks+=1
        d=unpack(pack(Directory.build(e),e),e)
        if query(e,d,"new",Scope.active(),0)!=norm_count(e,"new",Scope.active()):raise AssertionError("append rebuild")
        checks+=1
    return checks
def run(c,root):
    checks=controls(root/"control")
    e,build_ns,reopen_ns=build(root/"archive",c,True)
    try:
        t=perf_counter_ns();d=Directory.build(e);dir_build_ns=perf_counter_ns()-t
        dense=d.serialized();hybrid=encode(d)
        dense_blob=pack(d,e,dense=True)
        dense_other=unpack(dense_blob,e)
        if dense_other.docs!=d.docs or dense_other.postings!=d.postings:raise AssertionError("dense bound exactness")
        t=perf_counter_ns();blob=pack(d,e);pack_ns=perf_counter_ns()-t
        p=root/"directory.bin";p.write_bytes(blob)
        t=perf_counter_ns();other=unpack(p.read_bytes(),e);unpack_ns=perf_counter_ns()-t
        if other.docs!=d.docs or other.postings!=d.postings:raise AssertionError("codec exactness")
        for r in c.revisions:
            for tok in set(r.tokens):
                if not other.mask((e._vocab_index[tok],))&other.bits[r.document_id]:raise AssertionError("membership")
                checks+=1
        rng=random.Random(20261204)
        qs=rng.sample(list(c.queries),min(10,len(c.queries)))
        for q in qs:
            for active in (True,False):
                scope=Scope.active() if active else Scope.all_history()
                count,rows=expected(c,q,active)
                wants=({(x[0],x[1]):x[3] for x in rows},{(x[0],x[1]):x[4] for x in rows})
                for mode in (0,1):
                    if query(e,other,q,scope,mode)!=wants[mode]:raise AssertionError("source oracle")
                    checks+=1
        return {"schema":"cdg-bound-hybrid-directory-v1","source":c.provenance,
            "histories":len(c.active),"revisions":len(c.revisions),"base_durable_bytes":e.storage_stats().durable_bytes,
            "dense_bytes":len(dense),"dense_zstd_bytes":len(dense_blob),
            "hybrid_uncompressed_bytes":len(hybrid),"bound_hybrid_bytes":len(blob),
            "directory_build_ns":dir_build_ns,"pack_ns":pack_ns,"unpack_ns":unpack_ns,
            "shallow_memory_estimate":other.memory_estimate(),"checks":checks,"mismatches":0,
            "limitations":["trusted offline builder; manifest binds directory to committed archive, not hostile forgery",
                "immutable read-only prototype; stale sidecar rejected and requires rebuild, no incremental writes",
                "not production-integrated; no receipt or altered corruption semantics claim",
                "whole directory decoded at open; memory not reduced; no latency superiority claim"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as t:result=run(c,Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True))
