"""Pinned public KEV text, controlled copy detection (not independent CTI truth).

Derived records are generated from real public descriptions. Distinct catalog
records are different-record controls, not verified independent observations.
A match is a candidate lineage edge only, never an attestation or root merge.
No exploit execution, network probing, or vulnerable-system interaction.
"""
import argparse
import hashlib
import itertools
import json
import random
import re
import time
import urllib.request
from collections import Counter
from pathlib import Path

REVISION = "3e9ea62d609114762f7e6d3d210bfb89eb8bac66"
BLOB = "2507dd6c2fddde47868481364741e9e89249d9ba"
URL = f"https://raw.githubusercontent.com/cisagov/kev-data/{REVISION}/known_exploited_vulnerabilities.json"
THRESHOLDS = (0.45,0.55,0.65,0.75,0.85,0.95)
MAX_BYTES = 10_000_000


def load_snapshot(path):
    if path.exists():
        raw = path.read_bytes()
    else:
        request = urllib.request.Request(URL,headers={"User-Agent":"CDG-QEPIC-research"})
        with urllib.request.urlopen(request,timeout=60) as response:
            raw = response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError("catalog exceeds cap")
    if len(raw)>MAX_BYTES:
        raise ValueError("catalog exceeds cap")
    git_blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if git_blob != BLOB:
        raise ValueError("pinned Git blob mismatch")
    data = json.loads(raw)
    if data["count"] != len(data["vulnerabilities"]) or data["count"] != 1814:
        raise ValueError("unexpected catalog cardinality")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(raw)
    return data, hashlib.sha256(raw).hexdigest()


def tokens(text):
    return tuple(re.findall(r"[a-z0-9]+",text.casefold()))


def shingles(words,n=3):
    return frozenset(zip(*(words[i:] for i in range(n)))) if len(words)>=n else frozenset()


def score(a,b,method):
    x,y=tokens(a),tokens(b)
    if method=="exact":
        return float(a==b)
    if method=="normalized":
        return float(x==y)
    if method=="unigram":
        xx,yy=set(x),set(y)
    elif method=="trigram":
        xx,yy=shingles(x),shingles(y)
    else:
        raise ValueError("unknown detector")
    return len(xx&yy)/len(xx|yy) if xx|yy else 0.0


def derivatives(text):
    words=tokens(text)
    if len(words)<12:
        raise ValueError("short description")
    mid=len(words)//2
    return {
        "exact": text,
        "format": "  ".join(words).upper(),
        "excerpt": " ".join(words[:max(8,int(len(words)*0.65))]),
        "reordered": " ".join(words[mid:]+words[:mid]),
        "context_added": "Public catalog entry. Review the published advisory and applicable guidance. "+text,
    }


def split_records(data):
    groups={}
    for row in data["vulnerabilities"]:
        if len(tokens(row["shortDescription"]))>=12:
            groups.setdefault(row["vendorProject"].casefold(),[]).append(row)
    parts={"fit":[],"dev":[]}
    for vendor,rows in sorted(groups.items()):
        # Split by vendor, not by individual derivative.
        part="fit" if int(hashlib.sha256(("vendor:"+vendor).encode()).hexdigest(),16)%2==0 else "dev"
        parts[part].extend(rows)
    for key,rows in parts.items():
        rows.sort(key=lambda r: hashlib.sha256(r["cveID"].encode()).hexdigest())
        parts[key]=rows[:250]
    if min(map(len,parts.values()))<100:
        raise ValueError("insufficient split")
    return parts


def examples(rows):
    # Keep one fixed hard same-vendor and one fixed cross-vendor control per root.
    # No matching labels, identifiers, vendor names or timestamps enter the scorer
    # except insofar as they are already present in the public description text.
    result=[]
    for row in rows:
        root=row["cveID"]
        text=row["shortDescription"]
        for kind,copy in derivatives(text).items():
            result.append((root,kind,True,text,copy))
        eligible=[r for r in rows if r["cveID"]!=root]
        same=[r for r in eligible if r["vendorProject"].casefold()==row["vendorProject"].casefold()]
        other=[r for r in eligible if r["vendorProject"].casefold()!=row["vendorProject"].casefold()]
        for kind,choices in (("same_vendor_other_record",same),("cross_vendor_other_record",other)):
            if not choices:
                continue
            # Choose most similar normalized unigram among different records.
            candidate=max(choices,key=lambda r:(score(text,r["shortDescription"],"unigram"),r["cveID"]))
            result.append((root,kind,False,text,candidate["shortDescription"]))
    return result


def evaluate(scored,threshold):
    counts=Counter()
    by_kind={}
    for root,kind,label,value in scored:
        predicted=value>=threshold
        status=("tp" if predicted else "fn") if label else ("fp" if predicted else "tn")
        counts[status]+=1
        by_kind.setdefault(kind,Counter())[status]+=1
    tp,fp,tn,fn=[counts[k] for k in ("tp","fp","tn","fn")]
    return {"tp":tp,"fp":fp,"tn":tn,"fn":fn,
            "precision":tp/max(1,tp+fp),"recall":tp/max(1,tp+fn),
            "false_positive_rate":fp/max(1,fp+tn),
            "by_kind":{k:dict(v) for k,v in sorted(by_kind.items())}}


def bootstrap(scored,threshold,seed=821206,reps=1000):
    groups={}
    for row in scored:
        groups.setdefault(row[0],[]).append(row)
    roots=sorted(groups)
    rng=random.Random(seed)
    precision,recall,fpr=[],[],[]
    # Root-cluster resampling; controls can share counterpart records.
    # Intervals are descriptive, not guarantees of independent source sampling.
    for _ in range(reps):
        sampled=list(itertools.chain.from_iterable(groups[rng.choice(roots)] for _ in roots))
        m=evaluate(sampled,threshold)
        precision.append(m["precision"]);recall.append(m["recall"]);fpr.append(m["false_positive_rate"])
    return {key:[sorted(values)[24],sorted(values)[974]]
            for key,values in (("precision",precision),("recall",recall),("fpr",fpr))}


def run(path):
    data,digest=load_snapshot(path)
    parts=split_records(data)
    fit,dev=examples(parts["fit"]),examples(parts["dev"])
    output={}
    for method in ("exact","normalized","unigram","trigram"):
        started=time.perf_counter_ns()
        scored_fit=[(root,kind,label,score(a,b,method)) for root,kind,label,a,b in fit]
        scored_dev=[(root,kind,label,score(a,b,method)) for root,kind,label,a,b in dev]
        candidates=(1.0,) if method in ("exact","normalized") else THRESHOLDS
        stats=[(t,evaluate(scored_fit,t)) for t in candidates]
        feasible=[(t,m) for t,m in stats if m["false_positive_rate"]<=0.01]
        # Fail closed by disabling candidate suggestions if no fit threshold meets cap.
        threshold=max(feasible,key=lambda p:(p[1]["recall"],p[0]))[0] if feasible else 1.1
        output[method]={"threshold":threshold,"fit":evaluate(scored_fit,threshold),
                        "dev":evaluate(scored_dev,threshold),"fit_thresholds":stats,
                        "dev_thresholds_diagnostic":[(t,evaluate(scored_dev,t)) for t in candidates],
                        "fit_perfect_score_different_record_controls":sum(not label and value==1.0 for _,_,label,value in scored_fit),
                        "dev_perfect_score_different_record_controls":sum(not label and value==1.0 for _,_,label,value in scored_dev),
                        "dev_root_cluster_intervals":bootstrap(scored_dev,threshold),
                        "elapsed_ns":time.perf_counter_ns()-started}
    return {"scope":"semi-synthetic derivatives of pinned KEV descriptions; different-record controls; no actual independent-source labels or claim truth",
            "revision":REVISION,"git_blob":BLOB,"sha256":digest,"catalog_count":data["count"],
            "fit_roots":len(parts["fit"]),"dev_roots":len(parts["dev"]),
            "fit_pairs":len(fit),"dev_pairs":len(dev),"detectors":output}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_KEV_LINEAGE",json.dumps(result,sort_keys=True),flush=True)
