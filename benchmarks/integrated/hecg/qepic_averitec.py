"""External-domain AVeriTeC development evaluation.

The supplied QA annotations are oracle evidence written by fact-checkers,
not autonomously retrieved reports. This is not the official AVeriTeC
shared-task evaluation. Host diversity is a proxy, never proof of
independent sources. No fact-checking justification, article URL, label,
or source identity enters the prediction features. No live URL fetching.
"""
import argparse
import collections
import hashlib
import json
import math
import re
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

REV="7c62d1ec8df3fb560d6efe2b85fa191135636f81"
PINS={
    "train":("0f190e115cf2ee23416e8a539c8d6ac043d7cc83",10184813),
    "dev":("40974243267f395dc583d805d10f043812419249",1785475),
}
LABELS=("Supported","Refuted","Not Enough Evidence","Conflicting Evidence/Cherrypicking")
GRID=(0.0,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9,0.95,0.99)
TARGET=0.10
MIN_ACCEPTED=20
MODES=("claim","all_qa","unique_qa","host_capped")
METHODS=MODES+("host_floor","qa_floor","host_agreement","host_stability")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def acquire(cache,split):
    blob,n=PINS[split];p=cache/(split+".json")
    if p.exists():raw=p.read_bytes()
    else:
        url=f"https://raw.githubusercontent.com/MichSchli/AVeriTeC/{REV}/data/{split}.json"
        with urllib.request.urlopen(url,timeout=90) as f:raw=f.read(n+1)
    if len(raw)!=n or hashlib.sha1(b"blob "+str(n).encode()+b"\0"+raw).hexdigest()!=blob:
        raise ValueError("pinned data mismatch")
    cache.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    data=json.loads(raw)
    if not isinstance(data,list):raise ValueError("expected dataset list")
    return data,{"split":split,"revision":REV,"git_blob":blob,"sha256":digest(raw),"bytes":n}


def words(value):
    return re.findall(r"[^\W_]+",str(value or "").casefold(),flags=re.UNICODE)


def claim_key(row):
    return " ".join(words(row["claim"]))


def host(url):
    if not isinstance(url,str):return ""
    # Archive wrapper is not the original publisher. Strip only the
    # documented timestamp/path wrapper, otherwise abstain from attribution.
    if url.startswith(("https://web.archive.org/web/","http://web.archive.org/web/")):
        match=re.match(r"https?://web\.archive\.org/web/[^/]+/(https?://.+)",url)
        if not match:return ""
        url=match.group(1)
    try:
        p=urlsplit(url)
        if p.scheme not in ("http","https") or not p.hostname:return ""
        h=p.hostname.lower().rstrip(".")
        if h.startswith("www."):h=h[4:]
        return h
    except ValueError:return ""


def qa_items(row):
    items=[]
    for q in row.get("questions") or []:
        for a in q.get("answers") or []:
            tokens=tuple(words(q.get("question"))+words(a.get("answer")))
            if not tokens:continue
            items.append((host(a.get("source_url") or a.get("cached_source_url")),tokens))
    return items


def features(row,mode,excluded_host=None):
    base=collections.Counter("c:"+w for w in words(row["claim"]))
    if mode=="claim":return base
    items=[(h,t) for h,t in qa_items(row) if excluded_host is None or h!=excluded_host]
    if mode=="unique_qa":
        items=[("",t) for t in sorted({t for _,t in items})]
    if mode=="host_capped":
        by_host=collections.defaultdict(set)
        for h,t in items:by_host[h].add(t)
        # One occurrence per lexical feature per host, including one
        # unknown-host bucket. Different hosts are not necessarily independent.
        for group in by_host.values():
            base.update("q:"+w for w in set(w for t in group for w in t))
    else:
        for _,t in items:base.update("q:"+w for w in t)
    return base


class NB:
    """Fixed multinomial naive Bayes; descriptive score, not calibrated probability."""
    def fit(self,rows,mode):
        self.mode=mode;self.count=collections.Counter();self.totals=collections.Counter()
        self.tokens={l:collections.Counter() for l in LABELS};self.vocab=set()
        for row in rows:
            l=row["label"];f=features(row,mode)
            self.count[l]+=1;self.tokens[l].update(f);self.totals[l]+=sum(f.values())
            self.vocab.update(f)
        self.n=len(rows)
        if not all(self.count.values()) or set(self.count)!=set(LABELS):raise ValueError("missing training class")
        self.prior={l:math.log((self.count[l]+1)/(self.n+len(LABELS))) for l in LABELS}
        self.denom={l:math.log(self.totals[l]+len(self.vocab)) for l in LABELS}
        return self

    def predict(self,row,excluded_host=None):
        f=features(row,self.mode,excluded_host)
        scores={l:self.prior[l]+sum(n*(math.log(self.tokens[l][w]+1)-self.denom[l])
                                     for w,n in f.items() if w in self.vocab) for l in LABELS}
        winner=max(LABELS,key=lambda l:scores[l]);peak=scores[winner]
        # Softmax of NB log scores is only an uncalibrated ranking signal.
        confidence=1/sum(math.exp(s-peak) for s in scores.values())
        return winner,confidence


def predict(row,models):
    result={m:models[m].predict(row) for m in MODES}
    winner,c=result["host_capped"]
    items=qa_items(row);hosts=sorted({h for h,_ in items if h})
    nq=len({t for _,t in items})
    n=len(hosts)
    result["host_floor"]=(winner,c*n/(n+2))
    result["qa_floor"]=(winner,c*nq/(nq+2))
    result["host_agreement"]=(winner,c*sum(v[0]==winner for v in
                              (result[m] for m in ("all_qa","unique_qa","host_capped")))/3)
    # Leave-one-host-out is a model sensitivity diagnostic, not a
    # mathematically complete fragility certificate or copying annotation.
    ablations=[models["host_capped"].predict(row,h)[0] for h in hosts]
    stability=sum(v==winner for v in ablations)/n if n else 0.0
    result["host_stability"]=(winner,c*stability)
    return {"key":digest(claim_key(row).encode()),"label":row["label"],"hosts":n,"qa":nq,
            "ablation_flip":any(v!=winner for v in ablations),
            "methods":{m:{"prediction":v,"score":s,"correct":v==row["label"]} for m,(v,s) in result.items()}}


def metrics(rows,m,t):
    accepted=[r for r in rows if r["methods"][m]["score"]>=t]
    wrong=sum(not r["methods"][m]["correct"] for r in accepted)
    return {"threshold":t,"accepted":len(accepted),"wrong":wrong,
            "coverage":len(accepted)/len(rows),
            "selective_error":wrong/len(accepted) if accepted else None}


def choose(rows,m):
    eligible=[v for v in (metrics(rows,m,t) for t in GRID)
              if v["accepted"]>=MIN_ACCEPTED and v["selective_error"]<=TARGET]
    return max(eligible,key=lambda v:(v["accepted"],v["threshold"]))["threshold"] if eligible else 1.1


def matched(rows,m):
    ordered=sorted(rows,key=lambda r:(-r["methods"][m]["score"],r["key"]))
    result=[]
    for coverage in (0.1,0.2,0.3,0.5,0.7,0.9,1.0):
        n=max(1,int(len(rows)*coverage));sub=ordered[:n]
        result.append({"accepted":n,"coverage":n/len(rows),
                       "selective_error":sum(not r["methods"][m]["correct"] for r in sub)/n})
    return result


def controls():
    assert host("https://web.archive.org/web/20200101000000/https://www.example.com/x")=="example.com"
    assert host("https://www.example.com/x")=="example.com"
    assert not host("https://web.archive.org/web/invalid")
    row={"claim":"a claim","label":"Supported","justification":"private marker",
         "fact_checking_article":"https://leak.invalid/",
         "questions":[{"question":"Q","answers":[{"answer":"X","source_url":"https://a.example/x"},
                                                 {"answer":"X","source_url":"https://a.example/y"}]}]}
    assert features(row,"all_qa")["q:x"]==2
    assert features(row,"unique_qa")["q:x"]==1
    assert features(row,"host_capped")["q:x"]==1
    assert "q:x" not in features(row,"host_capped","a.example")
    assert all("private" not in w and "leak" not in w for m in MODES for w in features(row,m))
    # Prediction features must be invariant to changes in excluded gold metadata.
    changed=dict(row,label="Refuted",justification="different",fact_checking_article="another")
    assert all(features(row,m)==features(changed,m) for m in MODES)
    return 9


def run(cache):
    controls_n=controls()
    train,tp=acquire(cache,"train");dev,dp=acquire(cache,"dev")
    # Detect exact normalized claim overlap. Exclude overlapping development
    # claims rather than claiming the full official split if there is leakage.
    train_keys={claim_key(r) for r in train}
    overlap=[r for r in dev if claim_key(r) in train_keys]
    dev=[r for r in dev if claim_key(r) not in train_keys]
    if not dev:raise ValueError("empty development after overlap exclusion")
    all_labels={r["label"] for r in train+dev}
    if all_labels!=set(LABELS):raise ValueError("unexpected labels: "+repr(all_labels))
    fit=[];cal=[]
    for row in train:
        split=int(digest(("qepic-averitec-v1:"+claim_key(row)).encode())[:8],16)%5
        (cal if split==0 else fit).append(row)
    if {claim_key(r) for r in fit}&{claim_key(r) for r in cal}:raise ValueError("fit/cal overlap")
    models={m:NB().fit(fit,m) for m in MODES}
    calibration=[predict(r,models) for r in cal]
    selected={m:choose(calibration,m) for m in METHODS}
    test=[predict(r,models) for r in dev]
    results={m:{"selected":metrics(test,m,selected[m]),
                "calibration":metrics(calibration,m,selected[m]),
                "matched":matched(test,m),
                "full":metrics(test,m,0)} for m in METHODS}
    return {"scope":"oracle annotated QA evidence and source-host proxies; not official retrieval task or causal source independence",
            "pins":[tp,dp],"controls":controls_n,"fit":len(fit),"calibration":len(cal),
            "development":len(dev),"excluded_claim_overlap":len(overlap),
            "labels":dict(collections.Counter(r["label"] for r in dev)),
            "host_counts":dict(collections.Counter(r["hosts"] for r in test)),
            "host_ablation_flips":sum(r["ablation_flip"] for r in test),
            "threshold_grid":GRID,"target_calibration_error":TARGET,"minimum_acceptances":MIN_ACCEPTED,
            "results":results,"per_claim":test}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    result=run(args.cache);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_AVERITEC",json.dumps({k:v for k,v in result.items() if k!="per_claim"},sort_keys=True),flush=True)
