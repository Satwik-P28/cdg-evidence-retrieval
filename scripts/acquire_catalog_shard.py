#!/usr/bin/env python3
"""Acquire a bounded, previously unmeasured catalog shard, preserving Git blob identity."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.request
from audit_remote_histories import audit

RESEARCH_REVISION="4e2d49657c86eef2c0b38aaef866523b313f82c7"
MAX_DOC=262144

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def plans(protocol,catalog,source_id,width,evaluator_key):
    source=next(s for s in protocol["sources"] if s["id"]==source_id)
    if catalog["source"]!=source_id or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",source["repo"]):
        raise ValueError("source identity mismatch")
    tags=source["tags"]
    revisions=catalog["revisions"]
    if set(tags)!=set(revisions) or any(not re.fullmatch(r"[0-9a-f]{40}",v) for v in revisions.values()):
        raise ValueError("invalid frozen revisions")
    if not 1<=width<=4 or len(catalog["candidates"])>500:
        raise ValueError("catalog budget exceeded")
    rows=[]
    seen=set()
    for row in catalog["candidates"]:
        path=row["path"]
        if path in seen or path in source["paths"]:
            raise ValueError("duplicate or existing history")
        seen.add(path)
        if not re.fullmatch(r"[A-Za-z0-9_./-]+",path) or ".." in path.split("/") or not path.startswith(("docs/","doc/")) or not path.endswith((".rst",".md",".txt")):
            continue
        ids=row["blob_ids"]
        if len(ids)!=len(tags) or any(not re.fullmatch(r"[0-9a-f]{40}",x) for x in ids):
            raise ValueError("invalid Git blob identity")
        if len(set(ids))<2 or len(set(ids))!=row["distinct_blobs"]:
            raise ValueError("invalid changing-history count")
        if not 0<row["sum_source_bytes"]<=MAX_DOC*len(tags):
            raise ValueError("source byte budget exceeded")
        rows.append(row)
    rows.sort(key=lambda r:(-r["distinct_blobs"],hashlib.sha256(r["path"].encode()).hexdigest()))
    for start in range(0,len(rows),width):
        batch=rows[start:start+width]
        plan={"source":{**source,"paths":[r["path"] for r in batch]},
              "revisions":{t:revisions[t] for t in tags},"rows":batch,
              "scope":"catalog-derived development only; no prospective holdout",
              "evaluator_key":evaluator_key}
        plan["key"]=digest(plan)[:24]
        yield plan

def completed(repo,source,key):
    # A completion artifact is published only by a successful benchmark job;
    # an acquisition artifact, PR smoke test, or failed diagnostic is not completion.
    name=f"cdg-expanded-result-{source}-{key}"
    response=json.loads(subprocess.check_output(
        ["gh","api",f"repos/{repo}/actions/artifacts?name={name}&per_page=10"],
        text=True,timeout=30))
    return any(a["name"]==name and not a["expired"] for a in response["artifacts"])

def acquire(plan,out):
    source=plan["source"]
    manifest={"source":source,"revisions":plan["revisions"],"scope":plan["scope"],"documents":[]}
    out.mkdir(parents=True,exist_ok=True)
    verified_blobs = {}
    for row in plan["rows"]:
        for tag,blob in zip(source["tags"],row["blob_ids"]):
            rev=plan["revisions"][tag]
            url=f'https://raw.githubusercontent.com/{source["repo"]}/{rev}/{row["path"]}'
            if blob in verified_blobs:
                # Git tree metadata binds this exact blob to each revision.
                # Avoid fetching unchanged bytes repeatedly within a shard.
                sha,size=verified_blobs[blob]
            else:
                request=urllib.request.Request(url,headers={"User-Agent":"CDG-bounded-catalog-research/1"})
                for retry in range(3):
                    try:
                        with urllib.request.urlopen(request,timeout=30) as r:
                            data=r.read(MAX_DOC+1)
                        break
                    except OSError:
                        if retry==2: raise
                        time.sleep(2**retry)
                if not data or len(data)>MAX_DOC:
                    raise ValueError("download byte budget exceeded")
                # Git object hash includes its type and byte length.
                actual=hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()
                if actual!=blob:
                    raise ValueError("catalog Git blob identity mismatch")
                data.decode("utf-8")
                sha=hashlib.sha256(data).hexdigest()
                size=len(data)
                (out/(sha+".txt")).write_bytes(data)
                verified_blobs[blob]=(sha,size)
            manifest["documents"].append({"path":row["path"],"tag":tag,"commit":rev,"url":url,
                                          "bytes":size,"sha256":sha,"git_blob":blob})
    manifest["acquisition"]={"revision_documents":len(manifest["documents"]),"verified_blob_fetches":len(verified_blobs),"avoided_duplicate_fetches":len(manifest["documents"])-len(verified_blobs)}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    # Acquisition checks hash and coverage; downstream worker independently
    # checks exact counts and performance from replayed bytes.
    return manifest

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--protocol",type=Path,required=True)
    p.add_argument("--catalog",type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--repo",required=True)
    p.add_argument("--width",type=int,default=4)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--smoke",action="store_true")
    a=p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",a.repo):
        raise ValueError("invalid research repository")
    root=Path(__file__).resolve().parent
    evaluator_key=digest([RESEARCH_REVISION,*[hashlib.sha256((root/name).read_bytes()).hexdigest() for name in
                  ("benchmark_remote_history_counts.py","audit_remote_histories.py","collect_remote_histories.py","acquire_catalog_shard.py")]])
    protocol=json.loads(a.protocol.read_text())
    catalog=json.loads(a.catalog.read_text())
    a.evidence.mkdir(parents=True,exist_ok=True)
    choices=list(plans(protocol,catalog,a.source,a.width,evaluator_key))
    selected=next((x for x in choices if a.smoke or not completed(a.repo,a.source,x["key"])),None)
    if selected is None:
        state={"status":"exhausted","source":a.source,"available_shards":len(choices),"reason":"all retained result keys complete; no new evidence claimed"}
    else:
        manifest=acquire(selected,a.out)
        (a.evidence/"manifest.json").write_bytes((a.out/"manifest.json").read_bytes())
        derived={**protocol,"scope":selected["scope"],"max_document_bytes":MAX_DOC,"sources":[selected["source"]]}
        (a.evidence/"selected-protocol.json").write_text(json.dumps(derived,indent=2)+"\n")
        (a.evidence/"plan.json").write_text(json.dumps(selected,indent=2)+"\n")
        state={"status":"acquired","source":a.source,"key":selected["key"],"documents":len(manifest["documents"]),
               "available_shards":len(choices),"evaluator_key":evaluator_key,"acquisition":manifest["acquisition"]}
    (a.evidence/"state.json").write_text(json.dumps(state,indent=2)+"\n")
    print(json.dumps(state,indent=2))

if __name__=="__main__":
    main()
