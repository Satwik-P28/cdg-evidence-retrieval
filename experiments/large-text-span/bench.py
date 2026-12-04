"""Exact random span access on large static byte streams, not revision retrieval."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import struct
import subprocess
from time import perf_counter_ns
import zipfile
import zstandard as zstd

ROW=struct.Struct("<QII")
HEADER=struct.Struct("<8sQQ")
MAGIC=b"CDGBLK1\0"
BLOCK=65536

def hash_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()

def acquire(spec,work):
    archive=work/"source.archive";raw=work/"raw.bin"
    subprocess.run(["curl","--fail","--location","--proto","=https","--proto-redir","=https",
        "--max-time","600","--retry","2","--max-filesize",str(spec["compressed_cap"]),
        "--silent","--show-error",spec["url"],"-o",str(archive)],check=True,timeout=660)
    if archive.stat().st_size!=spec["compressed_bytes"]:raise ValueError("compressed size mismatch")
    ch=hash_file(archive)
    sha=hashlib.sha256();md5=hashlib.md5(usedforsecurity=False);n=0
    def copy(stream):
        nonlocal n
        with raw.open("wb") as out:
            for block in iter(lambda:stream.read(1048576),b""):
                n+=len(block)
                if n>spec["raw_bytes"]:raise ValueError("expanded cap")
                sha.update(block);md5.update(block);out.write(block)
    if spec["format"]=="zip":
        with zipfile.ZipFile(archive) as z:
            if z.namelist()!=[spec["member"]]:raise ValueError("unexpected ZIP members")
            with z.open(spec["member"]) as stream:copy(stream)
    else:
        with gzip.open(archive,"rb") as stream:copy(stream)
    if n!=spec["raw_bytes"]:raise ValueError("expanded size mismatch")
    if spec.get("md5") and md5.hexdigest()!=spec["md5"]:raise ValueError("upstream MD5 mismatch")
    archive.unlink()
    return raw,{"compressed_sha256":ch,"raw_sha256":sha.hexdigest(),"raw_bytes":n,
        "upstream_digest_matched":bool(spec.get("md5")),"source":spec["url"]}

def build(raw,dst,dedup):
    dst.mkdir();start=perf_counter_ns()
    c=zstd.ZstdCompressor(level=3,write_checksum=True)
    d=zstd.ZstdDecompressor()
    seen={};unique=0;count=0
    with raw.open("rb") as inp,(dst/"frames").open("w+b") as frames,(dst/"index").open("wb") as ix:
        ix.write(HEADER.pack(MAGIC,raw.stat().st_size,BLOCK))
        for data in iter(lambda:inp.read(BLOCK),b""):
            key=hashlib.sha256(data).digest() if dedup else None
            row=seen.get(key) if dedup else None
            if row is not None:
                off,size,n=row
                frames.seek(off);candidate=d.decompress(frames.read(size),max_output_size=n)
                if candidate!=data:raise ValueError("hash collision or corrupt frame")
                frames.seek(0,os.SEEK_END)
            else:
                compressed=c.compress(data)
                row=(frames.tell(),len(compressed),len(data));frames.write(compressed);unique+=1
                if dedup:seen[key]=row
            ix.write(ROW.pack(*row));count+=1
    return {"build_ns":perf_counter_ns()-start,"unique_frames":unique,"logical_frames":count,
        "durable_bytes":sum(p.stat().st_size for p in dst.iterdir())}

class Reader:
    def __init__(self,dst):
        index=(dst/"index").read_bytes()
        magic,self.n,self.block=HEADER.unpack_from(index)
        if magic!=MAGIC or self.block!=BLOCK or len(index)!=HEADER.size+ROW.size*((self.n+BLOCK-1)//BLOCK):
            raise ValueError("invalid frame index")
        self.rows=list(ROW.iter_unpack(index[HEADER.size:]))
        self.f=(dst/"frames").open("rb")
        self.d=zstd.ZstdDecompressor()
    def chunk(self,i):
        off,size,n=self.rows[i]
        b=os.pread(self.f.fileno(),size,off)
        if len(b)!=size:raise ValueError("truncated frame")
        data=self.d.decompress(b,max_output_size=n)
        if len(data)!=n:raise ValueError("bad decoded length")
        return data
    def span(self,start,n):
        if start<0 or n<0 or start+n>self.n:raise ValueError("bad range")
        if not n:return b""
        first,last=start//BLOCK,(start+n-1)//BLOCK
        parts=b"".join(self.chunk(i) for i in range(first,last+1))
        offset=start%BLOCK
        return parts[offset:offset+n]
    def close(self):self.f.close()

def run(spec,work):
    raw,receipt=acquire(spec,work)
    configs={"fixed":False,"dedup":True};reports={};readers={}
    for name,dedup in configs.items():
        reports[name]=build(raw,work/name,dedup)
        rd=Reader(work/name);readers[name]=rd
        h=hashlib.sha256()
        for i in range(len(rd.rows)):h.update(rd.chunk(i))
        if h.hexdigest()!=receipt["raw_sha256"]:raise AssertionError("full reconstruction mismatch")
    rng=random.Random(20261204);q=[]
    for i in range(1200):
        length=(64,1024,8192,65536)[i%4]
        start=rng.randrange(receipt["raw_bytes"]-length+1);q.append((start,length))
    q.extend([(0,1),(receipt["raw_bytes"]-1,1),(BLOCK-1,2)])
    with raw.open("rb") as f:expected=[os.pread(f.fileno(),n,s) for s,n in q]
    for name,rd in readers.items():
        if [rd.span(s,n) for s,n in q]!=expected:raise AssertionError("span mismatch "+name)
    blocks=[]
    for _ in range(7):
        order=list(readers);rng.shuffle(order);times={}
        for name in order:
            rd=readers[name];t=perf_counter_ns();got=[rd.span(s,n) for s,n in q]
            times[name]=perf_counter_ns()-t
            if got!=expected:raise AssertionError("timed mismatch")
        blocks.append(times)
    for rd in readers.values():rd.close()
    return {"source":receipt,"arms":reports,"blocks_ns":blocks,
        "checks":len(q)*len(readers),"mismatches":0,"full_reconstruction_verified":True,
        "limits":["static byte streams, not temporal revisions","fixed 64KiB frames, zstd level 3",
        "warm span workload, no CDG full engine or ML claim","single runner per dataset"]}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--family",type=int,required=True)
    p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();spec=json.loads((Path(__file__).parent/"protocol.json").read_text())["datasets"][a.family]
    a.work.mkdir(parents=True,exist_ok=True);a.out.parent.mkdir(parents=True,exist_ok=True)
    result=run(spec,a.work)
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,sort_keys=True))
