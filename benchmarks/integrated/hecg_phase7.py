"""Real revision data, constructed span access traces; no semantic QA claim."""
import argparse
import base64
import collections
import difflib
import hashlib
import json
import pathlib
import re
import time
import zlib
import hecg_phase1 as p

def require(ok,msg):
    if not ok: raise ValueError(msg)

def acquire(root):
    m=json.loads((root/"manifest.json").read_bytes())
    require(m["source_commit"]=="e420d476662c0b74f99863749f0ab8b92b66e9ea","commit")
    require(m["group"]==0 and m["schema"]=="cdg-boundary-enumeration-cost-v1","manifest")
    raw=(root/"revisions.jsonl").read_bytes()
    require(len(raw)<=5000000 and p.sha(raw)==m["files"]["revisions.jsonl"],"file digest")
    for name in ("measurements.jsonl",):
        b=(root/name).read_bytes()
        require(len(b)<=5000000 and p.sha(b)==m["files"][name],"other file digest")
    rows=[json.loads(s) for s in raw.splitlines()]
    require(len(rows)==m["revisions"],"row count")
    docs={}
    for r in rows:
        b=base64.b64decode(r["content_base64"],validate=True)
        require(r["family"]=="rust-lang/book" and r["split"]=="development" and r["license"]=="MIT","source scope")
        require(r["license_text"] and r["copyright_notice"],"attribution")
        require(re.fullmatch("[0-9a-f]{40}",r["commit"]) is not None,"revision")
        require(len(b)==r["bytes"] and p.sha(b)==r["sha256"],"source sha")
        require(hashlib.sha1(f"blob {len(b)}".encode()+bytes([0])+b).hexdigest()==r["git_blob_sha1"],"git blob")
        k=(r["path"],r["commit"])
        require(k not in docs,"duplicate revision")
        docs[k]=(r,b)
    require(sum(len(b) for _,b in docs.values())==m["source_bytes"],"byte count")
    return docs

MASK=(1<<64)-1
GEAR=tuple(int.from_bytes(hashlib.sha256(bytes([i])).digest()[:8],"big") for i in range(256))
def chunks(raw,mode,target):
    if mode.startswith("whole"):return [raw]
    if mode=="fixed":return [raw[a:a+target] for a in range(0,len(raw),target)]
    out=[];a=h=0
    for i,c in enumerate(raw,1):
        h=((h<<1)+GEAR[c])&MASK
        n=i-a
        if n>=target//4 and ((h&(target-1))==0 or n>=target*4):
            out.append(raw[a:i]);a=i;h=0
    if a<len(raw):out.append(raw[a:])
    return out

def traces(docs):
    hist=collections.defaultdict(list)
    for k in docs:hist[k[0]].append(k)
    result=[]
    for path,ks in sorted(hist.items()):
        # Existing artifact is oldest-to-newest; use committed_at then SHA for deterministic ties.
        ks.sort(key=lambda k:(docs[k][0]["committed_at"],k[1]))
        for x,y in zip(ks,ks[1:]):
            a,b=docs[x][1],docs[y][1]
            al,bl=a.splitlines(keepends=True),b.splitlines(keepends=True)
            def offsets(ls):
                out=[0]
                for v in ls:out.append(out[-1]+len(v))
                return out
            ap,bp=offsets(al),offsets(bl)
            for op,i,j,u,v in difflib.SequenceMatcher(None,al,bl,autojunk=False).get_opcodes():
                if op=="equal":continue
                result.append((path,x,ap[max(0,i-1)],ap[min(len(al),j+1)],y,bp[max(0,u-1)],bp[min(len(bl),v+1)]))
    return result

def run(docs):
    queries=traces(docs)
    require(bool(queries),"no change traces")
    summary={};rows=[]
    common=p.pack([p.encoded([[list(k),r["sha256"],len(b),r["git_blob_sha1"]] for k,(r,b) in sorted(docs.items())])])
    for arm,mode,target in (("whole_independent","whole_independent",0),("whole_cas","whole_cas",0),
                            ("fixed512","fixed",512),("fixed2048","fixed",2048),
                            ("gear512","gear",512),("gear2048","gear",2048)):
        start=time.perf_counter()
        frames={};manifests={}
        for k,(_,raw) in sorted(docs.items()):
            offset=0;refs=[]
            for j,part in enumerate(chunks(raw,mode,target)):
                digest=p.sha(part)
                key=p.sha(p.pack([p.encoded(k),p.encoded(j),bytes.fromhex(digest)])) if mode=="whole_independent" else digest
                if key not in frames:frames[key]=(digest,len(part),zlib.compress(part,6))
                require(frames[key][:2]==(digest,len(part)),"block identity")
                refs.append((offset,offset+len(part),key))
                offset+=len(part)
            require(offset==len(raw),"length")
            manifests[k]=refs
        framewire={k:p.pack([bytes.fromhex(k),bytes.fromhex(d),p.encoded(n),blob]) for k,(d,n,blob) in frames.items()}
        wire=p.pack([common,p.encoded([[list(k),refs] for k,refs in sorted(manifests.items())]),p.pack([framewire[k] for k in sorted(frames)])])
        build=time.perf_counter()-start
        def read(k,lo,hi):
            if lo==hi:return b"",set()
            out=[];used=set()
            for a,b,key in manifests[k]:
                if a>=hi or b<=lo:continue
                d,n,blob=frames[key]
                raw=p.restore(blob,b"",d,n)
                out.append(raw[max(a,lo)-a:min(b,hi)-a]);used.add(key)
            result=b"".join(out)
            require(len(result)==hi-lo,"span length")
            return result,used
        checks=0
        for k,(_,b) in docs.items():
            require(read(k,0,len(b))[0]==b,"whole restore")
            checks+=1
        start=time.perf_counter()
        total_union=total_separate=0
        def cost(keys):return sum(8+len(framewire[k]) for k in keys)
        for j,(path,x,a,b,y,c,d) in enumerate(queries):
            l,ls=read(x,a,b);r,rs=read(y,c,d)
            require(l==docs[x][1][a:b] and r==docs[y][1][c:d],"span restore")
            separate=cost(ls)+cost(rs);union=cost(ls|rs)
            total_union+=union;total_separate+=separate;checks+=2
            rows.append(dict(arm=arm,trace=j,path=path,union_bytes=union,separate_bytes=separate,shared_blocks=len(ls&rs)))
        elapsed=time.perf_counter()-start
        summary[arm]=dict(store_bytes=len(wire),blocks=len(frames),references=sum(map(len,manifests.values())),
                          union_bytes=total_union,separate_bytes=total_separate,checks=checks,
                          build_seconds=build,span_seconds=elapsed)
    return dict(scope="real source histories; constructed changed-span traces, logical serialized bytes, no natural-language QA",
                revisions=len(docs),paths=len({k[0] for k in docs}),source_bytes=sum(len(b) for _,b in docs.values()),
                traces=len(queries),summary=summary,rows=rows)

def smoke():
    for size in (0,1,511,512,1025,8192):
        raw=bytes((i*13)%251 for i in range(size))
        for mode in ("fixed","gear"):
            cs=chunks(raw,mode,512)
            require(b"".join(cs)==raw and all(len(c)<=2048 for c in cs),"chunk coverage")
    print("Versioned chunk boundary controls passed")

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true");ap.add_argument("--source",default="source");args=ap.parse_args()
    smoke()
    if args.smoke:return
    root=pathlib.Path(args.source)
    candidates=list(root.rglob("manifest.json"))
    require(len(candidates)==1,"artifact root")
    result=run(acquire(candidates[0].parent))
    out=pathlib.Path("evidence/hecg7/results.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))

if __name__=="__main__":main()
