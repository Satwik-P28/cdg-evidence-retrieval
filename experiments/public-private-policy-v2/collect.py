"""Measure exact compression costs on audited specialized rows and public HF corpora.
No raw document output. Frozen source-family split; all evaluation is development.
"""
import argparse,hashlib,json,math,random,re,statistics
from collections import Counter
from pathlib import Path
from time import perf_counter_ns
from huggingface_hub import HfApi,hf_hub_download
import pyarrow.parquet as pq
import numpy as np
import zstandard as zstd
LEVELS=(1,3,9)
SPECS={"special0":("train",0),"special4":("train",4),"special8":("validation",8),
       "fiqa":("train","BeIR/fiqa"),"scifact":("transfer","BeIR/scifact"),"nfcorpus":("transfer","BeIR/nfcorpus")}
def hash_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def feature(b):
    # Bounded deterministic sample across the whole document, not outcome-based.
    if len(b)>4096:
        n=len(b);s=b[:1024]+b[n//3:n//3+1024]+b[2*n//3:2*n//3+1024]+b[-1024:]
    else:s=b
    c=Counter(s);n=len(s)
    h=math.log2(n)-sum(v*math.log2(v) for v in c.values())/n
    return [math.log2(len(b)),h,len(c)/256,s.count(b" ")/n,s.count(b"\n")/n,
            sum(s[i]==s[i-1] for i in range(1,n))/max(1,n-1),
            len(set(s[i:i+3] for i in range(0,max(0,n-2),3)))/max(1,n//3)]
def retrieve(repo,ref,path,size,digest):
    p=Path(hf_hub_download(repo_id=repo,repo_type="dataset",revision=ref,filename=path,token=False))
    if p.stat().st_size!=size or hash_file(p)!=digest:raise ValueError("source integrity")
    return p
def collect(task,root):
    split,src=SPECS[task]
    labels=None
    if isinstance(src,int):
        stage=root/f"bulk-stage-{src}";pub=root/f"bulk-publish-{src}"
        m=json.loads((stage/"summary.json").read_text());v=json.loads((pub/"receipt.json").read_text())
        f=stage/"costs.bin.gz";e=m["source"]
        if m["mismatches"] or not v["exact_readback"] or v["sha256"]!=hash_file(f) or m["labels"]["sha256"]!=v["sha256"] or v["rows"]!=m["valid_rows"]:raise ValueError("specialized labels")
        import gzip
        with gzip.open(f,"rb") as z: a=np.frombuffer(z.read(56*1000001),dtype="<u8").reshape(-1,7)
        if len(a)!=m["valid_rows"] or not np.all(a[1:,0]>a[:-1,0]):raise ValueError("label rows")
        rng=np.random.default_rng(20261204+src)
        # Sample measured rows without looking at compression outcomes.
        sel=np.sort(rng.choice(len(a),min(4096,len(a)),replace=False));labels={int(r[0]):r for r in a[sel]}
        e={**e,"label_sha256":v["sha256"],"label_rows":len(a),"private_label_revision":v["revision"]}
        p=retrieve(e["repo"],e["revision"],e["path"],e["bytes"],e["sha256"]);col="sections"
    else:
        info=HfApi().dataset_info(src,files_metadata=True,token=False)
        if info.private or info.gated or not re.fullmatch("[0-9a-f]{40}",info.sha):raise ValueError("source")
        fs=[f for f in info.siblings if f.rfilename.startswith("corpus/") and f.rfilename.endswith(".parquet")]
        if len(fs)!=1:raise ValueError("expected one corpus shard")
        f=fs[0]
        if not f.lfs or f.size!=f.lfs.size or not 0<f.size<=500000000 or not re.fullmatch("[0-9a-f]{64}",f.lfs.sha256):raise ValueError("source metadata")
        e={"repo":src,"revision":info.sha,"path":f.rfilename,"bytes":f.size,"sha256":f.lfs.sha256,"license":str(info.card_data.license)}
        p=retrieve(src,info.sha,f.rfilename,f.size,f.lfs.sha256);col="text"
    pf=pq.ParquetFile(p);rng=random.Random(20261204);c={k:zstd.ZstdCompressor(level=k,write_checksum=True) for k in LEVELS};d=zstd.ZstdDecompressor()
    rows=[];seen=set();n=0;checks=0
    # All public domains: deterministic row sample, independent of outcome.
    wanted=None if labels is not None else set(rng.sample(range(pf.metadata.num_rows),min(12000,pf.metadata.num_rows)))
    for batch in pf.iter_batches(batch_size=256,columns=[col]):
        for s in batch.column(0).to_pylist():
            i=n;n+=1
            if (labels is not None and i not in labels) or (wanted is not None and i not in wanted):continue
            if not isinstance(s,str) or not s:continue
            b=s.encode("utf8")
            if not 0<len(b)<=25000000:continue
            h=hashlib.sha256(b).hexdigest()
            if h in seen:continue
            seen.add(h)
            start=perf_counter_ns();x=feature(b);ft=perf_counter_ns()-start
            sizes={};tim={k:[] for k in LEVELS}
            for rep in range(3):
                order=list(LEVELS);rng.shuffle(order)
                for k in order:
                    start=perf_counter_ns();a=c[k].compress(b);tim[k].append(perf_counter_ns()-start)
                    if k in sizes and sizes[k]!=len(a):raise AssertionError("size stability")
                    sizes[k]=len(a)
                    if d.decompress(a,max_output_size=len(b))!=b:raise AssertionError("reconstruction")
                    checks+=1
            if labels is not None:
                old=labels[i]
                if int(old[1])!=len(b) or int(old[2])!=sizes[3] or int(old[3])!=sizes[9]:raise ValueError("specialized source/measurement mismatch")
            rows.append({"hash":h,"source_row":i,"x":x,"feature_ns":ft,"bytes":[sizes[k] for k in LEVELS],"encode_ns":[int(statistics.median(tim[k])) for k in LEVELS]})
    if n!=pf.metadata.num_rows or not rows or checks!=9*len(rows):raise ValueError("accounting")
    return {"task":task,"split":split,"source":e,"rows":rows,"checks":checks,"mismatches":0,
            "limitations":["measured compression only, not semantic retrieval","exact projected UTF-8; public data never redistributed","feature extraction charged in evaluation","same level settings as original labels"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--task",choices=SPECS,required=True);p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    v=collect(a.task,a.root);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({**{k:x for k,x in v.items() if k!="rows"},"rows":len(v["rows"])},sort_keys=True))
