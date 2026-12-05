"""Fit-only context quantization; exact lossless roundtrip and model cost."""
import collections,heapq,json,math,pathlib,random,struct,tempfile,time
import numpy as np
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase16 as s16
import hecg_phase18 as s18
import zstandard as z
def require(ok,msg):
    if not ok:raise ValueError(msg)
def entropy(v):
    n=float(v.sum());a=v[v>0].astype(float)
    return n*math.log2(n)-float(np.sum(a*np.log2(a))) if n else 0.
def fit(blocks):
    counts=np.zeros((257,256),dtype=np.int64)
    for b in blocks:
        prev=256
        for x in b:counts[prev,x]+=1;prev=x
    base=s16.normalize(list(map(int,counts.sum(axis=0)+1)))
    active={i:counts[i].copy() for i in range(257)};members={i:[i] for i in active}
    e={i:entropy(v) for i,v in active.items()};heap=[]
    def push(i,j):
        i,j=sorted((i,j));d=entropy(active[i]+active[j])-e[i]-e[j]
        require(d>=-1e-6,"entropy merge monotonicity")
        heapq.heappush(heap,(max(0.,d),i,j))
    for i in active:
        for j in range(i+1,257):push(i,j)
    cuts={}
    for k in range(257,0,-1):
        if k in (257,32,16,8,1):
            mapping=[0]*257;rows=[]
            for ix,i in enumerate(sorted(active)):
                for j in members[i]:mapping[j]=ix
                rows.append(s16.normalize([int(a)*4096+64*b for a,b in zip(active[i],base)]) if k>1 else base)
            cuts[k]=(mapping,rows);require(set(mapping)==set(range(k)),"map coverage")
        if k==1:break
        while True:
            _,i,j=heapq.heappop(heap)
            if i in active and j in active:break
        new=257+(257-k);active[new]=active.pop(i)+active.pop(j);members[new]=members.pop(i)+members.pop(j);e[new]=entropy(active[new])
        for other in active:
            if other!=new:push(other,new)
    return cuts
def model_blob(mapping,rows):
    return s16.C.compress(struct.pack(">257H",*mapping)+b"".join(struct.pack(">256H",*r) for r in rows))
def load_model(blob,k):
    raw=s16.D.decompress(blob,max_output_size=514+512*k,allow_extra_data=False)
    require(len(raw)==514+512*k,"model length")
    mapping=list(struct.unpack(">257H",raw[:514]));require(set(mapping)==set(range(k)),"map")
    rows=[list(struct.unpack(">256H",raw[i:i+512])) for i in range(514,len(raw),512)]
    return mapping,rows,s16.cum(rows)
def encode(raw,model):
    mapping,rows,cs=model;state=s16.L;tail=bytearray()
    for i in range(len(raw)-1,-1,-1):
        k=mapping[raw[i-1] if i else 256];b=raw[i];f=rows[k][b]
        while state>=((s16.L>>12)<<8)*f:tail.append(state&255);state>>=8
        state=((state//f)<<12)+(state%f)+cs[k][b]
    return struct.pack(">I",state)+bytes(reversed(tail))
def decode(blob,n,model):
    import bisect
    require(len(blob)>=4 and 0<=n<=128,"payload bounds")
    mapping,rows,cs=model;state=struct.unpack(">I",blob[:4])[0];require(s16.L<=state<s16.L*256,"state")
    out=bytearray();prev=256;i=4
    for _ in range(n):
        k=mapping[prev];slot=state&4095;b=bisect.bisect_right(cs[k],slot)-1
        require(0<=b<256,"symbol");state=rows[k][b]*(state>>12)+slot-cs[k][b]
        while state<s16.L:
            require(i<len(blob),"truncated");state=(state<<8)|blob[i];i+=1
        out.append(b);prev=b
    require(i==len(blob) and state==s16.L,"terminal");return bytes(out)
def gsm(root):
    from huggingface_hub import HfApi,hf_hub_download
    import pyarrow.parquet as pq
    repo="openai/gsm8k";rev="2c868b8af0ba15693ce607396871eb07802efab1";name="main/train-00000-of-00001.parquet"
    info=HfApi().dataset_info(repo,revision=rev,files_metadata=True,token=False)
    require(info.sha==rev and not info.private and not info.gated,"public pinned source")
    f=next(x for x in info.siblings if x.rfilename==name);require(f.lfs and f.size==f.lfs.size and 0<f.size<=20_000_000,"source metadata")
    path=pathlib.Path(hf_hub_download(repo,name,repo_type="dataset",revision=rev,token=False,cache_dir=root));b=path.read_bytes()
    require(len(b)==f.size and p.sha(b)==f.lfs.sha256,"pinned file hash")
    rows=pq.read_table(path,columns=["question","answer"]).to_pylist()
    return {str(i):(str(i),(r["question"]+"\n"+r["answer"]).encode()) for i,r in enumerate(rows)},dict(repo=repo,revision=rev,bytes=f.size,sha256=f.lfs.sha256)
def run(test,models,dictblob,lock,root):
    ids=[h for h,_,_ in test];groups=[g for _,g,_ in test];data=[b for _,_,b in test]
    zd=z.ZstdCompressionDict(dictblob);zc=z.ZstdCompressor(level=6,dict_data=zd,write_checksum=False,write_content_size=False)
    arms={};blobs={}
    for name,k in [("local",0),("dictionary",-1)]+[(f"cluster{k}",k) for k in (1,8,16,32,257)]:
        model=load_model(models[k],k) if k>0 else None;mb=models[k] if k>0 else dictblob if k==-1 else b""
        rr=[]
        for raw in data:
            if k>0:r=s16.record(2,raw,encode(raw,model))
            else:
                choices=[s16.record(0,raw,raw),s16.record(1,raw,s16.C.compress(raw))]
                if k==-1:choices.append(s16.record(4,raw,zc.compress(raw)))
                r=min(choices,key=lambda x:(len(x),x[4]))
            rr.append(r)
        blobs[name]=rr
        mf=p.pack([p.encoded(k),bytes.fromhex(p.sha(mb)),mb]) if mb else b""
        header=p.encoded({"format":"hecg-cluster-v1","lock":lock,"arm":name,"count":len(data)})
        path=root/(name+".bin");path.write_bytes(p.pack([header,mf,p.pack([bytes.fromhex(h) for h in ids]),b"".join(rr)]))
        h,m,index,payload=s18.unpack(path.read_bytes());require(h==header and s18.unpack(index)==[bytes.fromhex(x) for x in ids],"archive identity")
        if mb:
            tag,digest,rb=s18.unpack(m);require(tag==p.encoded(k) and p.sha(rb)==digest.hex(),"model integrity")
            if k>0:model=load_model(rb,k)
            else:zd=z.ZstdCompressionDict(rb)
        recovered=[];i=0
        while i<len(payload):
            require(i+4<=len(payload),"prefix");n=int.from_bytes(payload[i:i+4],"big");require(37<=n<=len(payload)-i-4,"record length")
            r=payload[i:i+4+n];i+=4+n
            if k>0:
                require(r[4]==2,"mode");raw=decode(r[41:],int.from_bytes(r[5:9],"big"),model);require(p.sha(raw)==r[9:41].hex(),"digest")
            else:raw=s16.restore(r,None,None,zd)
            recovered.append(raw)
        require(recovered==data,"exact reconstruction")
        # Model frame plus envelope charged once for each session; fixed-codec
        # model acquisition even if a dictionary session happens to use raw only.
        sessions={str(n):sum(8+sum(len(r)+40 for r in rr[i:i+n])+(8+len(mf) if mf else 0) for i in range(0,len(rr),n)) for n in s18.SIZES}
        arms[name]=dict(store_bytes=path.stat().st_size,model_bytes=len(mf)+(8 if mf else 0),estimated_native_table_bytes=(514+k*(1026+4096)) if k>0 else None,record_bytes=sum(map(len,rr)),sessions=sessions,checks=len(data),sha256=p.sha(path.read_bytes()))
    for name in arms:
        ci,n=s18.cluster_ci(blobs[name],blobs["dictionary"],groups);arms[name]["record_reduction_ci"]=ci;arms[name]["clusters"]=n
    return arms
def main():
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"fit lock")
        fitdata,_=s18.sample({k:(k,b) for k,(_,b) in s8.load(paths[s8.FILES[0]]).items()});raws=[b for _,_,b in fitdata];exclude={h for h,_,_ in fitdata}
        cuts=fit(raws);models={k:model_blob(*v) for k,v in cuts.items()}
        for k,b in models.items():
            m=load_model(b,k);rng=random.Random(k)
            for raw in (b"",bytes(range(128)),bytes(rng.randrange(256) for _ in range(128))):
                blob=encode(raw,m);require(decode(blob,len(raw),m)==raw,"smoke")
                for bad in (blob[:-1],blob+b"x"):
                    try:decode(bad,len(raw),m)
                    except ValueError:pass
                    else:raise ValueError("bad payload")
            try:load_model(b,k+1)
            except (ValueError,z.ZstdError):pass
            else:raise ValueError("bad table accepted")
        d=z.train_dictionary(8192,raws).as_bytes();out={}
        for name,docs,meta in [("hotpotqa",s18.hotpot(),{"sha256":p.DIGEST}),("scifact",s18.scifact(),{"sha256":"536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165"}),("gsm8k",*gsm(root))]:
            test,stats=s18.sample(docs,exclude);out[name]=dict(source=meta,sample=stats,arms=run(test,models,d,{"fit":lock["revision"],"test":meta},root))
            print("Completed",name,flush=True)
        result=dict(scope="fixed fit-only clustering; exposed transfer plus additional public family; no speed or QA claim",fit_lock=lock,model_hashes={str(k):p.sha(v) for k,v in models.items()},results=out)
    path=pathlib.Path("evidence/hecg21/results.json");path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
