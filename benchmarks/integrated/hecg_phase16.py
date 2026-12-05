"""Shared static statistical coding and adaptive per-block codec choice."""
import bisect,collections,hashlib,json,math,pathlib,random,struct,tempfile,time
import hecg_phase1 as p
import hecg_phase8 as s8
import zstandard as z
M=4096;BITS=12;L=1<<23
C=z.ZstdCompressor(level=6,write_checksum=False,write_content_size=False)
D=z.ZstdDecompressor()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def normalize(weights):
    total=sum(weights);require(total>0 and len(weights)==256,"weights")
    quot=[divmod(int(w)*(M-256),total) for w in weights]
    fs=[q+1 for q,r in quot]
    for i in sorted(range(256),key=lambda i:(-quot[i][1],i))[:M-sum(fs)]:fs[i]+=1
    require(sum(fs)==M and min(fs)>=1,"frequency");return fs
def fit(blocks):
    global_counts=[1]*256;rows=[[0]*256 for _ in range(257)]
    for raw in blocks:
        prev=256
        for b in raw:global_counts[b]+=1;rows[prev][b]+=1;prev=b
    base=normalize(global_counts)
    return [base],[normalize([row[b]*M+64*base[b] for b in range(256)]) for row in rows]
def cum(freqs):
    out=[]
    for row in freqs:
        r=[0]
        for f in row:r.append(r[-1]+f)
        require(r[-1]==M and len(row)==256 and min(row)>0,"table")
        out.append(r)
    return out
def table_bytes(rows):return C.compress(b"".join(struct.pack(">256H",*r) for r in rows))
def readtable(blob,n):
    raw=D.decompress(blob,max_output_size=n*512,allow_extra_data=False)
    require(len(raw)==n*512,"table length")
    rows=[list(struct.unpack(">256H",raw[i:i+512])) for i in range(0,len(raw),512)]
    return rows,cum(rows)
def enc(raw,rows,cs):
    state=L;tail=bytearray();loss=0.0
    for i in range(len(raw)-1,-1,-1):
        k=0 if len(rows)==1 else raw[i-1] if i else 256;b=raw[i]
        f=rows[k][b];a=cs[k][b]
        while state>=((L>>BITS)<<8)*f:tail.append(state&255);state>>=8
        state=((state//f)<<BITS)+(state%f)+a
        loss-=math.log2(f/M)
    return struct.pack(">I",state)+bytes(reversed(tail)),loss
def dec(blob,n,rows,cs):
    require(len(blob)>=4 and 0<=n<=512,"rANS bounds")
    state=struct.unpack(">I",blob[:4])[0];require(L<=state<L*256,"initial state")
    i=4;out=bytearray();prev=256
    for _ in range(n):
        k=0 if len(rows)==1 else prev
        slot=state&(M-1);b=bisect.bisect_right(cs[k],slot)-1
        require(0<=b<256,"symbol")
        state=rows[k][b]*(state>>BITS)+slot-cs[k][b]
        while state<L:
            require(i<len(blob),"truncated rANS")
            state=(state<<8)|blob[i];i+=1
        out.append(b);prev=b
    require(i==len(blob) and state==L,"terminal state")
    return bytes(out)
def record(mode,raw,blob):
    body=bytes([mode])+struct.pack(">I",len(raw))+bytes.fromhex(p.sha(raw))+blob
    return struct.pack(">I",len(body))+body
def restore(rec,t0,t1,zd):
    require(len(rec)>=41 and struct.unpack(">I",rec[:4])[0]==len(rec)-4,"record length")
    mode=rec[4];n=struct.unpack(">I",rec[5:9])[0];h=rec[9:41];b=rec[41:]
    require(n<=512,"raw cap")
    if mode==0:raw=b
    elif mode==1:raw=D.decompress(b,max_output_size=max(1,n),allow_extra_data=False)
    elif mode==2:raw=dec(b,n,*t0)
    elif mode==3:raw=dec(b,n,*t1)
    elif mode==4:raw=z.ZstdDecompressor(dict_data=zd).decompress(b,max_output_size=max(1,n),allow_extra_data=False)
    else:raise ValueError("mode")
    require(len(raw)==n and bytes.fromhex(p.sha(raw))==h,"record digest")
    return raw
def boot(a,b):
    rng=random.Random(20261204);n=len(a);vals=[]
    for _ in range(2000):
        ids=[rng.randrange(n) for _ in range(n)]
        vals.append(1-sum(a[i] for i in ids)/sum(b[i] for i in ids))
    vals.sort();return [vals[49],vals[1949]]
def evaluate(docs,size):
    unique={}
    for _,raw in docs.values():
        for i in range(0,len(raw),size):
            b=raw[i:i+size];h=p.sha(b)
            require(h not in unique or unique[h]==b,"collision");unique[h]=b
    ids=sorted(unique);require(len(ids)>=8192,"fit/test size")
    fitblocks=[unique[k] for k in ids[:4096]];test=[unique[k] for k in ids[4096:8192]]
    start=time.perf_counter();a,b=fit(fitblocks);w0=table_bytes(a);w1=table_bytes(b);t0=readtable(w0,1);t1=readtable(w1,257)
    require(t0[0]==a and t1[0]==b,"serialized model")
    zd=z.train_dictionary(8192,fitblocks);dw=zd.as_bytes();zd=z.ZstdCompressionDict(dw)
    Z=z.ZstdCompressor(level=6,dict_data=zd,write_checksum=False,write_content_size=False)
    build=time.perf_counter()-start
    rng=random.Random(7)
    for raw in [b"",bytes(range(256)),bytes([0])*512,bytes(rng.randrange(256) for _ in range(512)),b"x"]:
        for mode,t in [(2,t0),(3,t1)]:
            blob,_=enc(raw,*t);r=record(mode,raw,blob)
            require(restore(r,t0,t1,zd)==raw,"fixture")
            for bad in (r[:-1],r[:9]+bytes([r[9]^1])+r[10:],struct.pack(">I",len(r)-3)+r[4:]+b"x"):
                try:restore(bad,t0,t1,zd)
                except (ValueError,z.ZstdError):pass
                else:raise AssertionError("corruption accepted")
    arms=("raw","zstd","dictionary","rans0","rans1","adaptive")
    metrics={k:dict(records=[],cold=0,decode_seconds=0.,modes=collections.Counter(),encode_seconds=0.) for k in arms}
    model={0:0,1:0,2:len(w0)+4,3:len(w1)+4,4:len(dw)+4};loss=[0.,0.]
    for raw in test:
        start=time.perf_counter();r0=record(0,raw,raw);ts=[time.perf_counter()-start]
        start=time.perf_counter();r1=min([r0,record(1,raw,C.compress(raw))],key=lambda x:(len(x),x[4]));ts.append(time.perf_counter()-start)
        start=time.perf_counter();r4=min([r1,record(4,raw,Z.compress(raw))],key=lambda x:(len(x),x[4]));ts.append(time.perf_counter()-start)
        start=time.perf_counter();blob,l0=enc(raw,*t0);r2=record(2,raw,blob);ts.append(time.perf_counter()-start)
        start=time.perf_counter();blob,l1=enc(raw,*t1);r3=record(3,raw,blob);ts.append(time.perf_counter()-start)
        start=time.perf_counter();ra=min([r0,r1,r2,r3],key=lambda x:(len(x),x[4]));ta=time.perf_counter()-start
        loss[0]+=l0;loss[1]+=l1
        for arm,r,et in zip(arms,[r0,r1,r4,r2,r3,ra],[ts[0],sum(ts[:2]),sum(ts[:3]),ts[3],ts[4],sum(ts[:2])+ts[3]+ts[4]+ta]):
            m=metrics[arm];m["encode_seconds"]+=et;start=time.perf_counter()
            require(restore(r,t0,t1,zd)==raw,"exact test")
            m["decode_seconds"]+=time.perf_counter()-start;m["records"].append(len(r));m["cold"]+=len(r)+model[r[4]];m["modes"][r[4]]+=1
    out={}
    for arm,m in metrics.items():
        used=sum(model[k] for k in m["modes"]);records=m["records"]
        # Complete stream: four-byte record-count field plus used tagged model frames.
        # Each model record also needs a one-byte model identifier.
        models=used+sum(k in (2,3,4) for k in m["modes"])
        out[arm]=dict(store_bytes=sum(records)+models+4,warm_record_bytes=sum(records),cold_record_model_bytes=m["cold"]+sum(v for k,v in m["modes"].items() if k in (2,3,4)),model_bytes=models,mode_counts=dict(m["modes"]),encode_seconds=m["encode_seconds"],decode_seconds=m["decode_seconds"],record_savings_vs_zstd_ci=boot(records,metrics["zstd"]["records"]))
    return dict(block_size=size,unique_blocks=len(unique),fit=4096,test=4096,raw_bytes=sum(map(len,test)),build_seconds=build,models={"rans0":len(w0),"rans1":len(w1),"zstd_dict":len(dw)},bits_per_byte=[x/sum(map(len,test)) for x in loss],arms=out,exact_checks=len(test)*len(arms))
def main():
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        paths,lock=s8.acquire(pathlib.Path(t),expected["revision"]);require(lock==expected,"lock")
        docs=s8.load(paths[s8.FILES[0]])
        result=dict(scope="same-corpus disjoint block identities, not source-independent; descriptive iid-block intervals; no semantic or physical I/O claim",lock=lock,results=[evaluate(docs,size) for size in (128,512)])
    out=pathlib.Path("evidence/hecg16/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
