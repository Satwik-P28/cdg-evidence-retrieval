#!/usr/bin/env python3
"""Independent descriptive audit of remote source histories (no novel algorithm claim)."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unittest
import zlib

def tokens(data):
    return re.findall(r"[a-z0-9]+", data.decode("utf-8").lower())

def count_reference(words, query):
    return sum(words[i:i+len(query)] == query for i in range(len(words)-len(query)+1))

def audit(folder, expected_source=None):
    manifest = json.loads((folder/"manifest.json").read_text())
    source = manifest["source"]
    if expected_source is not None and source["id"] != expected_source:
        raise ValueError("source mismatch")
    expected = {(p,t) for p in source["paths"] for t in source["tags"]}
    rows = manifest["documents"]
    actual = [(r["path"],r["tag"]) for r in rows]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("incomplete or duplicate history")
    histories = defaultdict(dict)
    for row in rows:
        digest = row["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("invalid digest")
        if row["commit"] != manifest["revisions"][row["tag"]]:
            raise ValueError("revision mismatch")
        expected_url = "https://raw.githubusercontent.com/" + source["repo"] + "/" + row["commit"] + "/" + row["path"]
        if row["url"] != expected_url:
            raise ValueError("source URL mismatch")
        data = (folder/(digest+".txt")).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest or len(data) != row["bytes"]:
            raise ValueError("source content mismatch")
        histories[row["path"]][row["tag"]] = data
    result = []
    for path, versions in sorted(histories.items()):
        docs = [versions[t] for t in source["tags"]]
        words = [tokens(d) for d in docs]
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE f USING fts5(body, tokenize='ascii')")
        conn.executemany("INSERT INTO f(rowid,body) VALUES (?,?)", [(i+1," ".join(w)) for i,w in enumerate(words)])
        queries = sorted({tuple(w[i:i+n]) for w in words for n in (1,2,3,4) for i in range(0,max(0,len(w)-n+1),max(1,len(w)//24))})
        queries = queries[:256] + [("cdgabsenttoken9347",)]
        checked = 0
        for q in queries:
            query = '"'+" ".join(q)+'"'
            found = {row[0] for row in conn.execute("SELECT rowid FROM f WHERE f MATCH ?",(query,))}
            oracle = {i+1 for i,w in enumerate(words) if count_reference(w,list(q))}
            if found != oracle:
                raise AssertionError(f"FTS5 presence mismatch {path}: {query}")
            checked += len(words)
        conn.close()
        full = sum(len(zlib.compress(d,9)) for d in docs)
        distinct = {hashlib.sha256(d).hexdigest():d for d in docs}
        dedup = sum(len(zlib.compress(d,9)) for d in distinct.values())
        # Charge the version map: a 32-byte digest per snapshot. This is only a
        # modeled payload baseline, not a full on-disk storage comparison.
        mapped = dedup + 32*len(docs)
        result.append({"path":path,"versions":len(docs),"distinct":len(distinct),
                       "raw_bytes":sum(map(len,docs)),"full_zlib_bytes":full,
                       "dedup_zlib_plus_digest_map_bytes":mapped,"presence_checks":checked,
                       "scope":"descriptive baseline; no CDG performance claim"})
    return {"source":source["id"],"scope":manifest["scope"],"histories":result,
            "manifest_sha256":hashlib.sha256((folder/"manifest.json").read_bytes()).hexdigest()}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    result=audit(args.input,args.source)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
