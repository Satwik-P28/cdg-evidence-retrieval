#!/usr/bin/env python3
"""Enumerate candidate histories without downloading document bytes.

Discovery only: never relabel an exposed source as holdout. A candidate path
must exist at every resolved revision and satisfy a declared text-size limit.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import re

def api(path):
    return json.loads(subprocess.check_output(["gh","api",path],text=True,timeout=60))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--protocol",type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--max-bytes",type=int,default=262144)
    p.add_argument("--shard-size",type=int,default=16)
    a=p.parse_args()
    protocol=json.loads(a.protocol.read_text())
    source=next(s for s in protocol["sources"] if s["id"]==a.source)
    repo=source["repo"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo):
        raise ValueError("invalid repository")
    command=["git","ls-remote","--tags",f"https://github.com/{repo}.git"]
    for tag in source["tags"]:
        command.extend(["refs/tags/"+tag,"refs/tags/"+tag+"^{}"])
    refs={ref:commit for commit,ref in (line.split("\t") for line in subprocess.check_output(command,text=True,timeout=60).splitlines())}
    revisions={}
    for tag in source["tags"]:
        ref="refs/tags/"+tag
        revision=refs.get(ref+"^{}",refs.get(ref))
        if not revision or not re.fullmatch(r"[0-9a-f]{40}",revision):
            raise ValueError("unresolved tag: "+tag)
        revisions[tag]=revision
    common=None
    by_revision={}
    for tag,commit in revisions.items():
        tree=api(f"repos/{repo}/git/commits/{commit}")["tree"]["sha"]
        response=api(f"repos/{repo}/git/trees/{tree}?recursive=1")
        if response["truncated"]:
            raise ValueError(f"incomplete tree at {commit}")
        paths={x["path"]:x for x in response["tree"] if
               x["type"]=="blob" and x["mode"]=="100644" and
               x["path"].endswith((".rst",".md",".txt")) and
               x["path"].startswith(("docs/","doc/")) and
               0<x.get("size",0)<=a.max_bytes}
        by_revision[tag]=paths
        common=set(paths) if common is None else common & set(paths)
    candidates=[]
    existing=set(source["paths"])
    for path in sorted(common-existing):
        objects=[by_revision[t][path] for t in revisions]
        distinct=len({x["sha"] for x in objects})
        if distinct<2:
            continue
        candidates.append({"path":path,"distinct_blobs":distinct,
                           "sum_source_bytes":sum(x["size"] for x in objects),
                           "blob_ids":[x["sha"] for x in objects]})
    candidates.sort(key=lambda row:(-row["distinct_blobs"], hashlib.sha256(row["path"].encode()).hexdigest()))
    shards=[{"id":i//a.shard_size,"paths":[r["path"] for r in candidates[i:i+a.shard_size]]}
            for i in range(0,len(candidates),a.shard_size)]
    report={"source":source["id"],"scope":"development candidate inventory only; content and rights still require review",
            "revisions":revisions,"candidate_histories":len(candidates),
            "potential_versioned_documents":len(candidates)*len(revisions),
            "candidate_source_bytes":sum(r["sum_source_bytes"] for r in candidates),
            "candidates":candidates,"shards":shards}
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("candidates","shards","revisions")},indent=2))
if __name__=="__main__":
    main()
