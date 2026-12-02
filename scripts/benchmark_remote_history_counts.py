#!/usr/bin/env python3
"""Evaluate the existing R300 gap cursor and R302 native FTS5 exact-count control on remote histories."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time
import zlib
from audit_remote_histories import tokens, count_reference, audit

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--research-tree",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    audit(a.input,a.source)
    manifest=json.loads((a.input/"manifest.json").read_text())
    sys.path[:0]=[str(a.research_tree.resolve()/"experiments"/n) for n in ("round-302","round-300")]
    import cursor_control as cursor
    from native302 import NativeFts
    source=manifest["source"]
    rows={(r["path"],r["tag"]):r for r in manifest["documents"]}
    reports=[]
    rng=random.Random(20261202)
    for path in source["paths"]:
        docs=[tokens((a.input/(rows[path,t]["sha256"]+".txt")).read_bytes()) for t in source["tags"]]
        raw=cursor.encode_body(docs)
        gap=cursor.GapCursor(raw,[len(d) for d in docs])
        with tempfile.TemporaryDirectory() as tmp:
            # An empty reference is explicit; the baseline charges its row.
            native=NativeFts(docs, [], workdir=tmp, tag="remote")
            observations=[]
            for length in (1,2,3,4,8):
                pool=sorted({tuple(w[i:i+length]) for w in docs for i in range(len(w)-length+1)})
                queries=rng.sample(pool,min(16,len(pool)))+[("cdgabsenttoken9347",)*length]
                for query in queries:
                    want=[count_reference(w,list(query)) for w in docs]
                    times={}
                    funcs={"gap":lambda: gap.counts(query),"native":lambda: native.counts(query)[0]}
                    for repetition in range(5):
                        order=list(funcs)
                        rng.shuffle(order)
                        for name in order:
                            start=time.perf_counter_ns()
                            got=funcs[name]()
                            elapsed=time.perf_counter_ns()-start
                            if got!=want:
                                raise AssertionError(f"exact-count mismatch {path} {query} {name}")
                            times.setdefault(name,[]).append(elapsed)
                    observations.append({"phrase_length":length,"query_sha256":hashlib.sha256(" ".join(query).encode()).hexdigest(),
                                         "counts":sum(want),"samples_ns":times})
            native.con.close()
            reports.append({"path":path,"versions":len(docs),"queries":len(observations),
                            "exact_version_checks":len(observations)*len(docs)*10,
                            "gap_raw_index_bytes":len(raw),"gap_zlib_payload_bytes":len(zlib.compress(raw,9)),
                            "native_fts5_db_bytes":native.bytes,"observations":observations})
    report={"scope":"development diagnostics; no confirmatory speed or storage claim",
            "source":a.source,"seed":20261202,"histories":reports,
            "limitations":["single hosted runner per cohort","compressed gap payload and SQLite database are not full storage-equivalent","no reference payload in gap arm; empty reference row charged to native"]}
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"source":a.source,"queries":sum(r["queries"] for r in reports),"exact_version_checks":sum(r["exact_version_checks"] for r in reports)},indent=2))

if __name__=="__main__":
    main()
