#!/usr/bin/env python3
"""Bounded remote documentation acquisition. No third-party code is executed."""
import argparse
import hashlib
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

def sha(data):
    return hashlib.sha256(data).hexdigest()

def collect(protocol, source_id, output):
    source = next(s for s in protocol["sources"] if s["id"] == source_id)
    repo = source["repo"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid repository")
    tags = source["tags"]
    if len(tags) != len(set(tags)) or len(tags) > protocol["max_versions_per_file"]:
        raise ValueError("invalid version budget")
    args = ["git", "ls-remote", "--tags", "https://github.com/" + repo + ".git"]
    for tag in tags:
        args.extend(["refs/tags/" + tag, "refs/tags/" + tag + "^{}"])
    refs = dict((ref, commit) for commit, ref in
                (row.split("\t") for row in subprocess.check_output(args, text=True, timeout=60).splitlines()))
    revisions = {}
    for tag in tags:
        ref = "refs/tags/" + tag
        commit = refs.get(ref+"^{}", refs.get(ref))
        if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError(f"unresolved tag {tag}")
        revisions[tag] = commit
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"source": source, "revisions": revisions, "scope": protocol["scope"], "documents": []}
    for path in source["paths"]:
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or ".." in path.split("/"):
            raise ValueError("invalid source path")
        for tag, commit in revisions.items():
            url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
            request = urllib.request.Request(url, headers={"User-Agent": "CDG-research-bounded-acquisition/1"})
            for retry in range(3):
                try:
                    with urllib.request.urlopen(request, timeout=30) as response:
                        data = response.read(protocol["max_document_bytes"] + 1)
                    break
                except (OSError, TimeoutError):
                    if retry == 2:
                        raise
                    time.sleep(2 ** retry)
            if len(data) > protocol["max_document_bytes"] or not data:
                raise ValueError(f"source byte budget exceeded or empty: {url}")
            data.decode("utf-8")
            digest = sha(data)
            target = output / (digest + ".txt")
            if target.exists() and target.read_bytes() != data:
                raise ValueError("digest collision")
            target.write_bytes(data)
            manifest["documents"].append({"path":path,"tag":tag,"commit":commit,"url":url,
                                          "bytes":len(data),"sha256":digest})
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps({"source":source_id,"versions":len(revisions),"documents":len(manifest["documents"]),
                      "unique_contents":len(set(d["sha256"] for d in manifest["documents"]))},indent=2))

def replay(protocol, source_id, manifest_path, output):
    """Fetch exact already-resolved source revisions, checking original byte identity."""
    manifest = json.loads(manifest_path.read_text())
    source = next(s for s in protocol["sources"] if s["id"] == source_id)
    if source != manifest["source"] or manifest["scope"] != protocol["scope"]:
        raise ValueError("manifest differs from declared source protocol")
    rows = manifest["documents"]
    expected = {(p,t) for p in source["paths"] for t in source["tags"]}
    actual = [(r["path"],r["tag"]) for r in rows]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("incomplete or duplicate source manifest")
    output.mkdir(parents=True, exist_ok=True)
    for row in rows:
        revision = row["commit"]
        digest = row["sha256"]
        if not re.fullmatch(r"[0-9a-f]{40}", revision) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("invalid source identity")
        if revision != manifest["revisions"][row["tag"]]:
            raise ValueError("revision mismatch")
        url = f'https://raw.githubusercontent.com/{source["repo"]}/{revision}/{row["path"]}'
        if row["url"] != url:
            raise ValueError("unexpected source URL")
        target = output/(digest+".txt")
        if target.exists():
            data = target.read_bytes()
        else:
            request = urllib.request.Request(url, headers={"User-Agent":"CDG-research-bounded-replay/1"})
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read(protocol["max_document_bytes"]+1)
        if len(data) != row["bytes"] or len(data) > protocol["max_document_bytes"] or sha(data) != digest:
            raise ValueError("source replay differs: " + url)
        target.write_bytes(data)
    (output/"manifest.json").write_bytes(manifest_path.read_bytes())

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--protocol",type=Path,required=True)
    parser.add_argument("--source",required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--replay-manifest",type=Path)
    args=parser.parse_args()
    protocol=json.loads(args.protocol.read_text())
    if args.replay_manifest:
        replay(protocol,args.source,args.replay_manifest,args.out)
    else:
        collect(protocol,args.source,args.out)

if __name__=="__main__":
    main()
