"""Single-depth reference compression with exact serialized costs and fixed real query access."""
import collections, json, pathlib, sqlite3, tempfile, time
import hecg_phase1 as p
import hecg_phase8 as s8

def require(ok,msg):
    if not ok:raise ValueError(msg)

def unpack(raw):
    out=[];i=0
    while i<len(raw):
        require(i+8<=len(raw),"truncated prefix")
        n=int.from_bytes(raw[i:i+8],"big");i+=8
        require(i+n<=len(raw),"truncated frame")
        out.append(raw[i:i+n]);i+=n
    return out

def make_frame(digest,mode,ref,n,blob):
    return p.pack([bytes.fromhex(digest),mode,ref,p.encoded(n),blob])

def read_archive(path):
    lock,prov,dictionary,frames=unpack(path.read_bytes())
    provenance={}
    for item in unpack(prov):
        k,r,h,n=json.loads(item);require(k not in provenance,"duplicate provenance")
        provenance[k]=(r,h,n,item)
    stored={}
    for item in unpack(frames):
        h,mode,ref,n,blob=unpack(item);h=h.hex()
        require(len(h)==64 and h not in stored and mode in (b"I",b"G",b"R"),"invalid frame")
        n=json.loads(n);require(type(n) is int and 0<=n<=128*1024*1024,"invalid raw length")
        require((mode==b"R" and len(ref)==32) or (mode!=b"R" and not ref),"invalid reference")
        stored[h]=(mode,ref.hex(),n,blob,item)
    for h,(mode,ref,_,_,_) in stored.items():
        if mode==b"R":require(ref in stored and stored[ref][0]==b"I","reference depth")
        if mode==b"G":require(bool(dictionary),"missing dictionary")
    return lock,provenance,dictionary,stored

def fetch(archive,keys,warm=False):
    import zstandard as z
    lock,prov,dictionary,frames=archive
    keys=list(dict.fromkeys(keys));seen={};used=set();global_used=False
    gd=None
    def read(h):
        nonlocal gd,global_used
        if h in seen:return seen[h]
        mode,ref,n,blob,_=frames[h]
        used.add(h)
        d=None
        if mode==b"G":
            global_used=True
            if gd is None:gd=z.ZstdCompressionDict(dictionary)
            d=gd
        elif mode==b"R":
            raw=read(ref)
            d=z.ZstdCompressionDict(raw,dict_type=z.DICT_TYPE_RAWCONTENT)
        dec=z.ZstdDecompressor(dict_data=d)
        out=dec.decompress(blob,max_output_size=max(n,1),allow_extra_data=False)
        require(len(out)==n and p.sha(out)==h,"source readback")
        seen[h]=out
        return out
    restored={}
    for k in keys:
        _,h,n,_=prov[k];raw=read(h);require(len(raw)==n,"provenance length");restored[k]=raw
    # Same logical format as archive, restricted to requested provenance and dependency closure.
    # Warm means only dictionary transfer avoided, not decompression work removed.
    bytes_cold=(32+len(lock)+sum(8+len(prov[k][3]) for k in keys)+sum(8+len(frames[h][4]) for h in used)+(len(dictionary) if global_used else 0)) if keys else 0
    return restored,bytes_cold,bytes_cold-(len(dictionary) if global_used and warm else 0),len(used),int(global_used)

def build(docs,lock,mode,path):
    import zstandard as z
    start=time.perf_counter()
    unique={};groups={}
    for k,(r,raw) in sorted(docs.items()):
        h=p.sha(raw)
        if h not in unique:
            unique[h]=raw
            groups[h]=(r["doc_type"],r["category"],r["document"],r["chunk_index"])
        require(unique[h]==raw,"digest collision")
    members=collections.defaultdict(list)
    for h,g in groups.items():members[g].append(h)
    anchors={g:min(hs) for g,hs in members.items()}
    independent=z.ZstdCompressor(level=6,write_checksum=True,write_content_size=True)
    dictionary=b"";global_comp=None
    if mode=="global":
        samples=[unique[h] for h in sorted(unique) if len(unique[h])>=8][:4096]
        require(sum(map(len,samples))>=327680,"insufficient dictionary samples")
        gd=z.train_dictionary(32768,samples)
        dictionary=gd.as_bytes()
        global_comp=z.ZstdCompressor(level=6,dict_data=gd,write_checksum=True,write_content_size=True)
    framewire={};counts=collections.Counter()
    for h,raw in sorted(unique.items()):
        base=make_frame(h,b"I",b"",len(raw),independent.compress(raw))
        best=base;kind="I"
        if mode=="global":
            candidate=make_frame(h,b"G",b"",len(raw),global_comp.compress(raw))
            if len(candidate)<len(best):best=candidate;kind="G"
        if mode=="reference":
            anchor=anchors[groups[h]]
            if h!=anchor and len(unique[anchor])>=8:
                d=z.ZstdCompressionDict(unique[anchor],dict_type=z.DICT_TYPE_RAWCONTENT)
                c=z.ZstdCompressor(level=6,dict_data=d,write_checksum=True,write_content_size=True)
                candidate=make_frame(h,b"R",bytes.fromhex(anchor),len(raw),c.compress(raw))
                if len(candidate)<len(best):best=candidate;kind="R"
        framewire[h]=best;counts[kind]+=1
    if not counts["G"]:dictionary=b""
    provenance=p.pack([p.encoded([k,r,p.sha(raw),len(raw)]) for k,(r,raw) in sorted(docs.items())])
    wire=p.pack([p.encoded(lock),provenance,dictionary,p.pack([framewire[h] for h in sorted(framewire)])])
    path.write_bytes(wire)
    archive=read_archive(path)
    require(archive[0]==p.encoded(lock),"lock")
    require(set(archive[1])==set(docs),"provenance coverage")
    for k,(r,raw) in docs.items():
        require(archive[1][k][:3]==(r,p.sha(raw),len(raw)),"provenance record")
    return archive,dict(store_bytes=path.stat().st_size,store_sha256=p.sha(wire),frames=len(unique),modes=dict(counts),dictionary_preload_bytes=len(dictionary),build_seconds=time.perf_counter()-start)

def questions(path):
    import pyarrow.parquet as pq
    f=pq.ParquetFile(path);fields={k.lower():k for k in f.schema_arrow.names}
    require("question" in fields,"question schema")
    rows=f.read(columns=[fields["question"]]).to_pylist()
    q=sorted({" ".join(r[fields["question"]].casefold().split()) for r in rows if isinstance(r[fields["question"]],str) and r[fields["question"]].strip()},key=lambda x:p.sha(x.encode()))
    require(len(q)>=128,"question count")
    return q[:128]

def evaluate(docs,lock,qs,root):
    dbpath=root/"index.sqlite";db=sqlite3.connect(dbpath)
    start=time.perf_counter()
    db.execute("CREATE VIRTUAL TABLE ft USING fts5(id UNINDEXED,metadata,body)")
    db.executemany("INSERT INTO ft VALUES(?,?,?)",[(k," ".join(str(r[x]) for x in ("document","category","version_raw")),raw.decode("utf8")) for k,(r,raw) in sorted(docs.items())])
    db.commit();index_build=time.perf_counter()-start
    requests=[]
    for q in qs:
        expr=" OR ".join('"'+t.replace('"','""')+'"' for t in sorted(set(p.tokens(q))))
        keys=[r[0] for r in db.execute("SELECT id FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),id LIMIT 10",(expr,))] if expr else []
        requests.append(keys)
    db.close();index_bytes=dbpath.stat().st_size
    summary={};rows=[]
    for mode in ("independent","global","reference"):
        archive,m=build(docs,lock,mode,root/(mode+".bin"))
        start=time.perf_counter()
        # Independent full readback of every stored source occurrence.
        for k,(_,raw) in docs.items():
            require(fetch(archive,[k])[0][k]==raw,"whole chunk")
        m["full_readback_seconds"]=time.perf_counter()-start
        m["exact_checks"]=len(docs)
        for j,keys in enumerate(requests):
            start=time.perf_counter()
            restored,cold,warm,deps,gd=fetch(archive,keys,warm=True)
            elapsed=time.perf_counter()-start
            for k in keys:require(restored[k]==docs[k][1],"request readback")
            rows.append(dict(arm=mode,query=j,selected=len(keys),cold_bytes=cold,warm_bytes=warm,dependencies=deps,global_dictionary_used=gd,decode_seconds=elapsed))
        rr=[r for r in rows if r["arm"]==mode]
        m.update(index_bytes=index_bytes,total_with_index=m["store_bytes"]+index_bytes,
            requests=len(rr),empty_requests=sum(r["selected"]==0 for r in rr),
            request_chunk_checks=sum(r["selected"] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("cold_bytes","warm_bytes","dependencies","global_dictionary_used","decode_seconds")})
        summary[mode]=m
    return dict(scope="development natural-query fixed lexical access; no gold labels or answer quality; logical transfer, not device I/O",
                lock=lock,source_chunks=len(docs),source_bytes=sum(len(raw) for _,raw in docs.values()),index_build_seconds=index_build,summary=summary,rows=rows)

def main():
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);paths,lock=s8.acquire(tmp,expected["revision"]);require(lock==expected,"dataset lock")
        result=evaluate(s8.load(paths[s8.FILES[0]]),lock,questions(paths[s8.FILES[1]]),root)
    out=pathlib.Path("evidence/hecg10/results.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
if __name__=="__main__":main()
