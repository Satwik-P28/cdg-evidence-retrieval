"""Independent evidence verifier: exhaustive literal sets, not the JS DP.

Checks result completeness and witness validity, not physical storage or source
authenticity. Original raw frames are not present in the published artifacts.
"""
import argparse
import hashlib
import itertools
import json
import re
from pathlib import Path

WINDOWS = (1, 2, 4, 8)
PINS = {"cpython": "60403a5409ff2c3f3b07dd2ca91a7a3e096839c7",
        "bips": "0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814"}

def require(test, message):
    if not test:
        raise ValueError(message)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def integer(x, low, high):
    return type(x) is int and low <= x <= high

def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate JSON key")
        result[k] = v
    return result

def load(p):
    return json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique)

def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":")).encode()

def optimize(f, d, window):
    # Independently enumerate subsets of literal indices; no DP or state masks.
    n = len(f)
    best = sum(f)
    for k in range(n):
        for tail in itertools.combinations(range(1, n), k):
            literals = {0, *tail}
            cost = sum(f[i] for i in literals)
            for t in range(1, n):
                if t in literals:
                    continue
                candidates = [d[t][j] for j in literals if 0 < t-j <= window and d[t][j] is not None]
                if not candidates:
                    break
                cost += min(candidates)
                if cost > best:
                    break
            else:
                best = min(best, cost)
    return best

def online(f, d, window, last_literals=False):
    anchors = []
    total = 0
    for t, full in enumerate(f):
        eligible = anchors[-window:] if last_literals else [j for j in anchors if t-j <= window]
        costs = [d[t][j] for j in eligible if d[t][j] is not None]
        if costs:
            total += min(costs)
        else:
            total += full
            anchors.append(t)
    return total

def witness(f, d, window, choices):
    require(isinstance(choices, list) and len(choices)==len(f), "invalid witness length")
    anchors = set()
    total = 0
    for t, j in enumerate(choices):
        require(integer(j,0,t), "invalid witness index")
        if j == t:
            anchors.add(t)
            total += f[t]
        else:
            require(j in anchors and t-j<=window and d[t][j] is not None, "ineligible witness dependency")
            total += d[t][j]
    return total

def verify(costs, results):
    provenance = costs["provenance"]
    require(provenance==results["provenance"], "provenance mismatch")
    require(provenance["zstandard"]=="0.25.0", "codec version")
    require(set(provenance["corpora"])==set(PINS), "corpus set")
    histories = {}
    counts = {c: [0,0,0] for c in PINS}
    for h in costs["histories"]:
        c,p = h["corpus"],h["path"]
        require(c in PINS and isinstance(p,str) and bool(p) and (c,p) not in histories,"duplicate or invalid history")
        f,d,ids = h["f"],h["d"],h["identities"]
        n=len(f)
        require(2<=n<=16 and len(d)==len(ids)==n, "invalid history dimensions")
        require(sha(canonical(ids))==h["source_sha256"],"identity manifest digest")
        for t, ident in enumerate(ids):
            require(re.fullmatch("[0-9a-f]{40}",ident["commit"]) and re.fullmatch("[0-9a-f]{40}",ident["blob"]) and re.fullmatch("[0-9a-f]{64}",ident["sha256"]), "bad identity")
            require(integer(ident["bytes"],1,131072) and integer(f[t],1,262144), "invalid byte count")
            require(t==0 or ids[t-1]["blob"]!=ident["blob"], "consecutive duplicate")
            require(len(d[t])==t, "triangular dimensions")
            for j,x in enumerate(d[t]):
                if x is not None:
                    require(integer(x,1,f[t]-1) and 5*x<=4*f[t] and 2*(f[j]+x)<=3*f[t] and 2*(ids[j]["bytes"]+ident["bytes"])<=5*ident["bytes"],"admission bound")
        histories[c,p]=h
        counts[c][0]+=1;counts[c][1]+=n;counts[c][2]+=n*(n+1)//2
    for c,(n,revs,checks) in counts.items():
        m=provenance["corpora"][c]
        require(m["pin"]==PINS[c] and 1<=n<=8 and n==m["histories"] and checks==m["codec_roundtrips"], "provenance counts")
        require(n+len(m["exclusions"])==m["examined_paths"]<=24,"selection counts")
    expected={(c,p,w) for c,p in histories for w in WINDOWS}
    seen=set(); totals={}
    for r in results["rows"]:
        c,p,w=r["corpus"],r["path"],r["window"]
        key=c,p,w
        require(key in expected and key not in seen,"unexpected or duplicate result")
        seen.add(key)
        h=histories[c,p]; f,d=h["f"],h["d"]
        require(r["source_sha256"]==h["source_sha256"] and r["revisions"]==len(f),"row identity")
        opt=optimize(f,d,w)
        require(r["exact"]==opt==witness(f,d,w,r["choices"]), "incorrect optimum/witness")
        require(r["greedy"]==online(f,d,w) and r["last_k_literal_greedy"]==online(f,d,w,True),"incorrect comparator")
        require(r["snapshot"]==sum(f) and opt<=r["greedy"]<=sum(f),"invalid total")
        key=f"{c}/W{w}"
        a=totals.setdefault(key,{"histories":0,"revisions":0,"snapshot":0,"greedy":0,"exact":0,"last_k_literal_greedy":0,"strict_improvements":0})
        a["histories"]+=1;a["revisions"]+=len(f)
        for k in ("snapshot","greedy","exact","last_k_literal_greedy"): a[k]+=r[k]
        a["strict_improvements"]+=int(opt<r["greedy"])
    require(seen==expected,"missing result")
    return {"histories":len(histories),"revisions":sum(x[1] for x in counts.values()),"reported_codec_roundtrips":sum(x[2] for x in counts.values()),"independent_exhaustive_optima":len(seen),"totals":dict(sorted(totals.items()))}

def audit(directory):
    names={"costs.json","results.json"}
    seen=set()
    for line in (directory/"SHA256SUMS").read_text().splitlines():
        digest,name=line.split()
        require(name in names and name not in seen,"invalid checksum member")
        seen.add(name)
        require(sha((directory/name).read_bytes())==digest,"checksum mismatch")
    require(seen==names,"checksum coverage")
    c,r=load(directory/"costs.json"),load(directory/"results.json")
    result=verify(c,r)
    # Negative controls: corruption, missing result, duplicate result, bad witness.
    import copy
    controls=0
    for mutate in (lambda x: x["rows"].pop(), lambda x: x["rows"].append(copy.deepcopy(x["rows"][0])),
                   lambda x: x["rows"][0].__setitem__("exact",x["rows"][0]["exact"]+1),
                   lambda x: x["rows"][0]["choices"].__setitem__(0,1)):
        bad=copy.deepcopy(r);mutate(bad)
        try: verify(c,bad)
        except ValueError: controls+=1
        else: raise AssertionError("negative control accepted")
    bad=copy.deepcopy(c);bad["histories"][0]["identities"][0]["bytes"]+=1
    try: verify(bad,r)
    except ValueError: controls+=1
    else: raise AssertionError("tampered manifest accepted")
    result["negative_controls_rejected"]=controls
    return result

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("directory",type=Path)
    print(json.dumps(audit(ap.parse_args().directory),sort_keys=True,indent=2))
