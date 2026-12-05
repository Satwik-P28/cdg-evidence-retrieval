"""Cross-family statistical coding, sealed archives and clustered uncertainty."""
import collections,hashlib,io,json,pathlib,random,struct,tempfile,time,urllib.request,zipfile
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase16 as s16
import zstandard as z
ARMS=("local","dictionary","rans0","rans1","adaptive")
SIZES=(1,8,32,128,512,4096)
def require(ok,msg):
    if not ok:raise ValueError(msg)
def download(url,size,sha):
    with urllib.request.urlopen(url,timeout=120) as r:b=r.read(size+1)
    require(len(b)==size and p.sha(b)==sha,"source identity");return b
def sample(docs,exclude=set()):
    unique={};overlap=duplicates=0
    for key,(group,raw) in sorted(docs.items()):
        for i in range(0,len(raw),128):
            b=raw[i:i+128];h=p.sha(b)
            if h in exclude:overlap+=1;continue
            if h in unique:require(unique[h][1]==b,"hash collision");duplicates+=1;continue
            unique[h]=(group,b)
    ids=sorted(unique)[:4096];require(len(ids)==4096,"sample count")
    return [(h,*unique[h]) for h in ids],dict(unique=len(unique),overlap_occurrences=overlap,duplicate_occurrences=duplicates)
def hotpot():
    b=download(p.URL,p.SIZE,p.DIGEST);rows=sorted(json.loads(b),key=lambda r:p.sha(str(r["_id"]).encode()))[640:1280]
    docs={}
    for r in rows:
        for title,ss in r["context"]:
            raw=" ".join(ss).encode();group=" ".join(title.casefold().split());key=p.sha(p.pack([title.encode(),raw]));docs[key]=(group,raw)
    return docs
def scifact():
    b=download("https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip",2816079,"536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165")
    with zipfile.ZipFile(io.BytesIO(b)) as f:
        names=[n for n in f.namelist() if n.endswith("/corpus.jsonl")];require(len(names)==1,"corpus member")
        require(f.getinfo(names[0]).file_size<=64*1024*1024,"expanded cap")
        docs={}
        for line in f.read(names[0]).splitlines():
            r=json.loads(line);k=str(r["_id"]);require(k not in docs,"duplicate source ID")
            docs[k]=(k,(r["title"]+" "+r["text"]).encode())
    return docs
def pack(parts):return p.pack(parts)
def unpack(raw):
    out=[];i=0
    while i<len(raw):
        require(i+8<=len(raw),"prefix");n=int.from_bytes(raw[i:i+8],"big");i+=8
        require(n<=len(raw)-i,"length");out.append(raw[i:i+n]);i+=n
    return out
def model_frame(k,b):
    return pack([bytes([k]),bytes.fromhex(p.sha(b)),b])
def read_model(f):
    k,h,b=unpack(f);require(len(k)==1 and k[0] in (2,3,4) and h==bytes.fromhex(p.sha(b)),"model identity");return k[0],b
def archive(path,records,models,lock,ids):
    used=sorted({r[4] for r in records}&set(models))
    frames={k:model_frame(k,models[k]) for k in used}
    header=p.encoded({"format":"hecg-stat-v1","lock":lock,"count":len(ids)})
    wire=pack([header,pack([frames[k] for k in used]),pack([bytes.fromhex(h) for h in ids]),b"".join(records)])
    path.write_bytes(wire);return frames
def reopen(path,lock,ids):
    h,ms,idx,payload=unpack(path.read_bytes())
    require(json.loads(h)=={"format":"hecg-stat-v1","lock":lock,"count":len(ids)},"archive header")
    require(unpack(idx)==[bytes.fromhex(x) for x in ids],"source identity list")
    models={}
    for f in unpack(ms):
        k,b=read_model(f);require(k not in models,"duplicate model");models[k]=b
    t0=s16.readtable(models[2],1) if 2 in models else None
    t1=s16.readtable(models[3],257) if 3 in models else None
    zd=z.ZstdCompressionDict(models[4]) if 4 in models else None
    records=[];i=0
    while i<len(payload):
        require(i+4<=len(payload),"record prefix");n=int.from_bytes(payload[i:i+4],"big")
        require(37<=n<=len(payload)-i-4,"record bounds");r=payload[i:i+4+n];i+=4+n
        require(r[4] in (0,1) or r[4] in models,"missing model");records.append(r)
    require(len(records)==len(ids),"record count")
    return records,t0,t1,zd
def cluster_ci(records,baseline,groups):
    agg=collections.defaultdict(lambda:[0,0])
    for a,b,g in zip(records,baseline,groups):agg[g][0]+=len(a);agg[g][1]+=len(b)
    vals=list(agg.values());rng=random.Random(20261204);out=[]
    for _ in range(2000):
        draw=[vals[rng.randrange(len(vals))] for _ in vals]
        out.append(1-sum(a for a,b in draw)/sum(b for a,b in draw))
    out.sort();return [out[49],out[1949]],len(vals)
def evaluate(test,models,t0,t1,zd,lock,root):
    Z=z.ZstdCompressor(level=6,dict_data=zd,write_checksum=False,write_content_size=False)
    records={a:[] for a in ARMS};ids=[h for h,_,_ in test];groups=[g for _,g,_ in test]
    for _,_,raw in test:
        r0=s16.record(0,raw,raw);r1=min([r0,s16.record(1,raw,s16.C.compress(raw))],key=lambda r:(len(r),r[4]))
        r4=min([r1,s16.record(4,raw,Z.compress(raw))],key=lambda r:(len(r),r[4]))
        r2=s16.record(2,raw,s16.enc(raw,*t0)[0]);r3=s16.record(3,raw,s16.enc(raw,*t1)[0])
        ra=min([r1,r4,r2,r3],key=lambda r:(len(r),r[4]))
        for a,r in zip(ARMS,[r1,r4,r2,r3,ra]):records[a].append(r)
    report={}
    for a,rr in records.items():
        path=root/(a+".bin");frames=archive(path,rr,models,lock,ids)
        rs,u,v,w=reopen(path,lock,ids);require(rs==rr,"record replay")
        elapsed=0.
        for r,(h,g,raw) in zip(rs,test):
            start=time.perf_counter();got=s16.restore(r,u,v,w);elapsed+=time.perf_counter()-start
            require(got==raw and p.sha(got)==h,"exact replay")
        sessions={}
        for n in SIZES:
            # One 8-byte stream length per model frame, one 8-byte
            # record-list envelope per session; IDs are explicit per record.
            sessions[str(n)]=sum(8+sum(len(r)+40 for r in rr[i:i+n])+sum(8+len(frames[k]) for k in {r[4] for r in rr[i:i+n]} if k in frames) for i in range(0,len(rr),n))
        ci,clusters=cluster_ci(rr,records["dictionary"],groups)
        report[a]=dict(store_bytes=path.stat().st_size,record_bytes=sum(map(len,rr)),model_bytes=sum(8+len(f) for f in frames.values()),expanded_model_bytes=sum({2:512,3:257*512,4:8192}[k] for k in frames),session_bytes=sessions,modes=dict(collections.Counter(r[4] for r in rr)),decode_seconds=elapsed,paired_cluster_record_reduction_ci=ci,clusters=clusters,checks=len(rr),archive_sha256=p.sha(path.read_bytes()))
    # Model digest and malformed-frame controls, not authentication.
    f=model_frame(2,models[2])
    for bad in (f[:-1],f+b"x",f[:-1]+bytes([f[-1]^1])):
        try:read_model(bad)
        except ValueError:pass
        else:raise AssertionError("bad model accepted")
    return report
def main():
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        root=pathlib.Path(t);paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"fit lock")
        docs=s8.load(paths[s8.FILES[0]])
        fit,stats=sample({k:(k,b) for k,(_,b) in docs.items()});raws=[b for _,_,b in fit]
        a,b=s16.fit(raws);models={2:s16.table_bytes(a),3:s16.table_bytes(b),4:z.train_dictionary(8192,raws).as_bytes()}
        t0=s16.readtable(models[2],1);t1=s16.readtable(models[3],257);zd=z.ZstdCompressionDict(models[4])
        exclude={h for h,_,_ in fit};out={}
        for name,loader,digest in (("hotpotqa",hotpot,p.DIGEST),("scifact",scifact,"536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165")):
            test,ts=sample(loader(),exclude);require(not (exclude&{h for h,_,_ in test}),"fit overlap")
            out[name]=dict(sample=ts,arms=evaluate(test,models,t0,t1,zd,{"fit":lock["revision"],"test":digest},root))
            print("Completed",name,flush=True)
        result=dict(scope="cross-family transfer, previously used source families; no QA or device I/O; cluster descriptive intervals",fit_lock=lock,fit_sample=stats,results=out)
    dest=pathlib.Path("evidence/hecg18/results.json");dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
