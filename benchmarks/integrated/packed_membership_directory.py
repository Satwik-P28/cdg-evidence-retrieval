"""Direct or sorted packed bitmap arrays from the existing bound dense format.
Development prototype. Exact recall requires the trusted directory builder.
"""
import argparse,array,bisect,json,random,statistics,struct,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
from cdg import Scope
from document_directory import Directory
from bound_hybrid_directory import binding,pack,unpack,sha,CAP,HEADER,DENSE_MAGIC,query
from full_history_matched import load
from exact_copied_locate import build,expected

class Bits:
    def __init__(self,docs):self.ordinals={d:i for i,d in enumerate(docs)}
    def __getitem__(self,d):return 1<<self.ordinals[d]

class Packed:
    def __init__(self,blob,e,direct):
        if not HEADER.size<len(blob)<=HEADER.size+CAP:raise ValueError("cap")
        magic,manifest,n,digest=HEADER.unpack_from(blob)
        if magic!=DENSE_MAGIC or manifest!=binding(e) or not 0<n<=CAP:raise ValueError("binding")
        frame=blob[HEADER.size:]
        if zstd.frame_content_size(frame)!=n:raise ValueError("frame size")
        raw=zstd.ZstdDecompressor().decompress(frame,max_output_size=n,allow_extra_data=False)
        if len(raw)!=n or sha(raw)!=digest:raise ValueError("digest")
        magic,nd,nt,w=struct.unpack_from("<8sIII",raw)
        if magic!=b"CDGDIR1\0" or not 0<nd<=1000000 or not 0<nt<=10000000 or w!=(nd+7)//8:raise ValueError("header")
        pos=20;docs=[]
        for _ in range(nd):
            k,=struct.unpack_from("<I",raw,pos);pos+=4
            if not 0<k<=4096 or pos+k>len(raw):raise ValueError("document")
            docs.append(raw[pos:pos+k].decode("utf8"));pos+=k
        domain=sorted({r["document_id"] for r in e._select(Scope.all_history(),e.current_generation)})
        if docs!=domain or len(raw)-pos!=nt*(4+w):raise ValueError("domain")
        self.docs=tuple(docs);self.bits=Bits(docs);self.all=(1<<nd)-1;self.width=w;self.direct=direct
        self.tokens=array.array("I");self.values=bytearray()
        if self.tokens.itemsize!=4:raise ValueError("uint32 ABI")
        last=-1
        for i in range(nt):
            t,=struct.unpack_from("<I",raw,pos);v=raw[pos+4:pos+4+w];pos+=4+w
            b=int.from_bytes(v,"little")
            if t<=last or not b or b>>nd:raise ValueError("posting")
            self.tokens.append(t);self.values.extend(v);last=t
        if direct:
            if (last+1)*w>CAP:raise ValueError("direct capacity")
            data=bytearray((last+1)*w)
            for i,t in enumerate(self.tokens):data[t*w:(t+1)*w]=self.values[i*w:(i+1)*w]
            self.values=data;self.tokens=array.array("I")
        self.values=bytes(self.values)
    def lookup(self,t):
        if t<0:return 0
        w=self.width
        if self.direct:
            i=t
            if i>=len(self.values)//w:return 0
        else:
            i=bisect.bisect_left(self.tokens,t)
            if i==len(self.tokens) or self.tokens[i]!=t:return 0
        return int.from_bytes(self.values[i*w:(i+1)*w],"little")
    def mask(self,ids):
        out=self.all
        for t in set(ids):
            out &= self.lookup(t)
            if not out:break
        return out
    def memory_estimate(self):
        return (sys.getsizeof(self.docs)+sys.getsizeof(self.bits)+sys.getsizeof(self.bits.ordinals)
                +sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in self.bits.ordinals.items())
                +sys.getsizeof(self.tokens)+sys.getsizeof(self.values)+sys.getsizeof(self.all))

def run(c,root):
    e,build_ns,reopen_ns=build(root/"archive",c,True)
    try:
        original=Directory.build(e);blob=pack(original,e,dense=True)
        readers={};arms={};checks=0;rejected=0
        for name,open_fn in (("dense",lambda:unpack(blob,e)),("sorted",lambda:Packed(blob,e,False)),("direct",lambda:Packed(blob,e,True))):
            t=perf_counter_ns();reader=open_fn();elapsed=perf_counter_ns()-t
            readers[name]=reader;arms[name]={"open_ns":elapsed,"memory_estimate":reader.memory_estimate(),"durable_bytes":len(blob)}
            for token,v in original.postings.items():
                if reader.mask((token,))!=v:raise AssertionError("posting")
                checks+=1
            for token in (-1,max(original.postings)+1):
                if reader.mask((token,)):raise AssertionError("absent")
                checks+=1
        for direct in (False,True):
            for pos in (0,20,45,len(blob)-1):
                bad=bytearray(blob);bad[pos]^=1
                try:Packed(bytes(bad),e,direct)
                except (ValueError,zstd.ZstdError,struct.error):rejected+=1
                else:raise AssertionError("corrupt accepted")
        rng=random.Random(20261204);ids=[e._phrase(q)[1] for q in c.queries];tokens=sorted(original.postings)
        ids.extend(tuple(rng.choices(tokens,k=rng.choice((1,2,4,8)))) for _ in range(2048))
        wants=[original.mask(q) for q in ids];blocks=[]
        for _ in range(7):
            order=list(readers);rng.shuffle(order);idx=list(range(len(ids)));rng.shuffle(idx);row={}
            for name in order:
                t=perf_counter_ns();got=[readers[name].mask(ids[i]) for i in idx];elapsed=perf_counter_ns()-t
                if got!=[wants[i] for i in idx]:raise AssertionError("mask")
                checks+=len(ids);row[name]=elapsed
            blocks.append(row)
        sample=random.Random(541).sample(list(c.queries),min(5,len(c.queries)));jobs=[]
        for q in sample:
            for active in (True,False):
                scope=Scope.active() if active else Scope.all_history()
                _,rr=expected(c,q,active)
                wants2=({(x[0],x[1]):x[3] for x in rr},{(x[0],x[1]):x[4] for x in rr})
                for mode in (0,1):jobs.append((q,scope,mode,wants2[mode]))
        end=[]
        for _ in range(3):
            order=list(readers);rng.shuffle(order);rng.shuffle(jobs);row={}
            for name in order:
                t=perf_counter_ns()
                for q,scope,mode,want in jobs:
                    if query(e,readers[name],q,scope,mode)!=want:raise AssertionError("engine")
                    checks+=1
                row[name]=perf_counter_ns()-t
            end.append(row)
        return {"schema":"cdg-packed-directory-v1","source":c.provenance,"histories":len(c.active),
                "revisions":len(c.revisions),"postings":len(original.postings),"arms":arms,"mask_blocks_ns":blocks,
                "engine_blocks_ns":end,"checks":checks,"corruption_rejections":rejected,"mismatches":0,
                "limits":["same on-disk compressed dense format","shallow retained object estimate not RSS or peak construction memory",
                          "warm shared engine caches, small query sample, exposed development group",
                          "direct indexing requires bounded dense token ID domain; production fallback not implemented",
                          "trusted immutable builder; no receipt/update/corruption equivalence claim"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as t:report=run(c,Path(t))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");print(json.dumps(report,sort_keys=True))
