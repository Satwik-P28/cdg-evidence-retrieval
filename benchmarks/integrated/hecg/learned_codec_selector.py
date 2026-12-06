"""Family-disjoint development screen for a learned lossless codec decision stump.
No query labels or confirmation queries; source-only archive, not end-to-end RAG.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from cdg.hecg.datasets import load_families
from codec_portfolio import NAMES, Archive, _encode, _pack

def features(raw):
    sample = raw[:4096]
    counts = Counter(sample)
    n = max(1, len(sample))
    entropy = -sum((c/n)*math.log2(c/n) for c in counts.values())
    repeat = sum(a == b for a,b in zip(sample, sample[1:]))/n
    return (len(raw), entropy, repeat, len(counts))

def best(rows):
    return min(NAMES, key=lambda name: (sum(r["sizes"][name] for r in rows), name))

def predict(model, x):
    if model["feature"] is None:
        return model["left"]
    return model["left"] if x[model["feature"]] <= model["threshold"] else model["right"]

def fit(rows):
    if not rows:
        raise ValueError("empty fit")
    fixed = best(rows)
    model = {"feature":None,"threshold":None,"left":fixed,"right":fixed}
    cost = sum(r["sizes"][fixed] for r in rows)
    tested = 1
    for j in range(4):
        values = sorted(r["features"][j] for r in rows)
        for t in sorted(set(values[(len(values)-1)*q//8] for q in range(1,8))):
            left = [r for r in rows if r["features"][j] <= t]
            right = [r for r in rows if r["features"][j] > t]
            if min(len(left),len(right)) < 8:
                continue
            a,b = best(left),best(right)
            total = sum(r["sizes"][a] for r in left)+sum(r["sizes"][b] for r in right)
            tested += 1
            if total < cost:
                model,cost = {"feature":j,"threshold":t,"left":a,"right":b},total
    return model,tested

def serialize(model):
    return json.dumps(model, sort_keys=True, separators=(",",":")).encode()

def run(corpora, limit):
    sources = {}
    for family,corpus in sorted(corpora.items()):
        docs = {hashlib.sha256(d.source).hexdigest():d.source for d in corpus.documents
                if 0 < len(d.source) <= 262144}
        sources[family] = docs
    counts = Counter(key for docs in sources.values() for key in docs)
    # Remove overlaps globally before deterministic selection; do not sample replacement
    # from evaluation results. All eligible inputs come from the development loader.
    sources = {f:{k:docs[k] for k in sorted(docs) if counts[k]==1}
               for f,docs in sources.items()}
    sources = {f:dict(list(docs.items())[:limit]) for f,docs in sources.items()}
    if len(sources)<3 or any(len(docs)<16 for docs in sources.values()):
        raise ValueError("insufficient disjoint development documents")
    rows = {}
    for family,docs in sources.items():
        rows[family] = []
        for key,raw in docs.items():
            start=time.perf_counter_ns()
            x=features(raw)
            feature_ns=time.perf_counter_ns()-start
            sizes,times={},{}
            for name in NAMES:
                start=time.perf_counter_ns()
                payload=_encode(name,raw)
                times[name]=time.perf_counter_ns()-start
                sizes[name]=len(payload)
            rows[family].append({"sha256":key,"features":x,"sizes":sizes,
                                 "codec_ns":times,"feature_ns":feature_ns})
    folds=[]
    for family,docs in sources.items():
        train=[r for f,rr in rows.items() if f!=family for r in rr]
        test=rows[family]
        if {r["sha256"] for r in train}&set(docs):
            raise ValueError("cross-fold source leak")
        start=time.perf_counter_ns()
        model,configs=fit(train)
        fixed=best(train)
        model_blob=serialize(model)
        model=json.loads(model_blob)
        fit_ns=time.perf_counter_ns()-start
        policies={"fixed_fit":lambda x:fixed,"fixed_zstd3":lambda x:"zstd3",
                  "fixed_zstd19":lambda x:"zstd19",
                  "size_rule":lambda x:"zstd3" if x[0]<4096 else "zstd19",
                  "learned":lambda x:predict(model,x)}
        by_id={r["sha256"]:r for r in test}
        arms={}
        for name in (*policies,"oracle"):
            chosen={}
            decision_ns=0
            encode_ns=0
            trial_ns=0
            trial_count=0
            for key,raw in docs.items():
                r=by_id[key]
                start=time.perf_counter_ns()
                if name=="oracle":
                    codec=min(NAMES,key=lambda c:(r["sizes"][c],c))
                    trial_ns+=sum(r["codec_ns"].values())
                    trial_count+=len(NAMES)
                else:
                    x=features(raw) if name in ("learned","size_rule") else (0,0,0,0)
                    codec=policies[name](x)
                decision_ns+=time.perf_counter_ns()-start
                start=time.perf_counter_ns()
                payload=_encode(codec,raw)
                encode_ns+=time.perf_counter_ns()-start
                if len(payload)!=r["sizes"][codec]:
                    raise ValueError("nonreproducible codec length")
                chosen[key]=(codec,payload)
            start=time.perf_counter_ns()
            blob=_pack(docs,chosen)
            archive=Archive(blob)
            pack_ns=time.perf_counter_ns()-start
            start=time.perf_counter_ns()
            for key,raw in docs.items():
                if archive.get(key)!=raw:
                    raise ValueError("exact source mismatch")
            verify_ns=time.perf_counter_ns()-start
            key=min(docs)
            _,pos,_,size,_=archive.records[key]
            damaged=bytearray(blob)
            damaged[pos+size//2]^=1
            try:
                Archive(bytes(damaged)).get(key)
            except ValueError:
                pass
            else:
                raise ValueError("corruption accepted")
            # Charge model for future encoding; fixed choice uses one-byte codec id.
            policy_bytes=len(model_blob) if name=="learned" else (1 if name=="fixed_fit" else 0)
            arms[name]={"archive_bytes":len(blob),"policy_bytes":policy_bytes,
                        "total_bytes":len(blob)+policy_bytes,
                        "decision_ns":decision_ns,"encode_ns":encode_ns,
                        "oracle_trial_ns":trial_ns,"oracle_trial_count":trial_count,
                        "pack_ns":pack_ns,"verify_ns":verify_ns,
                        "sha256":hashlib.sha256(blob).hexdigest(),
                        "codec_counts":dict(Counter(c for c,p in chosen.values())),
                        "verified":len(docs),"corruption_controls":1}
        if arms["oracle"]["archive_bytes"]>min(a["archive_bytes"] for a in arms.values()):
            raise ValueError("oracle dominance violation")
        folds.append({"evaluation_family":family,"fit_families":sorted(set(sources)-{family}),
                      "fit_documents":len(train),"evaluation_documents":len(test),
                      "configurations":configs,"fit_ns":fit_ns,
                      "fit_label_codec_trials":len(train)*len(NAMES),
                      "fit_label_codec_ns":sum(sum(r["codec_ns"].values()) for r in train),
                      "fit_feature_ns":sum(r["feature_ns"] for r in train),
                      "model":model,"fixed_fit_codec":fixed,"arms":arms})
    return {"scope":"source-only exact archive; exposed family-disjoint development, no confirmation or device I/O; single sequential timing screen, no significance claim",
            "input_manifests":{f:c.summary() for f,c in corpora.items()},
            "cross_family_duplicate_digests":sum(v>1 for v in counts.values()),
            "unique_source_documents":sum(len(d) for d in sources.values()),
            "label_codec_trials":sum(len(d) for d in sources.values())*len(NAMES),
            "rows":rows,"folds":folds}

def selftest():
    rows=[{"features":(i,0,0,0),"sizes":{n:(1 if n==("zstd3" if i<16 else "zstd19") else 100) for n in NAMES}} for i in range(32)]
    m,_=fit(rows)
    assert predict(m,(0,0,0,0))=="zstd3"
    assert predict(m,(31,0,0,0))=="zstd19"
    assert predict(json.loads(serialize(m)),(31,0,0,0))=="zstd19"
    assert best(rows) in ("zstd3","zstd19")
    print("selector synthetic split control passed")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,default=Path("evidence/selector/results.json"))
    p.add_argument("--selftest",action="store_true")
    a=p.parse_args()
    selftest()
    if a.selftest:
        return
    corpora=load_families(hotpot_questions=80,musique_questions=60,
                         scifact_queries=100,scifact_documents=1500,
                         include_splits=("fit","dev"))
    result=run(corpora,128)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    for fold in result["folds"]:
        print(fold["evaluation_family"],{n:x["total_bytes"] for n,x in fold["arms"].items()})
if __name__=="__main__":
    main()
