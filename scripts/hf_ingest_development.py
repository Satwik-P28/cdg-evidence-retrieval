"""Bounded development-only acquisition and measured boundary cost labels.

Source: MIT-licensed Rust Book; no evaluation families. No HF credentials.
No execution of downloaded source. Immutable shard identity excludes timings.
"""
import base64
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import re
import statistics
import sys
from time import perf_counter_ns
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/literature-boundary-postings"))
from boundary_postings import align,scan_anchors,boundary_anchors

REPO="rust-lang/book"
PATHS=(
    ("ch03-01-variables-and-mutability.md","ch03-03-how-functions-work.md","ch03-05-control-flow.md","ch04-02-references-and-borrowing.md"),
    ("ch04-03-slices.md","ch05-01-defining-structs.md","ch05-03-method-syntax.md","ch06-02-match.md"),
    ("ch08-02-strings.md","ch08-03-hash-maps.md","ch09-02-recoverable-errors-with-result.md","ch10-01-syntax.md"),
    ("ch10-02-traits.md","ch10-03-lifetime-syntax.md","ch11-01-writing-tests.md","ch13-02-iterators.md"),
    ("ch14-03-cargo-workspaces.md","ch15-01-box.md","ch03-02-data-types.md","ch04-01-what-is-ownership.md"),
)
LICENSE_SHA="25597d5838fa4cd7ff5c3c2bb1d1b4c3731eda7f"
COPYRIGHT_SHA="0fc3ea43fea6a7d57b309ed05efc0804aee1d2a8"
PROTOCOL="cdg-boundary-enumeration-cost-v1"
def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def git_sha(b):return hashlib.sha1(f"blob {len(b)}".encode()+bytes([0])+b).hexdigest()
def api(path):
    token=os.environ.get("GH_TOKEN","")
    headers={"Accept":"application/vnd.github+json","User-Agent":"CDG-ingest"}
    if token:headers["Authorization"]="Bearer "+token
    with urlopen(Request("https://api.github.com/repos/"+REPO+path,headers=headers),timeout=40) as f:
        if f.geturl().split("/")[2]!="api.github.com":raise ValueError("unexpected response host")
        raw=f.read(2000001)
    if len(raw)>2000000:raise ValueError("API cap")
    return json.loads(raw)
def blob(path,commit):
    x=api("/contents/"+quote(path)+"?ref="+commit)
    if x["encoding"]!="base64":raise ValueError("encoding")
    b=base64.b64decode("".join(x["content"].split()),validate=True)
    if len(b)!=x["size"] or len(b)>160000 or git_sha(b)!=x["sha"]:raise ValueError("source integrity")
    b.decode("utf-8",errors="strict")
    return b,x["sha"]
def tokens(b):
    # This benchmark deliberately measures an enumeration primitive, not CDG tokenizer.
    return tuple(re.findall(r"\w+|[^\w\s]",b.decode("utf-8")))[:5000]
def labels(a,b,old,new,seed):
    ref,rev=tokens(a),tokens(b)
    if not ref or not rev:return []
    regions=align(ref,rev)
    for x,y,v in regions:
        if ref[x:y]!=rev[v:v+y-x]:raise ValueError("bad alignment")
    posts=defaultdict(list)
    for i,t in enumerate(ref):posts[t].append(i)
    rng=random.Random(seed);rows=[]
    for j in range(48):
        m=min(len(rev),(1,2,4,8)[j%4]);k=rng.randrange(m)
        s=rng.randrange(len(rev)-m+1)
        q=rev[s:s+m];p=posts[q[k]]
        args=(regions,p,k,m,len(rev))
        brute=tuple(i for i in range(len(rev)-m+1) if rev[i+k]==q[k]
            and any(v<=i+k<v+y-x and not(v<=i and i+m<=v+y-x) for x,y,v in regions))
        times={"scan":[],"seek":[]}
        for _ in range(7):
            order=[("scan",scan_anchors),("seek",boundary_anchors)];rng.shuffle(order)
            for name,fn in order:
                t=perf_counter_ns();actual=fn(*args);times[name].append(perf_counter_ns()-t)
                if actual!=brute:raise AssertionError("candidate oracle mismatch")
        rows.append({"schema":PROTOCOL,"split":"development","family":REPO,
            "reference_sha256":old["sha256"],"revision_sha256":new["sha256"],
            "path":new["path"],"query_index":j,
            "features":{"anchor_postings":len(p),"regions":len(regions),"phrase_len":m,"offset":k,
                        "reference_tokens":len(ref),"revision_tokens":len(rev)},
            "candidate_count":len(brute),"timing_ns":times,
            "median_ns":{k:statistics.median(v) for k,v in times.items()},"oracle_equal":True})
    return rows
def main():
    group=int(os.environ["GROUP"])
    if not 0<=group<len(PATHS):raise ValueError("group")
    out=Path("staged");out.mkdir(exist_ok=True)
    records=[];rows=[];exclusions=[];notices={}
    for name in PATHS[group]:
        path="src/"+name
        cs=api("/commits?path="+quote(path,safe="")+"&per_page=6")
        history=[]
        for c in reversed(cs):
            commit=c["sha"]
            if not re.fullmatch("[0-9a-f]{40}",commit):raise ValueError("commit")
            if commit not in notices:
                lic,ls=blob("LICENSE-MIT",commit);copy,csum=blob("COPYRIGHT",commit)
                if ls!=LICENSE_SHA or csum!=COPYRIGHT_SHA:
                    exclusions.append({"path":path,"commit":commit,"reason":"unapproved license notice",
                                       "mit_blob":ls,"copyright_blob":csum})
                    continue
                notices[commit]=(lic.decode(),copy.decode())
            try:body,git=blob(path,commit)
            except Exception as e:
                # Only absent snapshots can be excluded; errors are never silently ignored.
                from urllib.error import HTTPError
                if not isinstance(e,HTTPError) or e.code!=404:raise
                exclusions.append({"path":path,"commit":commit,"reason":"exact path absent (404)"});continue
            row={"family":REPO,"split":"development","path":path,"commit":commit,
                 "committed_at":c["commit"]["committer"]["date"],"git_blob_sha1":git,"sha256":sha(body),
                 "bytes":len(body),"content_base64":base64.b64encode(body).decode(),
                 "license":"MIT","license_text":notices[commit][0],"copyright_notice":notices[commit][1]}
            records.append(row);history.append((body,row))
        if len(history)<2:raise ValueError("insufficient revisions "+path)
        for i,((a,old),(b,new)) in enumerate(zip(history,history[1:])):
            if old["sha256"]!=new["sha256"]:
                rows.extend(labels(a,b,old,new,20261204+i))
    if not records or not rows:raise ValueError("empty shard")
    identity=sha(canonical({"protocol":PROTOCOL,"revisions":[[r["path"],r["commit"],r["sha256"]] for r in records]}))
    files={"revisions.jsonl":b"".join(canonical(r)+b"\n" for r in records),
           "measurements.jsonl":b"".join(canonical(r)+b"\n" for r in rows)}
    for name,b in files.items():
        if len(b)>5000000:raise ValueError("shard cap")
        (out/name).write_bytes(b)
    receipt={"schema":PROTOCOL,"identity":identity,"group":group,"source_commit":os.environ["GITHUB_SHA"],
             "revisions":len(records),"source_bytes":sum(r["bytes"] for r in records),
             "unique_source_bytes":sum({r["sha256"]:r["bytes"] for r in records}.values()),
             "training_rows":len(rows),"oracle_comparisons":len(rows)*14,"exclusions":exclusions,
             "files":{name:sha(b) for name,b in files.items()}}
    (out/"manifest.json").write_bytes(canonical(receipt)+b"\n")
    print(json.dumps(receipt,sort_keys=True))
if __name__=="__main__":main()
