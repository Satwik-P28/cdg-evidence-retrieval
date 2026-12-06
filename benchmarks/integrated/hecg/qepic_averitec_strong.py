"""AVeriTeC exposed-development follow-up, stronger lexical baselines.

Gold annotated QA evidence, not end-to-end retrieval. Fit verdict models
on original train subset, fit correctness models on a disjoint subset,
choose acceptance thresholds on another disjoint subset. Development is
already exposed from the earlier experiment, not a blind holdout.
"""
import argparse
import collections
import json
import math
from pathlib import Path

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from qepic_averitec import acquire,claim_key,digest,qa_items,words,LABELS,GRID

MODES=("claim","all_qa","host_capped")
CONF=("host_raw","host_text_calibrated","host_provenance_calibrated")
TARGETS=(0.10,0.20,0.30)
MIN_ACCEPTED=20


def grams(tokens,prefix):
    out=collections.Counter()
    for n in (1,2):
        out.update(prefix+" ".join(tokens[i:i+n]) for i in range(len(tokens)-n+1))
    return out


def features(row,mode,drop=None):
    claim=words(row["claim"])
    result=grams(claim,"c:")
    if mode=="claim":
        return result
    items=[(h,t) for h,t in qa_items(row) if drop is None or h!=drop]
    if mode=="all_qa":
        for _,t in items:result.update(grams(t,"q:"))
    else:
        groups=collections.defaultdict(set)
        for h,t in items:groups[h].update(grams(t,"q:"))
        for tokens in groups.values():result.update(tokens)
    return result


def model(rows,mode):
    # Vocabulary and IDF are learned solely on the verdict fit split.
    pipe=make_pipeline(DictVectorizer(sparse=True),
                       TfidfTransformer(sublinear_tf=True),
                       LogisticRegression(C=4.0,max_iter=1000,random_state=621260))
    pipe.fit([features(r,mode) for r in rows],[r["label"] for r in rows])
    return pipe


def predict(rows,models):
    probs={m:models[m].predict_proba([features(r,m) for r in rows]) for m in MODES}
    classes=list(models["host_capped"].classes_)
    if any(list(models[m].classes_)!=classes for m in MODES):
        raise ValueError("class ordering mismatch")
    result=[]
    for i,r in enumerate(rows):
        items=qa_items(r);hosts=sorted({h for h,_ in items if h})
        p=probs["host_capped"][i];idx=int(np.argmax(p));winner=classes[idx]
        sorted_p=sorted(p,reverse=True)
        # Text-only calibration controls for confidence, margin, entropy,
        # input size and agreement among lexical predictors.
        common=[float(p[idx]),float(sorted_p[0]-sorted_p[1]),
                float(-sum(x*math.log(max(x,1e-15)) for x in p)),
                math.log1p(len(words(r["claim"]))),
                math.log1p(sum(len(t) for _,t in items)),
                float(np.argmax(probs["all_qa"][i])==idx),
                float(np.argmax(probs["claim"][i])==idx)]
        if hosts:
            ablated=models["host_capped"].predict_proba(
                [features(r,"host_capped",h) for h in hosts])
            stability=float(np.mean(np.argmax(ablated,axis=1)==idx))
            loss=float(max(0,p[idx]-min(ablated[:,idx])))
        else:stability=0.0;loss=0.0
        by_host=collections.Counter(h for h,t in items if h)
        diversity=1/sum((n/sum(by_host.values()))**2 for n in by_host.values()) if by_host else 0
        provenance=[math.log1p(len(hosts)),math.log1p(len({t for _,t in items})),
                    math.log1p(diversity),stability,loss,
                    sum(not h for h,_ in items)/max(1,len(items))]
        result.append({"key":digest(claim_key(r).encode()),"label":r["label"],
                       "probabilities":{m:[float(x) for x in probs[m][i]] for m in MODES},
                       "winner":winner,"correct":winner==r["label"],
                       "text":common,"provenance":common+provenance,
                       "scores":{"host_raw":float(p[idx])}})
    return result,classes


def train_conf(rows,field):
    y=[int(r["correct"]) for r in rows]
    if len(set(y))<2:raise ValueError("degenerate correctness calibration")
    model=make_pipeline(StandardScaler(),LogisticRegression(C=1.0,max_iter=1000,random_state=621261))
    return model.fit([r[field] for r in rows],y)


def apply_conf(rows,models):
    for name,(field,model) in models.items():
        values=model.predict_proba([r[field] for r in rows])[:,1]
        for r,p in zip(rows,values,strict=True):r["scores"][name]=float(p)


def metrics(rows,method,t):
    accepted=[r for r in rows if r["scores"][method]>=t]
    wrong=sum(not r["correct"] for r in accepted)
    return {"threshold":t,"accepted":len(accepted),"wrong":wrong,
            "coverage":len(accepted)/len(rows),"risk":wrong/len(accepted) if accepted else None}


def select(rows,method,target):
    candidates=[metrics(rows,method,t) for t in GRID]
    valid=[v for v in candidates if v["accepted"]>=MIN_ACCEPTED and v["risk"]<=target]
    return max(valid,key=lambda v:(v["accepted"],v["threshold"]))["threshold"] if valid else 1.1


def curve(rows,method):
    ordered=sorted(rows,key=lambda r:(-r["scores"][method],r["key"]))
    errors=np.cumsum([not r["correct"] for r in ordered])
    n=len(ordered)
    return {"aurc":float(np.mean(errors/np.arange(1,n+1))),
            "matched":[{"coverage":k/n,"accepted":k,"risk":float(errors[k-1]/k)}
                       for k in sorted({max(1,int(n*c)) for c in (.1,.2,.3,.5,.7,.9,1.)})],
            "brier":float(np.mean([(r["scores"][method]-int(r["correct"]))**2 for r in rows]))}


def controls():
    row={"claim":"a claim","label":"Supported","justification":"excluded",
         "questions":[{"question":"Q","answers":[{"answer":"X","source_url":"https://a.example/x"},
                                                 {"answer":"X","source_url":"https://a.example/y"}]}]}
    assert features(row,"all_qa")["q:x"]==2
    assert features(row,"host_capped")["q:x"]==1
    assert features(row,"host_capped","a.example")==features(row,"claim")
    assert features(dict(row,label="Refuted",justification="different"),"host_capped")==features(row,"host_capped")
    assert "q:excluded" not in features(row,"all_qa")
    return 5


def run(cache):
    checks=controls()
    train,tp=acquire(cache,"train");dev,dp=acquire(cache,"dev")
    keys={claim_key(r) for r in train}
    overlap=sum(claim_key(r) in keys for r in dev)
    dev=[r for r in dev if claim_key(r) not in keys]
    fit=[];conf=[];select_rows=[]
    for r in train:
        # Preserve the previous 80% verdict fit split. Divide its former
        # calibration set into independent correctness fit and selection.
        k=claim_key(r)
        if int(digest(("qepic-averitec-v1:"+k).encode())[:8],16)%5:
            fit.append(r)
        elif int(digest(("qepic-confidence-v2:"+k).encode())[:8],16)%2:
            conf.append(r)
        else:select_rows.append(r)
    splits=[{claim_key(r) for r in x} for x in (fit,conf,select_rows,dev)]
    if any(a&b for i,a in enumerate(splits) for b in splits[:i]):
        raise ValueError("split overlap")
    models={m:model(fit,m) for m in MODES}
    c,classes=predict(conf,models);s,_=predict(select_rows,models);d,_=predict(dev,models)
    calibrators={name:(field,train_conf(c,field)) for name,field in
                 (("host_text_calibrated","text"),("host_provenance_calibrated","provenance"))}
    apply_conf(s,calibrators);apply_conf(d,calibrators)
    y=[r["label"] for r in d]
    majority=collections.Counter(r["label"] for r in fit).most_common(1)[0][0]
    verdict={"majority":{"accuracy":accuracy_score(y,[majority]*len(y)),
                         "macro_f1":f1_score(y,[majority]*len(y),labels=classes,average="macro",zero_division=0)}}
    for m in MODES:
        p=np.array([r["probabilities"][m] for r in d]);pred=[classes[i] for i in np.argmax(p,axis=1)]
        verdict[m]={"accuracy":accuracy_score(y,pred),
                    "macro_f1":f1_score(y,pred,labels=classes,average="macro",zero_division=0),
                    "log_loss":log_loss(y,p,labels=classes)}
    confidence={}
    for m in CONF:
        selection={}
        for target in TARGETS:
            t=select(s,m,target)
            selection[str(target)]={"selection":metrics(s,m,t),"development":metrics(d,m,t)}
        confidence[m]=dict(curve(d,m),selected=selection)
    return {"scope":"exposed AVeriTeC dev, oracle QA, lexical verdict and correctness prediction; no real CTI calibration guarantee",
            "pins":[tp,dp],"controls":checks,"sklearn_version":sklearn_version,
            "fit":len(fit),"confidence_fit":len(conf),"threshold_selection":len(select_rows),
            "development":len(dev),"excluded_overlap":overlap,"classes":classes,
            "verdict":verdict,"confidence":confidence,"per_claim":d}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    result=run(args.cache);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_AVERITEC_STRONG",json.dumps({k:v for k,v in result.items() if k!="per_claim"},sort_keys=True),flush=True)
