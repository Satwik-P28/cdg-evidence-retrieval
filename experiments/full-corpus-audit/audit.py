"""Full pinned source-byte audit and projected article schema quality checks.
No private credential, no raw text output. Cross-date overlap uses a
deterministically sampled article-ID hash; not consecutive edit pairs.
"""
import argparse,hashlib,json,re,tempfile
from pathlib import Path
from collections import Counter
from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq
def hash_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def audit(e):
    key=e["key"];lang=e["language"]
    textcol="sections" if key=="structured2026" else "text"
    idcol={"structured2026":"identifier","wiki2023":"id","finewiki2025":"page_id"}[key]
    cols=[idcol,"url",textcol]
    if key=="finewiki2025":cols+=["version","date_modified"]
    if key=="structured2026":cols+=["version.identifier"]
    stats=Counter();hist=Counter();samples=[];ids=set()
    with tempfile.TemporaryDirectory() as t:
        p=Path(hf_hub_download(repo_id=e["repo"],repo_type="dataset",revision=e["revision"],filename=e["path"],token=False,local_dir=t))
        if p.stat().st_size!=e["bytes"] or hash_file(p)!=e["sha256"]:raise ValueError("source byte integrity")
        pf=pq.ParquetFile(p)
        if not {idcol,"url",textcol}<=set(pf.schema_arrow.names):raise ValueError("projection schema")
        for batch in pf.iter_batches(batch_size=128,columns=cols):
            for row in batch.to_pylist():
                stats["rows"]+=1
                ident=str(row.get(idcol));url=row.get("url");s=row.get(textcol)
                if not ident.isdecimal() or int(ident)<=0 or not isinstance(url,str) or not url.startswith("https://"+lang+".wikipedia.org/wiki/"):
                    stats["invalid_identity"]+=1;continue
                if not isinstance(s,str) or not s.strip():
                    stats["empty_text"]+=1;continue
                b=s.encode("utf8")
                if key=="structured2026":
                    try:parsed=json.loads(s)
                    except (ValueError,RecursionError):stats["invalid_sections_json"]+=1;continue
                    if not isinstance(parsed,list) or not parsed:stats["empty_or_nonlist_sections"]+=1;continue
                rev=None
                if key=="finewiki2025":
                    rev=str(row.get("version"))
                    if not rev.isdecimal() or not row.get("date_modified"):stats["invalid_revision"]+=1;continue
                if key=="structured2026":
                    version=row.get("version") or {}
                    rev=str(version.get("identifier"))
                    if not rev.isdecimal():stats["invalid_revision"]+=1;continue
                stats["eligible_rows"]+=1;stats["eligible_bytes"]+=len(b)
                hist[str(len(b).bit_length())]+=1
                pagehash=hashlib.sha256((lang+":"+ident).encode()).hexdigest()
                # Stable 1/1024 sample keyed by page ID, shared across snapshot representations.
                if int(pagehash[:8],16)%1024==0:
                    if pagehash in ids:stats["sample_duplicate_ids"]+=1;continue
                    ids.add(pagehash)
                    samples.append({"page":pagehash,"bytes":len(b),"text_sha256":hashlib.sha256(b).hexdigest(),"revision_id":rev})
        if stats["rows"]!=pf.metadata.num_rows:raise ValueError("row accounting")
    return {"source":e,"stats":dict(stats),"length_log2_counts":dict(hist),"samples":samples,
            "full_source_sha256_verified":True,"limits":"Projected fields only; nonempty text/identity/schema, not factual correctness or true edit-chain validation."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--catalog",type=Path,required=True);p.add_argument("--group",type=int,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    groups=json.loads(a.catalog.read_text())["groups"]
    g=groups[a.group];a.out.mkdir(parents=True,exist_ok=True)
    if sum(e["bytes"] for e in g)>4000000000:raise ValueError("group byte cap")
    reports=[]
    for e in g:
        q=audit(e);reports.append(q)
        print(json.dumps({"source":q["source"],"stats":q["stats"],"samples":len(q["samples"]),"full_source_sha256_verified":True},sort_keys=True))
    (a.out/"audit.json").write_text(json.dumps({"group":a.group,"files":reports},sort_keys=True,separators=(",",":"))+"\n")
if __name__=="__main__":main()
