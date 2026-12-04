"""Matched persisted fixed, Gear and normalized Gear exact span controls."""
import argparse
from bisect import bisect_right
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
from time import perf_counter_ns
import zstandard as zstd
from bench import acquire
ROW=struct.Struct("<QII")
HEADER=struct.Struct("<8sQQ")
TARGET=16384
MAGIC=b"CDGVAR1\0"
ARMS=("fixed","fixed32","fixed64","gear","normalized")
def lengths(raw,arm,gear):
    n=raw.stat().st_size
    if arm in ("fixed","fixed32","fixed64"):
        width={"fixed":TARGET,"fixed32":32768,"fixed64":65536}[arm]
        return [min(width,n-i) for i in range(0,n,width)]
    p=subprocess.run([str(gear),str(raw),str(TARGET),arm],check=True,capture_output=True,timeout=180)
    ls=[int(x) for x in p.stdout.splitlines()]
    if sum(ls)!=n or any(x<=0 or x>TARGET*4 for x in ls) or any(x<TARGET//4 for x in ls[:-1]):
        raise ValueError("invalid partition")
    return ls
def build(raw,dst,arm,gear):
    dst.mkdir()
    t=perf_counter_ns();ls=lengths(raw,arm,gear);partition_ns=perf_counter_ns()-t
    c=zstd.ZstdCompressor(level=3,write_checksum=True);d=zstd.ZstdDecompressor()
    seen={};n=0
    with raw.open("rb") as f,(dst/"frames").open("w+b") as frames,(dst/"index").open("wb") as index:
        index.write(HEADER.pack(MAGIC,raw.stat().st_size,len(ls)))
        for length in ls:
            b=f.read(length)
            if len(b)!=length:raise ValueError("short raw read")
            key=hashlib.sha256(b).digest();row=seen.get(key)
            if row is None:
                payload=c.compress(b);row=(frames.tell(),len(payload),len(b));frames.write(payload);seen[key]=row
            else:
                off,size,k=row
                frames.seek(off)
                if d.decompress(frames.read(size),max_output_size=k)!=b:raise ValueError("dedup mismatch")
                frames.seek(0,os.SEEK_END)
            index.write(ROW.pack(*row));n+=len(b)
        if f.read(1) or n!=raw.stat().st_size:raise ValueError("partition coverage")
    return {"build_ns":perf_counter_ns()-t,"partition_ns":partition_ns,"logical_chunks":len(ls),
        "unique_chunks":len(seen),"unique_raw_bytes":sum(x[2] for x in seen.values()),
        "min_chunk":min(ls),"max_chunk":max(ls),"mean_chunk":n/len(ls),
        "durable_bytes":sum(x.stat().st_size for x in dst.iterdir())}
class Reader:
    def __init__(self,dst):
        index=(dst/"index").read_bytes()
        magic,self.n,count=HEADER.unpack_from(index)
        if magic!=MAGIC or len(index)!=HEADER.size+count*ROW.size:raise ValueError("index size")
        self.rows=list(ROW.iter_unpack(index[HEADER.size:]));self.ends=[];n=0
        self.f=(dst/"frames").open("rb");size=os.fstat(self.f.fileno()).st_size
        self.d=zstd.ZstdDecompressor()
        for off,z,k in self.rows:
            if k<=0 or k>TARGET*4 or z<=0 or off+z>size:raise ValueError("index bounds")
            n+=k;self.ends.append(n)
        if n!=self.n:raise ValueError("index coverage")
    def chunk(self,i):
        off,z,k=self.rows[i];b=os.pread(self.f.fileno(),z,off)
        if len(b)!=z:raise ValueError("short frame")
        b=self.d.decompress(b,max_output_size=k)
        if len(b)!=k:raise ValueError("chunk length")
        return b
    def span(self,s,n):
        if s<0 or n<0 or s+n>self.n:raise ValueError("span bounds")
        if not n:return b""
        first=bisect_right(self.ends,s);last=bisect_right(self.ends,s+n-1)
        offset=s-(self.ends[first-1] if first else 0)
        return b"".join(self.chunk(i) for i in range(first,last+1))[offset:offset+n]
    def close(self):self.f.close()
def run(raw,receipt,work,gear):
    reports={};readers={}
    for arm in ARMS:
        reports[arm]=build(raw,work/arm,arm,gear);t=perf_counter_ns()
        rd=Reader(work/arm);reports[arm]["reopen_ns"]=perf_counter_ns()-t;readers[arm]=rd
        h=hashlib.sha256()
        for i in range(len(rd.rows)):h.update(rd.chunk(i))
        if h.hexdigest()!=receipt["raw_sha256"]:raise AssertionError("full reconstruction")
    rng=random.Random(20261204);q=[]
    for i in range(1200):
        n=min(receipt["raw_bytes"],(64,1024,8192,65536)[i%4])
        q.append((rng.randrange(receipt["raw_bytes"]-n+1),n))
    q.extend([(0,1),(receipt["raw_bytes"]-1,1),(0,0),(receipt["raw_bytes"],0)])
    # Identical query workload across arms, including both sides of every arm's selected boundary.
    for arm in ARMS:
        for s in readers[arm].ends[:16]:
            if 0<s<receipt["raw_bytes"]:q.append((s-1,2))
    with raw.open("rb") as f:expected=[os.pread(f.fileno(),n,s) for s,n in q]
    blocks=[]
    for _ in range(7):
        order=list(ARMS);rng.shuffle(order);times={}
        for arm in order:
            t=perf_counter_ns();got=[readers[arm].span(s,n) for s,n in q];times[arm]=perf_counter_ns()-t
            if got!=expected:raise AssertionError("span mismatch "+arm)
        blocks.append(times)
    for rd in readers.values():rd.close()
    return {"source":receipt,"target_bytes":TARGET,"arms":reports,"blocks_ns":blocks,
        "checks":len(q)*len(ARMS)*len(blocks),"mismatches":0,"full_reconstruction_verified":True,
        "limits":["static byte stream, not temporal retrieval","same Zstd level 3 and index format; fixed 16/32/64KiB size grid",
                  "Gear normalization inspired by FastCDC, not exact reproduction","warm paired span blocks"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--family",type=int,choices=[1,2]);p.add_argument("--fixture",action="store_true")
    p.add_argument("--gear",type=Path,required=True);p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True);a.out.parent.mkdir(parents=True,exist_ok=True)
    if a.fixture:
        raw=a.work/"raw.bin";rng=random.Random(5);base=rng.randbytes(180000);raw.write_bytes(base+b"shift"+base+base[:333])
        receipt={"raw_bytes":raw.stat().st_size,"raw_sha256":hashlib.sha256(raw.read_bytes()).hexdigest(),"fixture":True}
    else:
        spec=json.loads((Path(__file__).parent/"protocol.json").read_text())["datasets"][a.family]
        raw,receipt=acquire(spec,a.work)
    report=run(raw,receipt,a.work,a.gear.resolve())
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
