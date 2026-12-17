"""Independent full-cohort result gates; no population inference."""
import json,hashlib,sys,math
from pathlib import Path
p=Path(sys.argv[1]);x=json.loads((p/"result.json").read_text());r=x["result"];m=x["manifest"]
def require(ok,msg):
    if not ok:raise ValueError(msg)
canonical=json.dumps(m,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")
require(hashlib.sha256(canonical).hexdigest()==x["manifest_sha256"]=="87aac977d81d5b75f10ac543ab58537e6f32ebdfd36aa764b6d4f33b4c4dc2f2","manifest")
require(r["documents"]==46 and r["revisions"]==454 and r["raw_source_bytes"]==412296805 and r["cutoffs"]==[46,207,322,454],"cohort")
arms={"snapshot","prev_budget","bounded_anchor"};require(set(r["policies"])==arms,"arms")
require(set(r["crash_stages_passed"])=={a+":"+s for a in arms for s in ("source","index","ledger","meta","commit")},"fault coverage")
q=r["queries_per_cutoff"];require(q>0 and q==len(r["query_plan"]),"query coverage")
for a,v in r["policies"].items():
    require(v["source_reads"]==454 and v["receipt_checks"]==4*q and v["reopen_replays"]==4*q and v["pinned_replays"]==q and v["fresh_replays"]==q,"replay counts")
    require(v["max_score_error"]<=1e-11 and v["sqlite_bytes"]>0,"ranking or storage")
    require(sum(v["depth_counts"].values())==454,"depth coverage")
    if a!="snapshot": require(v["max_dependency_depth"]<=1 and v["max_activation_relative_to_snapshot_frame"]<=1.5 and v["max_decode_relative_to_nonempty_request"]<=2.5,"logical bounds")
v=r["policies"];require(len({a["ranked_hits"] for a in v.values()})==1,"rank hit count")
a=v["bounded_anchor"]["sqlite_bytes"];b=v["prev_budget"]["sqlite_bytes"];c=v["snapshot"]["sqlite_bytes"]
summary={"complete":True,"source_bytes":r["raw_source_bytes"],"documents":46,"revisions":454,"source_checks":454*3,"rank_checks":4*q*3,"storage_savings_vs_snapshot":1-a/c,"storage_savings_vs_matched_budget":1-a/b,"primary_10pct_gate":1-a/b>=.10,"secondary_20pct_gate":1-a/c>=.20,"policies":v,"scope":"separate scale follow-up on exposed TypeScript cohort; warm timing descriptive only"}
(p/"summary.json").write_text(json.dumps(summary,sort_keys=True,indent=2)+"\n")
print(json.dumps(summary,sort_keys=True))
