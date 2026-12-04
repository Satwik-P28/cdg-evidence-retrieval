"""Bounded random-access compressed membership directory, development only.

All compressed bytes and index metadata are verified at open. Only requested
posting blocks are decoded; a bounded LRU retains decoded bytes. Trusted
builder, no production update or corruption-equivalence claims.
"""
import argparse,bisect,hashlib,json,random,statistics,struct,sys,tempfile
from collections import OrderedDict
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg import Scope
from document_directory import Directory
from bound_hybrid_directory import binding,pack,unpack,sha,CAP,query
from full_history_matched import load
from exact_copied_locate import build,expected

MAGIC=b"CDGBD1\0\0"
HEAD=struct.Struct("<8s32s32sIIIII")
ROW=struct.Struct("<IIQII")
WIDTHS=(64,256,1024)
CACHE=4

def encode(d,e,block_rows):
    if block_rows not in WIDTHS:raise ValueError("block size")
    docs=d.docs;n=len(docs);width=(n+7)//8
    names=bytearray()
    for name in docs:
        b=name.encode("utf8")
        if not 0<len(b)<=4096:raise ValueError("name")
        names.extend(struct.pack("<H",len(b)));names.extend(b)
    items=sorted(d.postings.items());index=bytearray();payload=bytearray()
    c=zstd.ZstdCompressor(level=3,write_checksum=True)
    for i in range(0,len(items),block_rows):
        rows=items[i:i+block_rows]
        raw=b"".join(struct.pack("<I",t)+v.to_bytes(width,"little") for t,v in rows)
        compressed=c.compress(raw)
        index.extend(ROW.pack(rows[0][0],rows[-1][0],len(payload),len(compressed),len(raw)))
        payload.extend(compressed)
    body=bytes(names+index+payload)
    if not 0<len(body)<=CAP:raise ValueError("container cap")
    return HEAD.pack(MAGIC,binding(e),sha(body),n,len(items),block_rows,len(names),len(index)//ROW.size)+body

class BlockDirectory:
    def __init__(self,data,e,cache_limit=CACHE):
        if not HEAD.size<len(data)<=HEAD.size+CAP or not 0<=cache_limit<=16:raise ValueError("cap")
        magic,manifest,digest,n,nt,rows,names_len,nb=HEAD.unpack_from(data)
        if magic!=MAGIC or manifest!=binding(e) or not 0<n<=1000000 or not 0<nt<=10000000 or rows not in WIDTHS or nb!=(nt+rows-1)//rows:raise ValueError("header")
        body=memoryview(data)[HEAD.size:]
        if sha(body)!=digest:raise ValueError("container digest")
        if names_len+nb*ROW.size>=len(body):raise ValueError("table bounds")
        pos=0;docs=[]
        for _ in range(n):
            if pos+2>names_len:raise ValueError("name header")
            k=struct.unpack_from("<H",body,pos)[0];pos+=2
            if not 0<k<=4096 or pos+k>names_len:raise ValueError("name bounds")
            docs.append(bytes(body[pos:pos+k]).decode("utf8"));pos+=k
        domain=sorted({r["document_id"] for r in e._select(Scope.all_history(),e.current_generation)})
        if pos!=names_len or docs!=domain or docs!=sorted(set(docs)):raise ValueError("document domain")
        self.docs=tuple(docs);self.bits={d:1<<i for i,d in enumerate(docs)}
        self.all=(1<<n)-1;self.n=n;self.width=(n+7)//8
        self.row_size=4+self.width
        self.index=[];self.starts=[];self.cache=OrderedDict();self.cache_limit=cache_limit
        self.decodes=0;self.hits=0;self.peak_cache_bytes=0
        self.data=data;self.payload=HEAD.size+names_len+nb*ROW.size
        last=-1;offset=0
        for i in range(nb):
            a,b,off,z,raw=ROW.unpack_from(body,names_len+i*ROW.size)
            expected=min(rows,nt-i*rows)*self.row_size
            if not last<a<=b or off!=offset or not 0<z<=CAP or raw!=expected or raw>CAP or self.payload+off+z>len(data):raise ValueError("block table")
            self.index.append((a,b,off,z,raw));self.starts.append(a);last=b;offset+=z
        if self.payload+offset!=len(data):raise ValueError("trailing payload")
        self.decoder=zstd.ZstdDecompressor()
    def block(self,i):
        if i in self.cache:
            self.hits+=1;self.cache.move_to_end(i);return self.cache[i]
        a,b,off,z,raw=self.index[i];frame=self.data[self.payload+off:self.payload+off+z]
        if zstd.frame_content_size(frame)!=raw:raise ValueError("frame size")
        block=self.decoder.decompress(frame,max_output_size=raw,allow_extra_data=False)
        if len(block)!=raw:raise ValueError("raw length")
        last=-1
        for j in range(0,raw,self.row_size):
            t=struct.unpack_from("<I",block,j)[0]
            v=int.from_bytes(block[j+4:j+self.row_size],"little")
            if not last<t or not v or v>>self.n:raise ValueError("posting")
            if j==0 and t!=a or j==raw-self.row_size and t!=b:raise ValueError("block range")
            last=t
        self.decodes+=1
        if self.cache_limit:
            self.cache[i]=block
            if len(self.cache)>self.cache_limit:self.cache.popitem(last=False)
            self.peak_cache_bytes=max(self.peak_cache_bytes,sum(map(len,self.cache.values())))
        return block
    def lookup(self,t):
        i=bisect.bisect_right(self.starts,t)-1
        if i<0 or t>self.index[i][1]:return 0
        raw=self.block(i);lo=0;hi=len(raw)//self.row_size
        while lo<hi:
            mid=(lo+hi)//2;k=struct.unpack_from("<I",raw,mid*self.row_size)[0]
            if k<t:lo=mid+1
            else:hi=mid
        pos=lo*self.row_size
        if pos>=len(raw) or struct.unpack_from("<I",raw,pos)[0]!=t:return 0
        return int.from_bytes(raw[pos+4:pos+self.row_size],"little")
    def mask(self,ids):
        out=self.all
        for t in set(ids):
            out &= self.lookup(t)
            if not out:break
        return out
    def reset(self):
        self.cache.clear();self.decodes=0;self.hits=0;self.peak_cache_bytes=0
    def memory_estimate(self):
        return (sys.getsizeof(self.data)+sys.getsizeof(self.docs)+sys.getsizeof(self.bits)
            +sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in self.bits.items())
            +sys.getsizeof(self.index)+sum(sys.getsizeof(row)+sum(map(sys.getsizeof,row)) for row in self.index)
            +sys.getsizeof(self.starts)+sum(map(sys.getsizeof,self.starts))
            +sys.getsizeof(self.cache)+sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in self.cache.items()))

def run(c,root):
    e,build_ns,reopen_ns=build(root/"archive",c,True)
    try:
        d=Directory.build(e);t=perf_counter_ns();dense_blob=pack(d,e,dense=True);dense_build=perf_counter_ns()-t
        t=perf_counter_ns();dense=unpack(dense_blob,e);dense_open=perf_counter_ns()-t
        result={"dense":{"bytes":len(dense_blob),"build_ns":dense_build,"open_ns":dense_open,
                        "memory_estimate":dense.memory_estimate()}}
        readers={"dense":dense};checks=0;rejections=0
        for rows in WIDTHS:
            t=perf_counter_ns();b=encode(d,e,rows);build_t=perf_counter_ns()-t
            path=root/f"directory-{rows}.bin";path.write_bytes(b)
            t=perf_counter_ns();reader=BlockDirectory(path.read_bytes(),e);open_t=perf_counter_ns()-t
            name=f"block{rows}";readers[name]=reader
            for token,v in d.postings.items():
                if reader.lookup(token)!=v:raise AssertionError("posting mismatch")
                checks+=1
            for token in (-1,max(d.postings)+1):
                if reader.lookup(token):raise AssertionError("absent token")
                checks+=1
            for pos in (0,20,45,len(b)-1):
                bad=bytearray(b);bad[pos]^=1
                try:BlockDirectory(bytes(bad),e)
                except (ValueError,zstd.ZstdError,struct.error):rejections+=1
                else:raise AssertionError("corruption accepted")
            reader.reset()
            result[name]={"bytes":len(b),"build_ns":build_t,"open_ns":open_t,
                          "memory_estimate":reader.memory_estimate(),"cache_limit":CACHE}
        rng=random.Random(20261204)
        ids=[e._phrase(q)[1] for q in c.queries]
        tokens=sorted(d.postings)
        ids.extend(tuple(rng.choices(tokens,k=rng.choice((1,2,4,8)))) for _ in range(2048))
        # Direct directory workload includes actual phrases and random rare/common IDs.
        wants=[d.mask(q) for q in ids];blocks=[]
        for rep in range(5):
            order=list(readers);rng.shuffle(order);idx=list(range(len(ids)));rng.shuffle(idx);block={}
            for name in order:
                reader=readers[name]
                if name!="dense":reader.reset()
                t=perf_counter_ns();got=[reader.mask(ids[i]) for i in idx];elapsed=perf_counter_ns()-t
                if got!=[wants[i] for i in idx]:raise AssertionError("mask mismatch")
                checks+=len(ids)
                block[name]={"elapsed_ns":elapsed}
                if name!="dense":
                    block[name].update(decodes=reader.decodes,hits=reader.hits,peak_cache_bytes=reader.peak_cache_bytes,
                                       memory_estimate=reader.memory_estimate())
            blocks.append(block)
        # Actual engine query checks, not a timed engine-wide performance claim.
        for q in random.Random(541).sample(list(c.queries),min(5,len(c.queries))):
            for active in (True,False):
                scope=Scope.active() if active else Scope.all_history()
                _,rows=expected(c,q,active)
                wants2=({(x[0],x[1]):x[3] for x in rows},{(x[0],x[1]):x[4] for x in rows})
                for reader in readers.values():
                    for mode in (0,1):
                        if query(e,reader,q,scope,mode)!=wants2[mode]:raise AssertionError("engine oracle")
                        checks+=1
        return {"schema":"cdg-block-directory-v1","source":c.provenance,"histories":len(c.active),
                "revisions":len(c.revisions),"base_durable_bytes":e.storage_stats().durable_bytes,
                "rows":len(d.postings),"mask_queries":len(ids),"arms":result,"blocks":blocks,
                "checks":checks,"corruption_rejections":rejections,"mismatches":0,
                "limitations":["resident compressed bytes, not mmap or physical I/O",
                    "Python shallow memory estimates, excludes allocator and decoder native state",
                    "directory-only timing; actual engine queries verified but not timed",
                    "trusted builder, immutable archive, no production receipt/update equivalence"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as t:report=run(c,Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n");print(json.dumps(report,sort_keys=True))
