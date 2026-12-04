"""Compare actual upstream Apache-2.0 scalar/galloping kernels to CDG.
Packing and ctypes overhead included; no SIMD claim or engine-wide claim.
"""
import argparse,array,ctypes,hashlib,json,random,statistics,sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from cdg import Engine,tokenizer
UINT=ctypes.c_uint32
BAD=ctypes.c_size_t(-1).value
def index(tokens):
    p=defaultdict(list)
    for i,t in enumerate(tokens):p[t].append(i)
    return SimpleNamespace(positions=p)
def native(fn,frame,q,gallop):
    lists=[frame.positions.get(t,()) for t in q]
    if any(not p for p in lists):return []
    data=array.array("I");ends=array.array("I",[0])
    for p in lists:data.extend(p);ends.append(len(data))
    if data.itemsize!=4:raise ValueError("uint32 ABI")
    cap=min(map(len,lists));out=(UINT*cap)()
    n=fn((UINT*len(data)).from_buffer(data),(UINT*len(ends)).from_buffer(ends),len(q),out,cap,int(gallop))
    if n==BAD or n>cap:raise ValueError("native failure")
    return list(out[:n])
def run(root,lib,group):
    fn=ctypes.CDLL(str(lib.resolve())).cdg_shifted_intersect
    fn.argtypes=[ctypes.POINTER(UINT),ctypes.POINTER(UINT),UINT,ctypes.POINTER(UINT),UINT,ctypes.c_int]
    fn.restype=ctypes.c_size_t
    arms={"python":lambda f,q:Engine._occurrences_from_positions(f,q),
          "scalar":lambda f,q:native(fn,f,q,False),
          "gallop":lambda f,q:native(fn,f,q,True)}
    rng=random.Random(20261204+group);fuzz=0
    for _ in range(3000):
        ts=tuple(rng.randrange(1+rng.randrange(1,8)) for _ in range(rng.randrange(0,200)))
        m=rng.randrange(1,12);q=tuple(rng.randrange(10) for _ in range(m))
        if len(ts)>=m and rng.random()<.6:
            i=rng.randrange(len(ts)-m+1);q=ts[i:i+m]
        expected=[i for i in range(len(ts)-len(q)+1) if ts[i:i+len(q)]==q];f=index(ts)
        for name,call in arms.items():
            if call(f,q)!=expected:raise AssertionError("fuzz "+name)
            fuzz+=1
    eligible=[]
    for folder in root.iterdir():
        if not folder.is_dir():continue
        fs=sorted((p for p in folder.glob("*.txt") if p.stem.isdecimal()),key=lambda p:int(p.stem))
        if len(fs)>=2:eligible.append((folder,fs))
    eligible.sort(key=lambda z:hashlib.sha256(("upstream-postings-v1:"+z[0].name).encode()).digest())
    cases=[];nrev=0;bytes_read=0;manifest=hashlib.sha256()
    for folder,fs in eligible[group*48:(group+1)*48]:
        for p in fs:
            if p.stat().st_size>65536:continue
            b=p.read_bytes();ts=tokenizer.token_texts(b);f=index(ts);nrev+=1;bytes_read+=len(b)
            manifest.update(p.relative_to(root).as_posix().encode()+bytes([0])+hashlib.sha256(b).digest())
            queries=[]
            for m in (1,2,4,8,16):
                if len(ts)<m:continue
                for _ in range(5):
                    j=rng.randrange(len(ts)-m+1);queries.append(ts[j:j+m])
            common=sorted(f.positions,key=lambda t:(-len(f.positions[t]),t))[:4]
            queries.extend((t,t) for t in common)
            queries.append(("cdgabsenttoken9347",))
            for q in queries:
                expected=[i for i in range(len(ts)-len(q)+1) if ts[i:i+len(q)]==q]
                cases.append((f,q,expected))
    if not cases:raise ValueError("empty corpus")
    checks=0;blocks=[]
    for _ in range(7):
        order=list(arms);rng.shuffle(order);rows=list(cases);rng.shuffle(rows);block={}
        for name in order:
            durations=[];call=arms[name]
            for f,q,want in rows:
                t=perf_counter_ns();got=call(f,q);durations.append(perf_counter_ns()-t)
                if got!=want:raise AssertionError("real oracle "+name)
                checks+=1
            block[name]={"total_ns":sum(durations),"p50_ns":statistics.median(durations),"p95_ns":sorted(durations)[int(.95*(len(durations)-1))]}
        blocks.append(block)
    return {"schema":"cdg-upstream-postings-v1","group":group,"revisions":nrev,"source_bytes":bytes_read,"source_manifest_sha256":manifest.hexdigest(),"queries":len(cases),"fuzz_comparisons":fuzz,"timed_oracle_checks":checks,"mismatches":0,"blocks":blocks,"limits":["kernel-level only; Python packing and C++ shifting allocations charged","actual scalar/galloping source, not SIMD variant","exposed sampled Wikipedia histories; no end-to-end speed claim"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--lib",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,1],required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    report=run(a.root,a.lib,a.group);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");print(json.dumps(report,sort_keys=True))
