"""Analyze paired run-level medians; no query-level pseudoreplication."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import statistics

CORPORA=("cpython","bips")
SEEDS=(130,132,131,133,135,134,136)
ALPHA=Fraction(1,20)
MARGIN=1.10
ARMS=("snapshot","prev_budget","anchor8","prev8","bounded_anchor")

def require(ok,msg):
    if not ok:raise ValueError(msg)

def tail(n,k):
    return Fraction(sum(math.comb(n,i) for i in range(k,n+1)),2**n)

def holm(p):
    ordered=sorted(p,key=lambda k:(p[k],k))
    adjusted={};prior=Fraction(0)
    for i,k in enumerate(ordered):
        prior=max(prior,min(Fraction(1),(len(ordered)-i)*p[k]))
        adjusted[k]=prior
    return adjusted

def load(path):
    def pairs(items):
        d={}
        for k,v in items:
            require(k not in d,"duplicate JSON key")
            d[k]=v
        return d
    return json.loads(path.read_text(),object_pairs_hook=pairs)

def analyze(records):
    expected={(c,s) for c in CORPORA for s in SEEDS};rows={}
    for r in records:
        k=r["corpus"],r["seed"]
        require(k in expected and k not in rows,"unexpected or duplicate run")
        rows[k]=r
    missing=sorted(expected-set(rows))
    invalid=[list(k) for k,r in rows.items() if r["validation_errors"]]
    if missing or invalid:
        return {"complete":False,"missing":missing,"invalid":invalid,"inference":None}
    # All outcomes are retained; fixed sample size and no exclusion on speed.
    out={};pvals={}
    for c in CORPORA:
        rr=[rows[c,s] for s in SEEDS]
        require(len({x["manifest_sha256"] for x in rr})==1,"inconsistent manifests")
        require(len({(x["hosted_run_id"],x["hosted_run_attempt"]) for x in rr})==1,"mixed attempts")
        pairs=[]
        for x in rr:
            pol=x["result"]["policies"]
            require(set(pol)==set(ARMS),"missing arm")
            b=pol["bounded_anchor"];q=pol["prev_budget"]
            t,u=b["source_lookup"]["median_us"],q["source_lookup"]["median_us"]
            require(math.isfinite(t) and math.isfinite(u) and t>0 and u>0,"invalid timing")
            pairs.append({"seed":x["seed"],"candidate_first":x["result"]["build_order"].index("bounded_anchor")<x["result"]["build_order"].index("prev_budget"),
                          "source_lookup_ratio":t/u,"candidate_us":t,"matched_budget_us":u,
                          "storage_reduction_vs_matched_budget":1-b["sqlite_bytes"]/q["sqlite_bytes"],
                          "archive_bytes":{a:pol[a]["sqlite_bytes"] for a in ARMS},
                          "decode_amplification":{a:pol[a]["decode_amplification"] for a in ARMS}})
        ratios=[x["source_lookup_ratio"] for x in pairs]
        wins=sum(x<MARGIN for x in ratios)
        pvals[c]=tail(len(ratios),wins)
        out[c]={"runs":pairs,"n_runner_jobs":len(ratios),"n_dataset_families":1,
                "median_ratio_of_run_medians":statistics.median(ratios),
                "exact_order_statistic_interval":[min(ratios),max(ratios)],
                "conditional_interval_coverage":float(1-Fraction(2,2**len(ratios))),
                "within_10pct_margin_strict":wins,"sign_test_one_sided_p":float(pvals[c]),
                "storage_gate_all_runs":all(x["storage_reduction_vs_matched_budget"]>=0.10 for x in pairs)}
    adjusted=holm(pvals)
    for c in CORPORA:
        out[c]["holm_adjusted_p"]=float(adjusted[c])
        out[c]["conditional_timing_gate"]=adjusted[c]<=ALPHA and out[c]["exact_order_statistic_interval"][1]<MARGIN
    return {"complete":True,"corpora":out,"primary_margin":MARGIN,"alpha_familywise":float(ALPHA),
            "conditional_simultaneous_interval_coverage_lower_bound":float(1-Fraction(4,2**len(SEEDS))),
            "scope":"Fixed exposed corpus families; paired job-level medians; conditional on independent exchangeable runner signs, not population or host-independence claim."}

def selftest():
    require(tail(7,7)==Fraction(1,128) and tail(7,6)==Fraction(8,128),"binomial calculation")
    require(holm({"a":Fraction(1,128),"b":Fraction(8,128)})=={"a":Fraction(1,64),"b":Fraction(1,16)},"Holm")
    require(not analyze([])["complete"],"missing rows accepted")
    try:analyze([{"corpus":"cpython","seed":130}]*2)
    except ValueError:pass
    else:raise AssertionError("duplicate accepted")

def main():
    p=argparse.ArgumentParser();p.add_argument("directory",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    selftest()
    report=analyze([load(p) for p in sorted(a.directory.glob("**/run.json"))])
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,sort_keys=True))
    require(report["complete"],"incomplete fixed experiment, no inference")

if __name__=="__main__":main()
