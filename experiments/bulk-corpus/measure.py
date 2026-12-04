"""One bounded shard, no source text in outputs; exact projected-byte compression.
This is a static workload, not a temporal retrieval benchmark.
"""
import argparse,gzip,hashlib,json,os,random,struct
from pathlib import Path
from time import perf_counter_ns
from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq
import zstandard as zstd
ROW=struct.Struct("<7Q")
FIELDS=["row","raw_bytes","zstd3_bytes","zstd9_bytes","zstd3_ns","zstd9_ns","decode3_ns"]
def sha_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def run(entry,out):
    if entry["repo"]!="wikimedia/structured-wikipedia" or entry["license"]!="cc-by-sa-4.0" or not entry["processing_approved"]:raise ValueError("source gate")
    if entry["bytes"]>1000000000:raise ValueError("shard cap")
    p=Path(hf_hub_download(repo_id=entry["repo"],repo_type="dataset",revision=entry["revision"],filename=entry["path"],token=False))
    if p.stat().st_size!=entry["bytes"] or sha_file(p)!=entry["sha256"]:raise ValueError("source digest")
    pf=pq.ParquetFile(p)
    if "sections" not in pf.schema_arrow.names:raise ValueError("schema")
    c3=zstd.ZstdCompressor(level=3,write_checksum=True);c9=zstd.ZstdCompressor(level=9,write_checksum=True);d=zstd.ZstdDecompressor()
    totals=[0]*6;seen=valid=skipped=checks=0
    label=out/"costs.bin.gz"
    with label.open("wb") as f,gzip.GzipFile(fileobj=f,mode="wb",mtime=0) as w:
        for batch in pf.iter_batches(batch_size=128,columns=["sections"]):
            for x in batch.column(0).to_pylist():
                i=seen;seen+=1
                if x is None or x=="":skipped+=1;continue
                if not isinstance(x,str):raise ValueError("sections not string")
                b=x.encode("utf8")
                if len(b)>25_000_000:raise ValueError("row cap")
                # Projected serialized sections, not extracted plain text.
                t=perf_counter_ns();a=c3.compress(b);t3=perf_counter_ns()-t
                t=perf_counter_ns();q=c9.compress(b);t9=perf_counter_ns()-t
                t=perf_counter_ns();v=d.decompress(a,max_output_size=len(b));dt=perf_counter_ns()-t
                if v!=b or d.decompress(q,max_output_size=len(b))!=b:raise AssertionError("byte oracle")
                row=[len(b),len(a),len(q),t3,t9,dt]
                w.write(ROW.pack(i,*row));valid+=1;checks+=2
                totals=[x+y for x,y in zip(totals,row)]
    if seen!=pf.metadata.num_rows or valid+skipped!=seen or checks!=2*valid or not valid:raise ValueError("accounting")
    result={"schema":"cdg-structured-static-cost-v1","source":entry,"rows_seen":seen,"valid_rows":valid,"skipped":skipped,"oracle_checks":checks,"mismatches":0,"totals":dict(zip(FIELDS[1:],totals)),"labels":{"record_format":"<7Q","fields":FIELDS,"bytes":label.stat().st_size,"sha256":sha_file(label)},"limits":["single static source shard; no temporal histories","exact UTF-8 of serialized sections field, not original article HTML","no raw text persisted, no inference or end-to-end retrieval claim"]}
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print(json.dumps(result,sort_keys=True))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--catalog",type=Path,required=True);p.add_argument("--index",type=int,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    es=[e for e in json.loads(a.catalog.read_text())["files"] if e["processing_approved"]]
    if not 0<=a.index<len(es):raise ValueError("shard index")
    a.out.mkdir(parents=True,exist_ok=True);run(es[a.index],a.out)
