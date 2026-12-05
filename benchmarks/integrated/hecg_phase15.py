"""Compact microblock archive with one integrity frame per accessible container."""
import collections,json,pathlib,struct,tempfile,time
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase12 as s12
from hecg_phase10 import questions
import zstandard as z

C=z.ZstdCompressor(level=6,write_checksum=False,write_content_size=False)
D=z.ZstdDecompressor()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def varint(n):
    require(type(n) is int and 0<=n<2**32,"uint32")
    out=bytearray()
    while n>=128:out.append((n&127)|128);n>>=7
    out.append(n);return bytes(out)
def getvar(raw,i):
    start=i;n=0
    for shift in range(0,35,7):
        require(i<len(raw),"truncated varint");b=raw[i];i+=1;n|=(b&127)<<shift
        if b<128:
            require(n<2**32 and raw[start:i]==varint(n),"noncanonical varint");return n,i
    raise ValueError("oversized varint")
def frame(raw):
    c=C.compress(raw);mode=int(len(c)<len(raw))
    return bytes([mode])+struct.pack(">I",len(raw))+bytes.fromhex(p.sha(raw))+(c if mode else raw)
def restore(f):
    require(len(f)>=37 and f[0] in (0,1),"frame")
    n=struct.unpack(">I",f[1:5])[0];require(n<=128*1024*1024,"frame cap")
    raw=D.decompress(f[37:],max_output_size=max(1,n),allow_extra_data=False) if f[0] else f[37:]
    require(len(raw)==n and bytes.fromhex(p.sha(raw))==f[5:37],"integrity")
    return raw
def provenance(k,r,b,ids):
    meta=p.encoded([k,r]);return frame(varint(len(meta))+meta+bytes.fromhex(p.sha(b))+varint(len(b))+varint(len(ids))+b"".join(varint(i) for i in ids))
def parseprov(f):
    b=restore(f);n,i=getvar(b,0);require(i+n+32<=len(b),"metadata bounds")
    k,r=json.loads(b[i:i+n]);i+=n;h=b[i:i+32].hex();i+=32
    size,i=getvar(b,i);count,i=getvar(b,i);require(0<count<=len(b)-i,"id count")
    ids=[]
    for _ in range(count):a,i=getvar(b,i);ids.append(a)
    require(i==len(b),"trailing provenance")
    return k,r,h,size,ids
def group(raws):
    return frame(b"".join(varint(len(b))+b for b in raws))
def members(f,count):
    raw=restore(f);out=[];i=0
    for _ in range(count):
        n,i=getvar(raw,i);require(i+n<=len(raw),"member bounds");out.append(raw[i:i+n]);i+=n
    require(i==len(raw),"trailing group");return out,len(raw)
def build(docs,lock,size,g,path):
    start=time.perf_counter();raw=[];byhash={};provs=[];pd=[];offset=0
    for k,(r,b) in sorted(docs.items()):
        ids=[]
        for x in s12.split(b,size):
            h=p.sha(x)
            if h not in byhash:byhash[h]=len(raw);raw.append(x)
            require(raw[byhash[h]]==x,"collision");ids.append(byhash[h])
        f=provenance(k,r,b,ids);pd.append(struct.pack(">II",offset,len(f)));provs.append(f);offset+=len(f)
    gd=[];fs=[];offset=0
    for i in range(0,len(raw),g):
        xs=raw[i:i+g];f=group(xs);gd.append(struct.pack(">IIII",i,len(xs),offset,len(f)));fs.append(f);offset+=len(f)
    parts=[p.encoded(lock),struct.pack(">III",size,g,len(raw)),b"".join(pd),b"".join(provs),b"".join(gd),b"".join(fs)]
    path.write_bytes(p.pack(parts))
    return dict(store_bytes=path.stat().st_size,provenance_bytes=len(parts[2])+len(parts[3]),directory_bytes=len(parts[4]),payload_bytes=len(parts[5]),blocks=len(raw),groups=len(fs),build_seconds=time.perf_counter()-start)
def openarchive(path):
    lock,layout,pd,ps,gd,gs=s12.unpack(path.read_bytes());size,g,n=struct.unpack(">III",layout)
    require(g in (1,8) and size in (0,128,512),"layout")
    require(len(pd)%8==len(gd)%16==0,"directories")
    prov={};off=0
    for i in range(0,len(pd),8):
        o,length=struct.unpack(">II",pd[i:i+8]);require(o==off and o+length<=len(ps),"provenance coverage")
        f=ps[o:o+length];k,r,h,sz,ids=parseprov(f);require(k not in prov and all(x<n for x in ids),"provenance IDs");prov[k]=(r,h,sz,ids,f);off+=length
    require(off==len(ps) and list(prov)==sorted(prov),"provenance order")
    groups=[];off=pos=0
    for i in range(0,len(gd),16):
        a,count,o,length=struct.unpack(">IIII",gd[i:i+16]);require(a==pos and 0<count<=g and count==min(g,n-pos) and o==off and o+length<=len(gs),"group coverage")
        groups.append((count,gs[o:o+length]));off+=length;pos+=count
    require(off==len(gs) and pos==n,"group coverage total")
    return lock,layout,g,prov,groups
def fetch(a,keys,prefix):
    lock,layout,g,prov,groups=a
    keys=list(dict.fromkeys(keys));cache={};work=0;out={}
    for k in keys:
        _,h,n,ids,_=prov[k];target=min(n,128) if prefix else n;got=bytearray()
        for i in ids:
            j=i//g
            if j not in cache:
                cache[j],w=members(groups[j][1],groups[j][0]);work+=w
            got+=cache[j][i%g]
            if prefix and len(got)>=target:break
        if not prefix:require(len(got)==n and p.sha(got)==h,"source digest")
        out[k]=bytes(got[:target])
    cost=48+len(lock)+len(layout)+sum(8+len(prov[k][4]) for k in keys)+sum(16+len(groups[j][1]) for j in cache) if keys else 0
    return out,cost,work
def smoke(root):
    docs={"a":({"title":"café"},b"x"*257),"b":({},b"")}
    path=root/"fixture.bin";build(docs,{"test":1},128,8,path);a=openarchive(path)
    require(fetch(a,["a","b"],False)[0]=={k:b for k,(_,b) in docs.items()},"fixture")
    f=a[4][0][1]
    for bad in (f[:-1],f[:5]+bytes([f[5]^1])+f[6:],f[:1]+b"\xff"*4+f[5:]):
        try:restore(bad)
        except (ValueError,z.ZstdError):pass
        else:raise AssertionError("bad frame accepted")
    try:members(frame(b"\x7f"),1)
    except ValueError:pass
    else:raise AssertionError("bad member accepted")
def main():
    lock0=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        root=pathlib.Path(t);smoke(root);paths,lock=s8.acquire(root,lock0["revision"]);require(lock==lock0,"source lock")
        docs=s8.load(paths[s8.FILES[0]]);reqs=s12.requests(docs,questions(paths[s8.FILES[1]]));require(len(reqs)==128,"requests")
        summary={}
        for size,g in ((0,1),(128,1),(128,8),(512,1),(512,8)):
            name=f"{size}_{g}";path=root/"archive.bin";m=build(docs,lock,size,g,path);a=openarchive(path)
            require(a[0]==p.encoded(lock) and set(a[3])==set(docs),"lock/coverage")
            for k,(r,b) in docs.items():
                require(a[3][k][:3]==(r,p.sha(b),len(b)),"provenance metadata")
                require(fetch(a,[k],False)[0][k]==b,"source readback")
            m["source_checks"]=len(docs)
            for prefix in (False,True):
                total=work=checks=0;start=time.perf_counter()
                for keys in reqs:
                    out,c,w=fetch(a,keys,prefix);total+=c;work+=w
                    for k in keys:require(out[k]==(docs[k][1][:128] if prefix else docs[k][1]),"request readback");checks+=1
                m["prefix" if prefix else "full"]=dict(bytes=total,work=work,checks=checks,seconds=time.perf_counter()-start)
            summary[name]=m;print("Completed",name,flush=True)
        result=dict(scope="compact framing, development; logical bytes; fixed natural whole and constructed prefix requests",lock=lock,source_chunks=len(docs),queries=len(reqs),summary=summary,historical_contentless_index_bytes=13260581)
    out=pathlib.Path("evidence/hecg15/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
