"""Prospective source adapter for the frozen R130 full-index experiment."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
SPECS=json.loads((HERE/"sources.json").read_text())
CODE="a327ad56d530968f7732d30b7f74a3e9b9c99476"
ARMS=("snapshot","prev_budget","bounded_anchor")
SEED=130
WINDOW=200
COHORT=48
SALT="CDG-cross-genre-v1|"

def require(ok,msg):
    if not ok:raise ValueError(msg)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original",type=Path,required=True)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--corpus",choices=sorted(SPECS),required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    orig=a.original.resolve()
    require(subprocess.check_output(["git","-C",str(orig),"rev-parse","HEAD"],text=True).strip()==CODE,"original code mismatch")
    spec=SPECS[a.corpus]
    sys.path.insert(0,str(orig/"experiments/round-130"))
    import matched_archive as m
    m.SPECS[a.corpus]={"repo":spec["repo"],"pin":spec["pin"],"pathspec":[spec["prefix"].rstrip("/")],"license":spec["license"]}
    m.SALT=SALT
    m.POLICIES=ARMS
    def eligible(name,kind):
        require(kind==a.corpus,"unexpected corpus")
        return name.startswith(spec["prefix"]) and name.endswith(spec["suffix"])
    m.eligible=eligible
    def tree(root,commit,kind):
        require(kind==a.corpus,"unexpected corpus")
        raw=m.git(root,"ls-tree","-r","-z",commit,"--",spec["prefix"].rstrip("/")).stdout
        out={}
        for row in raw.split(b"\0"):
            if not row:continue
            info,name=row.split(b"\t",1)
            mode,typ,oid=info.decode("ascii").split()
            name=name.decode("utf8",errors="strict")
            if typ=="blob" and mode in ("100644","100755") and eligible(name,kind):out[name]=oid
        return out
    m.tree=tree
    commits=m.git(a.root,"log","--first-parent","--format=%H","-n",str(WINDOW),spec["pin"],"--",spec["prefix"].rstrip("/")).stdout.decode().splitlines()
    require(len(commits)==WINDOW,"insufficient path-touch history")
    baseline=m.git(a.root,"rev-parse",commits[-1]+"^1").stdout.decode().strip()
    eligible_count=len(tree(a.root,baseline,a.corpus))
    cohort=min(COHORT,eligible_count)
    preflight={"corpus":a.corpus,"baseline":baseline,"eligible_count":eligible_count,"cohort":cohort,"metadata_only":True}
    (a.output/"preflight.json").write_text(json.dumps(preflight,sort_keys=True,indent=2)+"\n")
    require(cohort>=24,"insufficient eligible baseline paths; no replacement")
    events,manifest=m.collect(a.root,a.corpus,pin=spec["pin"],window=WINDOW,cohort=cohort)
    manifest_sha=hashlib.sha256(m.canonical(manifest)).hexdigest()
    (a.output/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    require(len(manifest["retained_paths"])>=24 and 4*len(manifest["retained_paths"])>=3*cohort,"insufficient surviving paths; no replacement")
    require(len(manifest["selected_paths"])==cohort and manifest["baseline"]==baseline and len(manifest["first_parent_path_touch_snapshots"])==WINDOW+1,"selection mismatch")
    require(len(manifest["cutoffs"])>=2,"insufficient cutoffs")
    require(manifest_sha=="87aac977d81d5b75f10ac543ab58537e6f32ebdfd36aa764b6d4f33b4c4dc2f2","original failed cohort identity mismatch")
    require(len(events)==454 and len(manifest["retained_paths"])==46 and sum(len(raw) for _,_,raw in events)==412296805 and max(len(raw) for _,_,raw in events)==3057958,"original cohort counts")
    require(all(len(raw)<=8*1024*1024 for _,_,raw in events) and sum(len(raw) for _,_,raw in events)<=512*1024*1024,"separate scale resource cap; no replacement")
    ext=orig/"experiments/round-118/cdgfts.so"
    with tempfile.TemporaryDirectory(prefix="cdg-scale-") as temp:
        r=m.experiment(Path(temp),events,manifest,ext,repeats=3,seed=SEED)
        r["crash_stages_passed"]=m.crash_audit(Path(temp),ext)
    receipt={"study":"typescript-scale-followup","corpus":a.corpus,"source":spec,"manifest_sha256":manifest_sha,"manifest":manifest,
             "original_code":CODE,"seed":SEED,"result":r,"preflight":preflight,
             "hosted_run_id":os.getenv("GITHUB_RUN_ID"),"hosted_run_attempt":os.getenv("GITHUB_RUN_ATTEMPT")}
    (a.output/"result.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print("RESULT",a.corpus,len(events),len(manifest["retained_paths"]),manifest_sha)
if __name__=="__main__":main()
