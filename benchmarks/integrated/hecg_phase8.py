"""External versioned corpus acquisition and exact dependency accounting; no QA."""
import argparse
import collections
import hashlib
import itertools
import json
import pathlib
import re
import tempfile
import time
import zlib
import hecg_phase1 as p
import hecg_phase7 as s7

DATASET="VersionRAG/VersionQA-Software"
FILES=("chunks/chunks.parquet","evaluation/evaluation_set.parquet","LICENSES.md","SOURCES.md")
FIELDS=("chunk_id","doc_type","category","document","version_raw","chunk_index","text","file_path")
CAP=64*1024*1024
def require(ok,msg):
    if not ok:raise ValueError(msg)
def acquire(root,revision):
    from huggingface_hub import HfApi,hf_hub_download
    api=HfApi(token=False)
    info=api.dataset_info(DATASET,revision=revision or "main",files_metadata=True,token=False)
    rev=info.sha
    require(bool(re.fullmatch(r"[0-9a-f]{40}",rev or "")),"immutable revision")
    require(revision is None or revision==rev,"revision mismatch")
    require(not info.private and not info.gated,"public source required")
    sizes={s.rfilename:s.size for s in info.siblings}
    manifest={}
    paths={}
    for name in FILES:
        require(name in sizes and type(sizes[name]) is int and 0<sizes[name]<=CAP,"file unavailable or oversized: "+name)
        path=pathlib.Path(hf_hub_download(DATASET,name,repo_type="dataset",revision=rev,token=False,cache_dir=root))
        require(path.stat().st_size==sizes[name],"file size mismatch")
        with path.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        paths[name]=path
        manifest[name]={"sha256":digest,"bytes":sizes[name]}
    return paths,dict(dataset=DATASET,revision=rev,files=manifest)

def load(path):
    import pyarrow.parquet as pq
    table=pq.ParquetFile(path)
    require(0<table.metadata.num_rows<=100000,"row cap")
    require(set(FIELDS)<=set(table.schema_arrow.names),"schema")
    docs={};groups={};total=0
    for batch in table.iter_batches(batch_size=512,columns=list(FIELDS)):
        for r in batch.to_pylist():
            require(all(isinstance(r[k],str) and r[k] for k in FIELDS if k not in ("chunk_index","text")),"metadata")
            require(type(r["chunk_index"]) is int and r["chunk_index"]>=0 and isinstance(r["text"],str),"chunk")
            raw=r.pop("text").encode("utf8")
            total+=len(raw)
            require(total<=128*1024*1024,"source cap")
            k=r["chunk_id"];require(k not in docs,"duplicate chunk")
            group=(r["doc_type"],r["category"],r["document"],r["version_raw"])
            prior=groups.setdefault(r["file_path"],group)
            require(prior==group,"file metadata mismatch")
            docs[k]=(r,raw)
    return docs

def pairs(docs):
    groups=collections.defaultdict(list)
    for k,(r,_) in docs.items():
        groups[(r["doc_type"],r["category"],r["document"],r["chunk_index"])].append(k)
    out=[]
    for ids in groups.values():
        ids.sort(key=lambda k:p.sha(k.encode()))
        # Bound candidate generation; deterministic neighboring hash order, not version order.
        for a,b in zip(ids,ids[1:]):
            x,y=docs[a][0],docs[b][0]
            if x["version_raw"]!=y["version_raw"] and x["file_path"]!=y["file_path"]:
                out.append((a,b))
    return sorted(out,key=lambda pair:p.sha(p.encoded(pair)))[:4096]

def evaluate(docs,lock):
    requests=pairs(docs)
    require(bool(requests),"no paired requests")
    common=p.pack([p.encoded(lock),p.encoded([[k,r,p.sha(raw),len(raw)] for k,(r,raw) in sorted(docs.items())])])
    summary={}; rows=[]
    for arm,mode,target in (("independent","whole_independent",0),("chunk_cas","whole_cas",0),("gear512","gear",512),("gear2048","gear",2048)):
        start=time.perf_counter()
        frames={};refs={};costs={}
        for k,(_,raw) in sorted(docs.items()):
            order=[]
            for j,part in enumerate(s7.chunks(raw,mode,target)):
                digest=p.sha(part)
                key=p.sha(p.pack([k.encode(),p.encoded(j),bytes.fromhex(digest)])) if mode=="whole_independent" else digest
                if key not in frames:
                    blob=zlib.compress(part,6)
                    frames[key]=(digest,len(part),blob)
                    costs[key]=8+len(p.pack([bytes.fromhex(key),bytes.fromhex(digest),p.encoded(len(part)),blob]))
                order.append(key)
            refs[k]=order
        refwire=p.encoded([[k,v] for k,v in sorted(refs.items())])
        stored=8+len(common)+8+len(refwire)+8+sum(costs.values())
        build=time.perf_counter()-start
        start=time.perf_counter()
        for k,(_,raw) in docs.items():
            got=b"".join(p.restore(frames[b][2],b"",frames[b][0],frames[b][1]) for b in refs[k])
            require(got==raw,"exact restore")
        reconstruction=time.perf_counter()-start
        def cost(keys):return sum(costs[k] for k in keys)
        for idx,(a,b) in enumerate(requests):
            x,y=set(refs[a]),set(refs[b])
            rows.append(dict(arm=arm,pair=idx,union_bytes=cost(x|y),separate_bytes=cost(x)+cost(y),shared_blocks=len(x&y)))
        rr=[r for r in rows if r["arm"]==arm]
        summary[arm]=dict(store_bytes=stored,blocks=len(frames),references=sum(map(len,refs.values())),exact_checks=len(docs),
            union_bytes=sum(r["union_bytes"] for r in rr),separate_bytes=sum(r["separate_bytes"] for r in rr),
            shared_pairs=sum(r["shared_blocks"]>0 for r in rr),build_seconds=build,reconstruction_seconds=reconstruction)
    return dict(scope="external corpus, constructed pair requests, no question labels opened, no QA or disk claims",
        lock=lock,chunks=len(docs),versions=len({r["file_path"] for r,_ in docs.values()}),
        source_bytes=sum(len(raw) for _,raw in docs.values()),pairs=len(requests),summary=summary,rows=rows)

def smoke():
    docs={}
    for i in range(4):
        k=str(i);r=dict(chunk_id=k,doc_type="doc",category="test",document="d",version_raw=str(i),chunk_index=0,file_path=k)
        docs[k]=(r,b"hello world "*100)
    v=evaluate(docs,{"dataset":"fixture","revision":"fixture"})
    require(v["summary"]["chunk_cas"]["blocks"]==1 and v["summary"]["chunk_cas"]["shared_pairs"]==v["pairs"],"dedup control")
    print("External corpus exact dedup control passed")
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true");ap.add_argument("--revision");args=ap.parse_args()
    smoke()
    if args.smoke:return
    with tempfile.TemporaryDirectory() as tmp:
        expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
        require(args.revision is None or args.revision==expected["revision"],"replay revision must match committed lock")
        paths,lock=acquire(tmp,expected["revision"])
        require(lock==expected,"dataset lock mismatch")
        out=pathlib.Path("evidence/hecg8");out.mkdir(parents=True,exist_ok=True)
        (out/"dataset_lock.json").write_bytes(p.encoded(lock)+b"\n")
        print("DATASET_LOCK",json.dumps(lock,sort_keys=True),flush=True)
        result=evaluate(load(paths[FILES[0]]),lock)
        (out/"results.json").write_bytes(p.encoded(result)+b"\n")
        print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))
if __name__=="__main__":main()
