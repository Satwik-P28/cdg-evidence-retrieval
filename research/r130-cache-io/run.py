"""Read-only page-cache-controlled comparison on frozen integrated archives."""
import argparse
import ctypes
import hashlib
import json
import math
import mmap
import os
from pathlib import Path
import random
import sqlite3
import statistics
import sys
import tempfile
import time

CODE="a327ad56d530968f7732d30b7f74a3e9b9c99476"
ARMS=("snapshot","prev_budget","bounded_anchor")
COUNTERS=("read_bytes","rchar","syscr")
PAGE=os.sysconf("SC_PAGE_SIZE")
libc=ctypes.CDLL(None,use_errno=True)
libc.mincore.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_ubyte)]
libc.mincore.restype=ctypes.c_int

def require(ok,msg):
    if not ok:raise ValueError(msg)

def residency(path):
    n=path.stat().st_size
    require(n>0,"empty file")
    pages=(n+PAGE-1)//PAGE
    with path.open("rb") as f:
        with mmap.mmap(f.fileno(),0,access=mmap.ACCESS_COPY) as mm:
            anchor=ctypes.c_char.from_buffer(mm)
            vec=(ctypes.c_ubyte*pages)()
            try:
                if libc.mincore(ctypes.addressof(anchor),n,vec):
                    raise OSError(ctypes.get_errno(),"mincore")
                count=sum(x&1 for x in vec)
            finally:del anchor
    return {"resident":count,"pages":pages}

def evict(path):
    fd=os.open(path,os.O_RDONLY)
    try:
        os.fsync(fd)
        os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED)
    finally:os.close(fd)
    return residency(path)

def controls(folder):
    p=folder/"cache-control.bin"
    p.write_bytes(b"0123456789abcdef"*65536)
    with p.open("rb") as f: require(len(f.read())==1048576,"control bytes")
    warm=residency(p);cold=evict(p)
    with p.open("rb") as f: f.read()
    warmed=residency(p)
    return {"warm":warm,"cold":cold,"rewarmed":warmed,"passed":warm["resident"]==warm["pages"] and cold["resident"]==0 and warmed["resident"]==warmed["pages"]}

def counters():
    d={k:int(v.strip()) for k,v in (l.split(":",1) for l in Path("/proc/self/io").read_text().splitlines())}
    return {k:d[k] for k in COUNTERS}

def diff(a,b):
    out={k:b[k]-a[k] for k in COUNTERS}
    require(all(x>=0 for x in out.values()),"counter regression")
    return out

def select(values,n):
    return sorted(values,key=lambda x:hashlib.sha256(("CDG-cache-v1|"+json.dumps(x,sort_keys=True,separators=(",",":"))).encode()).digest())[:n]

def open_readonly(path,ext,m):
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.enable_load_extension(True)
    try:db.load_extension(str(ext))
    finally:db.enable_load_extension(False)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA mmap_size=0")
    db.execute("PRAGMA cache_size=-2048")
    db.execute("BEGIN")
    return db

def quant(x):
    return {"n":len(x),"median":statistics.median(x),"p95":sorted(x)[math.ceil(.95*len(x))-1],"sum":sum(x)}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--original",type=Path,required=True);ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--root",type=Path,required=True);ap.add_argument("--corpus",choices=["cpython","bips"],required=True)
    ap.add_argument("--output",type=Path,required=True);a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    orig=a.original.resolve();sys.path.insert(0,str(orig/"experiments/round-130"))
    import matched_archive as m
    import subprocess
    require(subprocess.check_output(["git","-C",str(orig),"rev-parse","HEAD"],text=True).strip()==CODE,"code pin")
    m.POLICIES=ARMS
    ref=json.loads(a.reference.read_text())
    ext=(orig/"experiments/round-118/cdgfts.so").resolve()
    events,manifest=m.collect(a.root,a.corpus)
    require(manifest==ref["manifest"] and hashlib.sha256(m.canonical(manifest)).hexdigest()==ref["manifest_sha256"],"manifest mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        ctrl=controls(folder)
        (a.output/"cache-controls.json").write_text(json.dumps(ctrl,indent=2)+"\n")
        require(ctrl["passed"],"mincore eviction controls failed")
        result=m.experiment(folder,events,manifest,ext,repeats=3,seed=130)
        result["crash_stages_passed"]=m.crash_audit(folder,ext)
        require(m.canonical(result["query_plan"])==m.canonical(ref["result"]["query_plan"]),"query mismatch")
        for arm in ARMS:
            x,y=result["policies"][arm],ref["result"]["policies"][arm]
            for k in ("sqlite_bytes","payload_bytes","source_reads","receipt_checks","max_score_error","ranked_hits","decode_amplification","max_activation_relative_to_snapshot_frame","max_decode_relative_to_nonempty_request"):
                require(x[k]==y[k],"frozen metric "+arm+"/"+k)
        require(set(result["crash_stages_passed"])=={a+":"+s for a in ARMS for s in m.STAGES},"crash coverage")
        (a.output/"integrated-result.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
        sources=select(list(range(1,len(events)+1)),32)
        queries=select([(c,j) for c in manifest["cutoffs"] for j in range(len(result["query_plan"]))],12)
        require(len(sources)==32 and len(queries)==12,"sampling coverage")
        requests=[("source",g) for g in sources]+[("receipt",c,j) for c,j in queries]
        rng=random.Random(130);rng.shuffle(requests)
        schedule=[];expected={}
        db=open_readonly(folder/"snapshot.sqlite",ext,m)
        try:
            for c,j in queries:
                q=result["query_plan"][j];expected[c,j]=m.issue(db,q["phrases"],q["op"],c)
        finally:db.close()
        for req in requests:
            arms=list(ARMS);rng.shuffle(arms)
            schedule.extend((req,arm) for arm in arms)
        (a.output/"schedule.json").write_text(json.dumps(schedule,indent=2)+"\n")
        rows=[]
        with (a.output/"measurements.jsonl").open("w") as log:
            for req,arm in schedule:
                path=folder/(arm+".sqlite")
                if req[0]=="source":
                    g=req[1];article,i,raw=events[g-1]
                    rec=m.Receipt(len(events),g,article,i,m.sha(raw).hex())
                    def operation(db):
                        got,activated,decoded=m.read_receipt(db,rec)
                        require(got==raw,"source mismatch")
                        return [activated,decoded]
                else:
                    c,j=req[1:];q=result["query_plan"][j]
                    def operation(db):
                        got=m.issue(db,q["phrases"],q["op"],c)
                        require(got==expected[c,j],"receipt mismatch")
                        return None
                before=evict(path)
                io0=counters();start=time.perf_counter_ns()
                db=open_readonly(path,ext,m)
                try:
                    logical=operation(db)
                    cold_ns=time.perf_counter_ns()-start;io1=counters()
                    middle=residency(path)
                    io2=counters();start=time.perf_counter_ns()
                    again=operation(db)
                    warm_ns=time.perf_counter_ns()-start;io3=counters()
                    require(logical==again,"logical cost drift")
                    after=residency(path)
                finally:db.close()
                row={"request":req,"arm":arm,"before":before,"after_first":middle,"after_repeat":after,"cold_eligible":before["resident"]==0,"first_ns":cold_ns,"repeat_ns":warm_ns,"first_io":diff(io0,io1),"repeat_io":diff(io2,io3),"logical":logical}
                log.write(json.dumps(row,sort_keys=True)+"\n");log.flush();rows.append(row)
        require(len(rows)==132 and len({(tuple(x["request"]),x["arm"]) for x in rows})==132,"measurement coverage")
        summary={"corpus":a.corpus,"manifest_sha256":ref["manifest_sha256"],"samples":len(rows),"all_cold_eligible":all(x["cold_eligible"] for x in rows),"controls":ctrl,"groups":{}}
        for kind in ("source","receipt"):
            summary["groups"][kind]={}
            for arm in ARMS:
                rr=[x for x in rows if x["request"][0]==kind and x["arm"]==arm]
                summary["groups"][kind][arm]={"first_ns":quant([x["first_ns"] for x in rr]),"repeat_ns":quant([x["repeat_ns"] for x in rr]),"first_read_bytes":quant([x["first_io"]["read_bytes"] for x in rr]),"repeat_read_bytes":quant([x["repeat_io"]["read_bytes"] for x in rr]),"cold_eligible":sum(x["cold_eligible"] for x in rr)}
        summary["scope"]="descriptive process counters and verified initial DB page-cache residency; not physical-device I/O"
        (a.output/"summary.json").write_text(json.dumps(summary,sort_keys=True,indent=2)+"\n")
        print(json.dumps(summary,sort_keys=True),flush=True)
        require(summary["all_cold_eligible"],"some eviction attempts failed; no complete cold study")
if __name__=="__main__":main()
