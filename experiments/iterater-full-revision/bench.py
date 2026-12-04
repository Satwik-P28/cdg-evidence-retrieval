"""Full public IteraTeR training-split byte-compression development benchmark.

Not full CDG retrieval. No text redistribution, no test/dev access, no arbitrary
remote execution. Each pair is independent; predecessor bytes are already
available for the delta arm, so archive-chain accounting is explicitly absent.
"""
import argparse,hashlib,json,random,statistics
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
PIN="792d5310cc82446cccfd3cd8953893b831538976"
SHA="d2747e6c5c9cbdc0e577925c18c9763c18ec12fbf2ad2391260d916df4817b35"
def sha(b):return hashlib.sha256(b).hexdigest()
def data(p):
    raw=p.read_bytes()
    if len(raw)>150000000 or sha(raw)!=SHA:raise ValueError("source integrity")
    try:rows=json.loads(raw)
    except json.JSONDecodeError:rows=[json.loads(l) for l in raw.splitlines() if l.strip()]
    if not isinstance(rows,list) or not 29000<=len(rows)<=31000:raise ValueError("train row count")
    return rows
def run(rows,out):
    c=zstd.ZstdCompressor(level=3,write_checksum=True);d=zstd.ZstdDecompressor()
    rng=random.Random(20261204);seen=set();total=0;counts={"empty":0,"duplicate":0,"oversize":0};docs=set()
    totals={"snapshot_bytes":0,"delta_bytes":0,"snapshot_build_ns":0,"delta_build_ns":0,"snapshot_decode_ns":0,"delta_decode_ns":0}
    wins=0;checks=0;raw_bytes=0
    with out.open("w",encoding="utf8") as f:
        for ix,row in enumerate(rows):
            before,after=row["before_revision"],row["after_revision"]
            if not isinstance(before,str) or not isinstance(after,str):raise ValueError("text schema")
            a,b=before.encode("utf8"),after.encode("utf8")
            if not a or not b:counts["empty"]+=1;continue
            if max(len(a),len(b))>1500000:counts["oversize"]+=1;continue
            ah,bh=sha(a),sha(b);key=(ah,bh)
            if key in seen:counts["duplicate"]+=1;continue
            seen.add(key)
            doc=sha(str(row["doc_id"]).encode());docs.add(doc)
            # Charge dictionary construction to both delta compression and delta decoding.
            times={k:[] for k in ("snapshot_build_ns","delta_build_ns","snapshot_decode_ns","delta_decode_ns")}
            lengths={}
            for rep in range(3):
                arms=["snapshot","delta"];rng.shuffle(arms)
                for arm in arms:
                    t=perf_counter_ns()
                    if arm=="snapshot":payload=c.compress(b)
                    else:
                        dictionary=zstd.ZstdCompressionDict(a,dict_type=zstd.DICT_TYPE_RAWCONTENT)
                        payload=zstd.ZstdCompressor(level=3,dict_data=dictionary,write_checksum=True).compress(b)
                    times[arm+"_build_ns"].append(perf_counter_ns()-t)
                    if arm in lengths and lengths[arm]!=len(payload):raise AssertionError("nondeterministic compressed size")
                    lengths[arm]=len(payload)
                    t=perf_counter_ns()
                    if arm=="snapshot":got=d.decompress(payload,max_output_size=len(b))
                    else:
                        dictionary=zstd.ZstdCompressionDict(a,dict_type=zstd.DICT_TYPE_RAWCONTENT)
                        got=zstd.ZstdDecompressor(dict_data=dictionary).decompress(payload,max_output_size=len(b))
                    times[arm+"_decode_ns"].append(perf_counter_ns()-t)
                    if got!=b:raise AssertionError("byte reconstruction")
                    checks+=1
            row_out={"schema":"cdg-iterater-pair-cost-v1","split":"development","source_row":ix,
                "document_group":doc,"revision_depth":str(row["revision_depth"]),"before_sha256":ah,"after_sha256":bh,
                "before_bytes":len(a),"after_bytes":len(b),"snapshot_bytes":lengths["snapshot"],"delta_bytes":lengths["delta"],
                "timings_ns":times,"oracle_equal":True}
            f.write(json.dumps(row_out,sort_keys=True,separators=(",",":"))+"\n")
            total+=1;raw_bytes+=len(a)+len(b);wins+=lengths["delta"]<lengths["snapshot"]
            for k in totals:
                totals[k]+=row_out[k] if k.endswith("_bytes") else statistics.median(times[k])
    if total+sum(counts.values())!=len(rows) or checks!=6*total:raise AssertionError("accounting")
    return {"source":"wanyu/IteraTeR_full_doc","revision":PIN,"source_sha256":SHA,"source_split":"train",
        "rows_seen":len(rows),"valid_pairs":total,"distinct_document_ids":len(docs),"excluded":counts,
        "source_pair_bytes":raw_bytes,"oracle_checks":checks,"mismatches":0,"delta_smaller_pairs":wins,
        "totals":totals,"labels_sha256":sha(out.read_bytes()),"labels_bytes":out.stat().st_size,
        "limitations":["pair-level conditional delta costs; predecessor storage and retrieval not charged",
            "development only; no held-out claim","three paired blocks; timing noise not independent",
            "no raw text retained or redistributed; public dataset referenced by immutable revision"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    report=run(data(a.source),a.out/"pair-costs.jsonl")
    (a.out/"summary.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
