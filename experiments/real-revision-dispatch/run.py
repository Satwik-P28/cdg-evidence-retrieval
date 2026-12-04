"""Frozen development comparison on pinned real document histories.
No new novelty claim; tokenization and in-memory controls differ from CDG production.
"""
import argparse
import base64
from bisect import bisect_left, bisect_right
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import re
import sys
from time import perf_counter_ns
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/literature-boundary-postings"))
from boundary_postings import align, boundary_anchors, scan_anchors, oracle_starts

def acquire(repo, path, commit):
    url = f"https://api.github.com/repos/{repo}/contents/{quote(path)}?ref={commit}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "CDG-research"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urlopen(Request(url, headers=headers), timeout=45) as response:
        if response.geturl().split("/")[2] != "api.github.com":
            raise ValueError("unexpected response host")
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("API response cap")
    obj = json.loads(raw)
    if obj["encoding"] != "base64":
        raise ValueError("unsupported encoding")
    body = base64.b64decode("".join(obj["content"].split()), validate=True)
    if len(body) != obj["size"]:
        raise ValueError("size mismatch")
    sha = hashlib.sha1(f"blob {len(body)}".encode()+bytes([0])+body).hexdigest()
    if sha != obj["sha"]:
        raise ValueError("upstream Git blob mismatch")
    tokens = tuple(re.findall(r"\w+|[^\w\s]", body.decode("utf-8"), flags=re.UNICODE))
    return tokens[:12000], {"commit":commit, "git_blob_sha1":sha,
        "source_sha256":hashlib.sha256(body).hexdigest(), "bytes":len(body),
        "total_tokens":len(tokens), "used_tokens":min(len(tokens),12000)}

def postings(tokens, mask=None):
    d = defaultdict(list)
    for i,t in enumerate(tokens):
        if mask is None or not mask[i]:
            d[t].append(i)
    return {t:tuple(p) for t,p in d.items()}

def locate(tokens, p, q, k):
    m=len(q)
    return tuple(i-k for i in p.get(q[k],()) if 0<=i-k<=len(tokens)-m and tokens[i-k:i-k+m]==q)

def pair(ref, rev, seed):
    rng=random.Random(seed)
    t=perf_counter_ns()
    regions=align(ref,rev)
    mask=bytearray(len(rev))
    for a,b,v in regions:
        if ref[a:b]!=rev[v:v+b-a]:
            raise AssertionError("invalid alignment")
        mask[v:v+b-a]=b"\x01"*(b-a)
    rp,lp=postings(ref),postings(rev,mask)
    compact_build=perf_counter_ns()-t
    t=perf_counter_ns(); vp=postings(rev); positional_build=perf_counter_ns()-t
    if not ref or not rev:
        raise ValueError("empty revision")
    qs=[]
    for i in range(48):
        m=(1,2,4,8)[i%4]
        m=min(m,len(rev))
        if i%3==0 and regions:
            a,b,v=regions[rng.randrange(len(regions))]
            start=max(0,min(len(rev)-m,v+b-a-m//2))
        else:
            start=rng.randrange(len(rev)-m+1)
        q=rev[start:start+m]
        if i%8==7:
            q=q[:-1]+("\x00UNMATCHABLE",)
        qs.append(q)
    def full(q):
        k=min(range(len(q)),key=lambda i:len(vp.get(q[i],())))
        return locate(rev,vp,q,k)
    def compact(q, method):
        m=len(q)
        k=min(range(m),key=lambda i:len(rp.get(q[i],()))+len(lp.get(q[i],())))
        rr=locate(ref,rp,q,k)
        result=[]
        for a,b,v in regions:
            if b-a<m:continue
            lo=bisect_left(rr,a);hi=bisect_right(rr,b-m)
            result.extend(v+p-a for p in rr[lo:hi])
        ps=rp.get(q[k],())
        if method=="dispatch":
            method="seek" if len(ps)>=16*max(1,len(regions)) else "scan"
        boundary=(boundary_anchors if method=="seek" else scan_anchors)(regions,ps,k,m,len(rev))
        for s in boundary:
            if rev[s:s+m]==q:result.append(s)
        for p in lp.get(q[k],()):
            s=p-k
            if 0<=s<=len(rev)-m and rev[s:s+m]==q:result.append(s)
        return tuple(sorted(result))
    arms={"positional":full,"scan":lambda q:compact(q,"scan"),
          "seek":lambda q:compact(q,"seek"),"dispatch":lambda q:compact(q,"dispatch")}
    expected=[oracle_starts(rev,q) for q in qs]
    for name,fn in arms.items():
        for q,want in zip(qs,expected):
            if fn(q)!=want:raise AssertionError(("oracle mismatch",name,q,want,fn(q)))
    blocks=[]
    for _ in range(7):
        order=list(arms);rng.shuffle(order)
        times={}
        for name in order:
            fn=arms[name];t=perf_counter_ns();got=[fn(q) for q in qs]
            times[name]=perf_counter_ns()-t
            if got!=expected:raise AssertionError("timed mismatch "+name)
        blocks.append(times)
    return {"ref_tokens":len(ref),"rev_tokens":len(rev),"regions":len(regions),
        "local_tokens":len(rev)-sum(mask),"queries":len(qs),"checks":len(qs)*len(arms),
        "compact_build_ns":compact_build,"positional_build_ns":positional_build,
        "blocks_ns":blocks}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--family",type=int,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    cfg=json.loads((Path(__file__).parent/"protocol.json").read_text())
    f=cfg["families"][a.family]
    data=[]; manifest=[]
    for c in f["commits"]:
        t,rec=acquire(f["repo"],f["path"],c["sha"])
        data.append(t);manifest.append(rec)
    results=[pair(x,y,cfg["protocol"]["seed"]+i) for i,(x,y) in enumerate(zip(data,data[1:]))]
    result={"family":f["repo"],"path":f["path"],"manifest":manifest,
            "pair_results":results,"checks":sum(x["checks"] for x in results),
            "mismatches":0,"limitations":["development only", "truncated token prefixes if over 12000",
                "full in-memory phrase locate, not persisted engine",
                "revision tokens available to every arm; no compressed reconstruction measured",
                "no independent confirmation or novelty claim"]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"family":result["family"],"checks":result["checks"],"mismatches":0,
                      "raw_bytes":sum(x["bytes"] for x in manifest)}))
if __name__=="__main__":main()
