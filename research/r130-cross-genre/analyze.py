"""Fail-closed result coverage and descriptive repository-level effects."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics

HERE=Path(__file__).resolve().parent
SPECS=json.loads((HERE/"sources.json").read_text())
ARMS={"snapshot","prev_budget","anchor8","prev8","bounded_anchor"}
CODE="a327ad56d530968f7732d30b7f74a3e9b9c99476"
STAGES={"source","index","ledger","meta","commit"}

def require(ok,msg):
    if not ok:raise ValueError(msg)

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")

def load(path):
    def pairs(items):
        d={}
        for k,v in items:
            require(k not in d,"duplicate JSON key")
            d[k]=v
        return d
    return json.loads(path.read_text(),object_pairs_hook=pairs)

def validate(x):
    c=x["corpus"];spec=SPECS[c];m=x["manifest"];r=x["result"]
    require(x["source"]==spec and x["original_code"]==CODE and x["seed"]==130,"source or code pin")
    require(hashlib.sha256(canonical(m)).hexdigest()==x["manifest_sha256"],"manifest digest")
    require(m["repo"]==spec["repo"] and m["pin"]==spec["pin"] and m["window"]==200 and m["salt"]=="CDG-cross-genre-v1|","selection protocol")
    pre=x["preflight"];cohort=pre["cohort"]
    require(pre["corpus"]==c and pre["metadata_only"] is True and pre["baseline"]==m["baseline"] and cohort==min(48,pre["eligible_count"]) and 24<=cohort<=48,"metadata preflight")
    require(len(m["selected_paths"])==cohort and len(set(m["selected_paths"]))==cohort,"baseline cohort")
    retained=set(m["retained_paths"]);excluded=set(m["excluded_deleted"])
    require(24<=len(retained)<=cohort and 4*len(retained)>=3*cohort and not retained&excluded and retained|excluded==set(m["selected_paths"]),"attrition accounting")
    require(all(p.startswith(spec["prefix"]) and p.endswith(spec["suffix"]) for p in retained|excluded),"path eligibility")
    require(len(m["first_parent_path_touch_snapshots"])==201 and len(m["cutoffs"])>=2,"snapshot coverage")
    n=len(m["origins"])
    require(n==r["revisions"] and r["documents"]==len(retained) and r["cutoffs"]==m["cutoffs"],"result coverage")
    counts={p:0 for p in retained}
    for g,o in enumerate(m["origins"],1):
        p=o["path"];require(p in counts and o["g"]==g and o["ordinal"]==counts[p],"revision sequence")
        counts[p]+=1
    require(all(counts.values()) and sum(o["bytes"] for o in m["origins"])==r["raw_source_bytes"],"source coverage")
    require(set(r["policies"])==ARMS and len(r["crash_stages_passed"])==len(ARMS)*5 and set(r["crash_stages_passed"])=={f"{a}:{s}" for a in ARMS for s in STAGES},"arm or fault coverage")
    q=r["queries_per_cutoff"];require(q>0 and q==len(r["query_plan"]),"query coverage")
    comparisons=q*len(r["cutoffs"])
    hitcounts=set();metrics={}
    for arm,p in r["policies"].items():
        require(p["source_reads"]==n and p["receipt_checks"]==comparisons and p["reopen_replays"]==comparisons and p["pinned_replays"]==q and p["fresh_replays"]==q,"correctness counts")
        require(0<=p["max_score_error"]<=1e-11 and p["sqlite_bytes"]>0,"rank or storage")
        hitcounts.add(p["ranked_hits"])
        require(sum(p["depth_counts"].values())==n and max(map(int,p["depth_counts"]))==p["max_dependency_depth"],"depth accounting")
        if arm in {"bounded_anchor","prev_budget"}:
            require(p["max_dependency_depth"]<=1 and p["max_activation_relative_to_snapshot_frame"]<=1.5 and p["max_decode_relative_to_nonempty_request"]<=2.5,"logical bounds")
        metrics[arm]={k:p[k] for k in ("sqlite_bytes","payload_bytes","decode_amplification","max_dependency_depth","max_score_error","max_activation_relative_to_snapshot_frame","max_decode_relative_to_nonempty_request","source_reads","receipt_checks","external_receipt_bytes")}
    require(len(hitcounts)==1,"rank count mismatch")
    cand=metrics["bounded_anchor"]["sqlite_bytes"]
    return {"corpus":c,"genre":spec["genre"],"eligible_baseline_paths":pre["eligible_count"],"revisions":n,"documents":len(retained),"excluded_paths":len(excluded),"rank_checks_per_arm":comparisons,
            "reduction_vs_matched_budget":1-cand/metrics["prev_budget"]["sqlite_bytes"],
            "reduction_vs_snapshot":1-cand/metrics["snapshot"]["sqlite_bytes"],
            "metrics":metrics,"manifest_sha256":x["manifest_sha256"]}

def analyze(records):
    found={}
    for x in records:
        c=x["corpus"];require(c in SPECS and c not in found,"duplicate or unexpected family")
        found[c]=validate(x)
    missing=sorted(set(SPECS)-set(found))
    result={"complete":not missing,"missing":missing,"families":found,"population_inference":None}
    if not missing:
        effects={c:x["reduction_vs_matched_budget"] for c,x in found.items()}
        result.update({"primary_median":statistics.median(effects.values()),"primary_range":[min(effects.values()),max(effects.values())],
                       "leave_one_family_out_medians":{c:statistics.median(v for k,v in effects.items() if k!=c) for c in effects},
                       "primary_all_families_at_least_10pct":all(v>=.10 for v in effects.values()),
                       "secondary_all_families_at_least_20pct":all(x["reduction_vs_snapshot"]>=.20 for x in found.values())})
    result["genre_descriptive"]={}
    for genre in sorted({x["genre"] for x in SPECS.values()}):
        expected={k for k,v in SPECS.items() if v["genre"]==genre}
        if expected<=set(found):
            values=[found[k]["reduction_vs_matched_budget"] for k in sorted(expected)]
            result["genre_descriptive"][genre]={"n_repositories":len(values),"median":statistics.median(values),"range":[min(values),max(values)]}
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("directory",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    require(not analyze([])["complete"],"empty coverage accepted")
    result=analyze([load(p) for p in sorted(a.directory.glob("**/result.json"))])
    a.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,sort_keys=True))
    require(result["complete"],"incomplete study; no headline")

if __name__=="__main__":main()
