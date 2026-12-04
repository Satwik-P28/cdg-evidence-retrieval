"""Full WikiSplit train-only exact conditional compression measurements.
No raw text in outputs. Tokenized sentence edits, not full revision histories.
"""
import argparse,gzip,hashlib,json,statistics,struct,zipfile
from pathlib import Path
from time import perf_counter_ns
import zstandard as zstd
PIN="80f5bddf42d1a68201b7b107ee4b8d86d82e9fde"
GIT_BLOB="96a849da444a62400d0e6063eb31acaf5316a5b1"
ROW=struct.Struct("<9I")
FIELDS=["source_row","before_bytes","after_bytes","snapshot_bytes","delta_bytes",
        "snapshot_build_ns","delta_build_ns","snapshot_decode_ns","delta_decode_ns"]
def digests(path):
    n=path.stat().st_size;h=hashlib.sha1(f"blob {n}".encode()+bytes([0]));s=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b);s.update(b)
    if n!=96439435 or h.hexdigest()!=GIT_BLOB:raise ValueError("source blob integrity")
    return s.hexdigest()
def run(source,out):
    sha=digests(source);c=zstd.ZstdCompressor(level=3,write_checksum=True);d=zstd.ZstdDecompressor()
    seen=set();totals={k:0 for k in FIELDS[1:]};n=valid=checks=duplicate=empty=0;wins=0
    labels=out/"pair-costs.bin.gz"
    with zipfile.ZipFile(source) as z, labels.open("wb") as handle, gzip.GzipFile(fileobj=handle,mode="wb",mtime=0) as f:
        members=[x for x in z.infolist() if not x.is_dir()]
        if len(members)!=1 or Path(members[0].filename).name!="train.tsv" or members[0].file_size>700000000:raise ValueError("archive schema")
        with z.open(members[0]) as stream:
            for ix,line in enumerate(stream):
                n+=1
                if n>1000000 or len(line)>100000:raise ValueError("input cap")
                a,b=line.rstrip(b"\r\n").split(b"\t")
                a.decode("utf8");b.decode("utf8")
                if not a or not b:empty+=1;continue
                key=hashlib.sha256(len(a).to_bytes(8,"little")+a+b).digest()
                if key in seen:duplicate+=1;continue
                seen.add(key)
                if b"<::::>" not in b:raise ValueError("sentence separator absent")
                timing=[[],[],[],[]];sizes=[0,0]
                for rep in range(3):
                    for arm in ((0,1) if (ix+rep)%2==0 else (1,0)):
                        t=perf_counter_ns()
                        if arm==0:payload=c.compress(b)
                        else:payload=zstd.ZstdCompressor(level=3,write_checksum=True,dict_data=zstd.ZstdCompressionDict(a,dict_type=zstd.DICT_TYPE_RAWCONTENT)).compress(b)
                        timing[arm].append(perf_counter_ns()-t)
                        if sizes[arm] not in (0,len(payload)):raise ValueError("size instability")
                        sizes[arm]=len(payload)
                        t=perf_counter_ns()
                        if arm==0:got=d.decompress(payload,max_output_size=len(b))
                        else:got=zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(a,dict_type=zstd.DICT_TYPE_RAWCONTENT)).decompress(payload,max_output_size=len(b))
                        timing[arm+2].append(perf_counter_ns()-t)
                        if got!=b:raise AssertionError("byte oracle")
                        checks+=1
                row=[ix,len(a),len(b),*sizes,*[int(statistics.median(x)) for x in timing]]
                f.write(ROW.pack(*row));valid+=1;wins+=sizes[1]<sizes[0]
                for k,v in zip(FIELDS[1:],row[1:]):totals[k]+=v
    if n!=989944 or valid+duplicate+empty!=n or checks!=valid*6:raise ValueError("row accounting")
    h=hashlib.sha256()
    with labels.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return {"schema":"cdg-wikisplit-conditional-cost-v1","source":"google-research-datasets/wiki-split",
        "source_commit":PIN,"source_git_blob":GIT_BLOB,"source_sha256":sha,"source_bytes":source.stat().st_size,
        "split":"development/train","rows_seen":n,"valid_pairs":valid,"duplicates":duplicate,"empty":empty,
        "oracle_checks":checks,"mismatches":0,"delta_smaller_pairs":wins,"totals":totals,
        "labels":{"fields":FIELDS,"record_format":"little-endian 9 unsigned uint32","record_bytes":ROW.size,
                  "gzip_bytes":labels.stat().st_size,"gzip_sha256":h.hexdigest()},
        "limitations":["tokenized sentence rewrites with original split delimiter retained","not complete document history",
                       "conditional dictionary cost excludes predecessor retrieval and storage","development only",
                       "one runner; timing medians of three repetitions, not independent samples",
                       "no source text redistributed; upstream CC BY-SA 4.0"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    report=run(a.source,a.out);(a.out/"summary.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
