"""Recursive microblock compression, exact on-disk archive and sparse/full access accounting."""
import collections, json, pathlib, sqlite3, struct, tempfile, time
import hecg_phase1 as p
import hecg_phase8 as s8
from hecg_phase10 import questions,unpack
import zstandard as z

COMP=z.ZstdCompressor(level=6,write_checksum=True,write_content_size=True)
DEC=z.ZstdDecompressor()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def frame(raw,compress,counts,level):
    blob=COMP.compress(raw) if compress else raw
    mode=1 if compress and len(blob)<len(raw) else 0
    if not mode:blob=raw
    counts[f"{level}_{'compressed' if mode else 'raw'}"]+=1
    return bytes([mode])+struct.pack(">I",len(raw))+bytes.fromhex(p.sha(raw))+blob
def restore(wire):
    require(len(wire)>=37 and wire[0] in (0,1),"invalid frame")
    n=struct.unpack(">I",wire[1:5])[0]
    require(n<=128*1024*1024,"frame length cap")
    raw=DEC.decompress(wire[37:],max_output_size=max(1,n),allow_extra_data=False) if wire[0] else wire[37:]
    require(len(raw)==n and bytes.fromhex(p.sha(raw))==wire[5:37],"frame identity")
    return raw
def split(raw,size):
    return [raw] if not size or not raw else [raw[i:i+size] for i in range(0,len(raw),size)]
def build(docs,lock,size,kind,path):
    start=time.perf_counter()
    counts=collections.Counter();blocks=[];ids={};provenance=[]
    for k,(r,raw) in sorted(docs.items()):
        order=[]
        for b in split(raw,size):
            h=p.sha(b)
            if h not in ids:ids[h]=len(blocks);blocks.append(b)
            require(blocks[ids[h]]==b,"digest collision");order.append(ids[h])
        provenance.append(p.encoded([k,r,p.sha(raw),len(raw),order]))
    micro=[frame(b,kind!="raw_group",counts,"micro") for b in blocks]
    group=1 if kind=="independent" else 8
    depth=1 if group==1 else 2
    outer=micro if group==1 else [frame(p.pack(micro[i:i+group]),True,counts,"group") for i in range(0,len(micro),group)]
    if kind=="triple":
        outer=[frame(p.pack(outer[i:i+4]),True,counts,"super") for i in range(0,len(outer),4)]
        depth=3
    layout=p.encoded(dict(size=size,kind=kind,group=group,depth=depth,blocks=len(blocks)))
    directory=[];offset=0
    for f in outer:
        directory.append(struct.pack(">QQ",offset,len(f)));offset+=len(f)
    parts=[p.encoded(lock),layout,p.pack(provenance),b"".join(directory),b"".join(outer)]
    wire=p.pack(parts);path.write_bytes(wire)
    archive=read(path)
    return archive,dict(store_bytes=path.stat().st_size,archive_sha256=p.sha(wire),metadata_bytes=40+sum(map(len,parts[:4])),outer_payload_bytes=len(parts[4]),blocks=len(blocks),outer_groups=len(outer),counts=dict(counts),build_seconds=time.perf_counter()-start)
def read(path):
    lock,layout,provs,directory,payload=unpack(path.read_bytes());cfg=json.loads(layout)
    rows={}
    for item in unpack(provs):
        k,r,h,n,ids=json.loads(item)
        require(k not in rows and len(h)==64 and type(n) is int and n>=0 and ids and all(type(i) is int and 0<=i<cfg["blocks"] for i in ids),"provenance")
        rows[k]=(r,h,n,ids,item)
    require(len(directory)%16==0,"directory")
    frames=[];offset=0
    for i in range(0,len(directory),16):
        o,n=struct.unpack(">QQ",directory[i:i+16]);require(o==offset and n>=37 and o+n<=len(payload),"directory coverage")
        frames.append(payload[o:o+n]);offset+=n
    require(offset==len(payload),"trailing payload")
    factor=cfg["group"]*(4 if cfg["depth"]==3 else 1)
    require(len(frames)==(cfg["blocks"]+factor-1)//factor,"outer group count")
    return lock,layout,cfg,rows,frames
def fetch(a,keys,prefix=False):
    lock,layout,cfg,rows,frames=a
    keys=list(dict.fromkeys(keys));groups={};inner={};decoded={};out={}
    group=cfg["group"];depth=cfg["depth"]
    factor=group*(4 if depth==3 else 1)
    work=0
    def block(i):
        nonlocal work
        if i in decoded:return decoded[i]
        outer=i//factor
        if outer not in groups:
            raw=restore(frames[outer]);work+=len(raw)
            groups[outer]=unpack(raw) if depth>1 else raw
        if depth==1:raw=groups[outer]
        else:
            children=groups[outer]
            if depth==3:
                g=(i//group)%4
                if (outer,g) not in inner:
                    raw=restore(children[g]);work+=len(raw);inner[outer,g]=unpack(raw)
                children=inner[outer,g]
            raw=restore(children[i%group]);work+=len(raw)
        decoded[i]=raw;return raw
    for k in keys:
        _,h,n,ids,_=rows[k]
        target=min(128,n) if prefix else n
        got=bytearray()
        for i in ids:
            got+=block(i)
            if prefix and len(got)>=target:break
        if not prefix:require(len(got)==n and p.sha(got)==h,"source identity")
        out[k]=bytes(got[:target])
    # Four length fields plus an outer-payload length: full envelope.
    cost=40+len(lock)+len(layout)+sum(8+len(rows[k][4]) for k in keys)+sum(16+len(frames[i]) for i in groups) if keys else 0
    return out,cost,work,len(groups)
def requests(docs,qs):
    db=sqlite3.connect(":memory:");db.execute("CREATE VIRTUAL TABLE ft USING fts5(id UNINDEXED,metadata,body)")
    db.executemany("INSERT INTO ft VALUES(?,?,?)",[(k," ".join(str(r[x]) for x in ("document","category","version_raw")),raw.decode()) for k,(r,raw) in sorted(docs.items())])
    db.commit();out=[]
    for q in qs:
        expr=" OR ".join('"'+t.replace('"','""')+'"' for t in sorted(set(p.tokens(q))))
        out.append([r[0] for r in db.execute("SELECT id FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),id LIMIT 10",(expr,))] if expr else [])
    db.close();return out
def evaluate(docs,lock,reqs,root,arms):
    summary={};rows=[]
    for size,kind in arms:
        name=f"{size}_{kind}";path=root/(name+".bin")
        a,m=build(docs,lock,size,kind,path)
        start=time.perf_counter()
        for k,(r,raw) in docs.items():
            require(a[3][k][:3]==(r,p.sha(raw),len(raw)),"source provenance")
            require(fetch(a,[k])[0][k]==raw,"full source")
        m["source_checks"]=len(docs);m["verify_seconds"]=time.perf_counter()-start
        for prefix in (False,True):
            for j,keys in enumerate(reqs):
                start=time.perf_counter();out,cost,work,n=fetch(a,keys,prefix);elapsed=time.perf_counter()-start
                for k in keys:require(out[k]==(docs[k][1][:128] if prefix else docs[k][1]),"request exactness")
                rows.append(dict(arm=name,query=j,workload="prefix" if prefix else "full",bytes=cost,decoded_work=work,groups=n,seconds=elapsed,checks=len(keys)))
        for w in ("full","prefix"):
            rr=[r for r in rows if r["arm"]==name and r["workload"]==w]
            m[w]={k:sum(r[k] for r in rr) for k in ("bytes","decoded_work","groups","seconds","checks")}
        summary[name]=m;print("Completed",name,flush=True);path.unlink()
    return summary,rows
def main():
    arms=[(0,"independent")]+[(size,kind) for size in (128,512) for kind in ("independent","raw_group","double","triple")]
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);fixture={"a":({},b"x"*1000),"b":({},b"x"*500+b"y"*200),"c":({},b"")}
        smoke,_=evaluate(fixture,{"test":1},[["a","b","c"],[]],root,arms)
        expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
        paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"dataset lock")
        docs=s8.load(paths[s8.FILES[0]]);reqs=requests(docs,questions(paths[s8.FILES[1]]))
        summary,rows=evaluate(docs,lock,reqs,root,arms)
    result=dict(scope="development; natural full retrieval and constructed 128-byte prefixes; logical cold bytes, not disk I/O or QA",lock=lock,source_chunks=len(docs),queries=len(reqs),smoke_arms=len(smoke),historical_contentless_index_bytes=13260581,summary=summary,rows=rows)
    out=pathlib.Path("evidence/hecg12/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
if __name__=="__main__":main()
