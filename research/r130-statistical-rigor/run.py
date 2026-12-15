"""Repeated full-index benchmark using frozen R130 implementation and data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import sys
import tempfile

ARMS = ("snapshot", "prev_budget", "anchor8", "prev8", "bounded_anchor")
SEEDS = (130,132,131,133,135,134,136)
CODE = "a327ad56d530968f7732d30b7f74a3e9b9c99476"
TIMING = {"append", "source_lookup", "warm_rank", "warm_receipt"}
LAYOUT = {"sqlite_bytes", "pre_vacuum_sqlite_bytes", "wal_bytes_before_checkpoint"}

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--corpus",choices=("cpython","bips"),required=True)
    p.add_argument("--seed",type=int,choices=SEEDS,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.original.resolve()/"experiments/round-130"))
    import matched_archive as m
    import subprocess
    actual=subprocess.check_output(["git","-C",str(a.original),"rev-parse","HEAD"],text=True).strip()
    require(actual==CODE,"original code pin")
    m.POLICIES=ARMS
    reference=json.loads(a.reference.read_text())
    events,manifest=m.collect(a.root,a.corpus)
    require(manifest==reference["manifest"],"frozen manifest mismatch")
    digest=hashlib.sha256(m.canonical(manifest)).hexdigest()
    require(digest==reference["manifest_sha256"],"manifest digest mismatch")
    ext=(a.original/"experiments/round-118/cdgfts.so").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        result=m.experiment(Path(tmp),events,manifest,ext,repeats=3,seed=a.seed)
        result["crash_stages_passed"]=m.crash_audit(Path(tmp),ext)
    result=json.loads(json.dumps(result))
    ref=reference["result"]
    errors=[]
    for key in ("revisions","documents","changed_documents","raw_source_bytes","cutoffs","queries_per_cutoff","query_plan","repetitions"):
        if result[key]!=ref[key]:errors.append(key)
    expected=list(ARMS);random.Random(a.seed).shuffle(expected)
    if result["build_order"]!=expected:errors.append("build order")
    if set(result["policies"])!=set(ARMS):errors.append("policy coverage")
    if set(result["crash_stages_passed"])!={f"{arm}:{stage}" for arm in ARMS for stage in m.STAGES}:errors.append("crash stage coverage")
    for arm in ARMS:
        old,new=ref["policies"][arm],result["policies"][arm]
        if set(old)!=set(new):errors.append(arm+"/field coverage")
        for key,value in old.items():
            if key in TIMING:
                if new[key]["samples"]!=value["samples"]:errors.append(arm+"/"+key+"/sample count")
            elif new.get(key)!=value:errors.append(arm+"/"+key)
    receipt={"corpus":a.corpus,"seed":a.seed,"original_code":actual,
             "reference_sha256":hashlib.sha256(a.reference.read_bytes()).hexdigest(),
             "manifest_sha256":digest,"manifest":manifest,"result":result,
             "validation_errors":errors,"hosted_run_id":os.getenv("GITHUB_RUN_ID"),
             "hosted_run_attempt":os.getenv("GITHUB_RUN_ATTEMPT"),
             "hosted_job":os.getenv("GITHUB_JOB")}
    a.output.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    require(not errors,"frozen deterministic mismatch: "+repr(errors))

if __name__=="__main__":
    main()
