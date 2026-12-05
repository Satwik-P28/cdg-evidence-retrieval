"""Independently check frozen R129 records and fresh exact-code replay.

This is a deterministic comparison of recorded outcomes, not a proof of the
underlying ranking or codec implementation. Timing is explicitly excluded.
"""
import argparse
import hashlib
import json
from pathlib import Path

PINS = {
    "cpython": ("60403a5409ff2c3f3b07dd2ca91a7a3e096839c7","b385e695dd75995df21ee467c3c2bec67415a27300446c0bffdc24c3e76eac83",355,9166848,5210112),
    "bips": ("0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814","4108f00c68c7c62ca43e7d460f79ef137528eb2c956447e57354fb69a164239b",395,7589888,4780032),
}
TIMING = {"append","source_lookup","warm_rank","warm_receipt"}
# SQLite layout is environment-dependent. Report any discrepancy separately,
# never silently normalize away the headline storage numbers.
LAYOUT = {"sqlite_bytes","pre_vacuum_sqlite_bytes","wal_bytes_before_checkpoint"}
POLICIES = {"snapshot","bounded_anchor"}

def require(cond,msg):
    if not cond:
        raise ValueError(msg)

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")

def load(path):
    def pairs(items):
        d={}
        for k,v in items:
            require(k not in d,"duplicate JSON key")
            d[k]=v
        return d
    return json.loads(path.read_text(),object_pairs_hook=pairs)

def validate(x,kind):
    pin,digest,n,old,new=PINS[kind]
    m,r=x["manifest"],x["result"]
    require(x["round"]==129 and x["corpus"]==kind and m["pin"]==pin,"identity")
    require(hashlib.sha256(canonical(m)).hexdigest()==x["manifest_sha256"]==digest,"manifest hash")
    require(r["revisions"]==n==len(m["origins"]) and r["documents"]==80==len(m["retained_paths"]),"cohort count")
    require(len(set(m["retained_paths"]))==80 and len(m["first_parent_path_touch_snapshots"])==401,"cohort uniqueness or window")
    ords={p:0 for p in m["retained_paths"]}
    raw=0
    for g,o in enumerate(m["origins"],1):
        p=o["path"]
        require(o["g"]==g and p in ords and o["ordinal"]==ords[p],"revision sequence")
        require(type(o["bytes"]) is int and o["bytes"]>=0,"source length")
        ords[p]+=1;raw+=o["bytes"]
    require(all(ords.values()) and raw==r["raw_source_bytes"],"source byte total")
    require(sum(i>1 for i in ords.values())==r["changed_documents"],"changed count")
    require(r["cutoffs"]==m["cutoffs"] and len(r["cutoffs"])==4 and r["queries_per_cutoff"]==80 and len(r["query_plan"])==80,"query plan")
    require(set(r["policies"])==POLICIES and len(r["crash_stages_passed"])==10 and len(set(r["crash_stages_passed"]))==10,"policy/stage coverage")
    a,b=(r["policies"][p] for p in ("snapshot","bounded_anchor"))
    for s in (a,b):
        require(s["source_reads"]==n and s["receipt_checks"]==320 and s["max_score_error"]==0,"correctness counts")
        require(s["ranked_hits"]==a["ranked_hits"] and s["reopen_replays"]==320 and s["pinned_replays"]==80 and s["fresh_replays"]==80,"replay counts")
        require(abs(s["decoded_source_bytes"]/raw-s["decode_amplification"])<1e-12,"amplification arithmetic")
    require(a["decoded_source_bytes"]==raw and b["max_activation_relative_to_snapshot_frame"]<=1.5 and b["max_decode_relative_to_nonempty_request"]<=2.5,"logical constraints")
    require(a["sqlite_bytes"]>0 and b["sqlite_bytes"]>0,"storage size")
    return {"revisions":n,"source_checks":a["source_reads"]+b["source_reads"],"ranking_checks_per_policy":a["receipt_checks"],"snapshot_bytes":a["sqlite_bytes"],"anchor_bytes":b["sqlite_bytes"],"storage_reduction_percent":100*(1-b["sqlite_bytes"]/a["sqlite_bytes"]),"decode_amplification":b["decode_amplification"],"external_receipt_bytes_per_policy":b["external_receipt_bytes"]}

def compare(ref,fresh,kind):
    original=validate(ref,kind);replay=validate(fresh,kind)
    require((original["snapshot_bytes"],original["anchor_bytes"])==PINS[kind][3:],"reference storage")
    require(ref["manifest"]==fresh["manifest"] and ref["limits"]==fresh["limits"],"manifest or limitations mismatch")
    a,b=ref["result"],fresh["result"]
    require(set(a)==set(b),"result field coverage")
    for k in a:
        if k!="policies": require(a[k]==b[k],f"deterministic field {k}")
    layout=[]
    for p in sorted(POLICIES):
        u,v=a["policies"][p],b["policies"][p]
        require(set(u)==set(v),"policy field coverage")
        for k in u:
            if k in TIMING:
                require(u[k]["samples"]==v[k]["samples"],f"timing sample count {p}/{k}")
            elif k in LAYOUT:
                if u[k]!=v[k]: layout.append({"policy":p,"field":k,"original":u[k],"fresh":v[k]})
            else:
                require(u[k]==v[k],f"deterministic field {p}/{k}")
    return {"corpus":kind,"original":original,"fresh":replay,"semantic_and_payload_reproduction":True,"physical_layout_equal":not layout,"layout_differences":layout,"timing_equality_claimed":False}

def main():
    p=argparse.ArgumentParser();p.add_argument("corpus",choices=PINS);p.add_argument("reference",type=Path);p.add_argument("fresh",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    ref,fresh=load(a.reference),load(a.fresh)
    report=compare(ref,fresh,a.corpus)
    import copy
    rejected=0
    for mutate in (lambda x:x["result"]["policies"]["snapshot"].__setitem__("max_score_error",1), lambda x:x["manifest"]["origins"].pop(), lambda x:x["result"]["query_plan"].reverse(), lambda x:x["result"]["policies"]["bounded_anchor"].__setitem__("payload_bytes",1)):
        bad=copy.deepcopy(fresh);mutate(bad)
        try:compare(ref,bad,a.corpus)
        except ValueError:rejected+=1
        else:raise AssertionError("negative control accepted")
    report["negative_controls_rejected"]=rejected
    a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
    require(report["physical_layout_equal"],"physical layout discrepancy: preserve and investigate; do not promote")

if __name__=="__main__":
    main()
