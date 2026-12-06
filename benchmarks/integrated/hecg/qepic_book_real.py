"""Real conflicting source reports: pinned Book-Author benchmark.

Cross-fit source reliability on gold-labeled books; evaluate strictly
normalized complete author-list equality, not semantic author resolution.
The grouping heuristic uses historical matching errors on training books,
not verified copying edges. No gold-derived candidate generation.
Five-fold descriptive evaluation; shared publishers preclude IID guarantees.
"""
import argparse
import collections
import csv
import hashlib
import io
import itertools
import json
import math
import re
import unicodedata
import urllib.request
from pathlib import Path

REV="c795fd3ffc34e29b4f4192e4dcf5c83ce53038e9"
PINS={
 "claims":("data/Books_CSV/claims/claim1.txt","24e6dc51b27ce17b61b373f0eb50eff0a0e9e7ba",3305040),
 "gold":("data/Books_CSV/truth/book_golden.csv","3f5b56b9dd17b33fa7547b5f93fe97c9f829b2bd",7234),
}
METHODS=("row_plurality","source_plurality","weighted_sources","error_group_weighted")
THRESHOLDS=(0.0,0.5,0.6,0.7,0.8,0.9,0.95)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def acquire(cache,kind):
    path,blob,n=PINS[kind]
    p=cache/(kind+".txt")
    if p.exists():raw=p.read_bytes()
    else:
        url=f"https://raw.githubusercontent.com/qcri/DAFNA-EA/{REV}/{path}"
        with urllib.request.urlopen(url,timeout=90) as f:raw=f.read(n+1)
    if len(raw)!=n or hashlib.sha1(b"blob "+str(n).encode()+b"\0"+raw).hexdigest()!=blob:
        raise ValueError("pinned source mismatch: "+kind)
    cache.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    return raw,{"path":path,"revision":REV,"git_blob":blob,"sha256":digest(raw),"bytes":n}


def parse(raw):
    for enc in ("utf-8-sig","cp1252"):
        try:return list(csv.reader(io.StringIO(raw.decode(enc)),skipinitialspace=True))
        except UnicodeDecodeError:continue
    raise ValueError("unknown encoding")


def norm(raw):
    # Author-order invariant, punctuation and token-order invariant within
    # a semicolon-separated name. Full names and initials NOT equated.
    x=unicodedata.normalize("NFKC",raw).casefold().strip()
    if x in ("","null","not available","n/a","unknown","none"):return ()
    names=[]
    for part in x.split(";"):
        tokens=re.findall(r"[^\W_]+",part,flags=re.UNICODE)
        if tokens:names.append(" ".join(sorted(tokens)))
    return tuple(sorted(set(names)))


def load(cache):
    a,ap=acquire(cache,"claims");g,gp=acquire(cache,"gold")
    rows=parse(a);gold={}
    for row in parse(g):
        if not row or not any(row):continue
        if len(row)!=3 or row[1]!="AuthorsNamesList":raise ValueError("bad gold row")
        k=row[0].strip();v=norm(row[2])
        if not v or k in gold:raise ValueError("empty or duplicate gold")
        gold[k]=v
    books=collections.defaultdict(list);skipped=collections.Counter();sources=set();ids=set()
    for row in rows[1:]:
        if not row or not any(row):continue
        if len(row)!=7:raise ValueError("unexpected claim field count")
        ident,_,book,prop,value,source,_=row
        if ident in ids:raise ValueError("duplicate claim id")
        ids.add(ident)
        if prop!="AuthorsNamesList":raise ValueError("unexpected property")
        source=source.strip().casefold();v=norm(value)
        if not source or not v:
            skipped["missing_value_or_source"]+=1;continue
        books[book.strip()].append((source,v));sources.add(source)
    return books,gold,{"pins":[ap,gp],"claim_rows":len(ids),"usable_rows":sum(map(len,books.values())),
                       "books":len(books),"sources":len(sources),"gold_books":len(gold),"skipped":dict(skipped)}


def collapse(rows):
    groups=collections.defaultdict(set)
    for s,v in rows:groups[s].add(v)
    # Ambiguous source reports abstain, rather than choosing one using truth.
    return {s:next(iter(v)) for s,v in groups.items() if len(v)==1}


def fit(books,gold,train):
    counts=collections.Counter();correct=collections.Counter()
    pairs=collections.Counter();shared=collections.Counter()
    for k in train:
        votes=collapse(books.get(k,[]));truth=gold[k]
        for s,v in votes.items():
            counts[s]+=1;correct[s]+=v==truth
        for a,b in itertools.combinations(sorted(votes),2):
            shared[a,b]+=1
            if votes[a]==votes[b] and votes[a]!=truth:pairs[a,b]+=1
    # Beta(2,2) shrinkage, descriptive weighting, not calibrated posterior.
    weights={s:(correct[s]+2)/(n+4) for s,n in counts.items()}
    # Fixed heuristic chosen before this benchmark is executed. Matching
    # incorrect lists on >=2 labeled objects is not proof of copying.
    edges=[(a,b) for (a,b),n in pairs.items() if n>=2 and n/shared[a,b]>=0.25]
    return weights,edges,{"training_books":len(train),"weighted_sources":len(weights),
                          "proxy_edges":len(edges)}


def score(rows,weights,edges):
    votes=collapse(rows);parent={s:s for s in votes}
    def root(s):
        while parent[s]!=s:
            parent[s]=parent[parent[s]];s=parent[s]
        return s
    for a,b in edges:
        if a in votes and b in votes:parent[root(a)]=root(b)
    scores={m:collections.defaultdict(float) for m in METHODS}
    for _,v in rows:scores["row_plurality"][v]+=1
    for s,v in votes.items():
        scores["source_plurality"][v]+=1
        scores["weighted_sources"][v]+=weights.get(s,0.5)
    groups=collections.defaultdict(list)
    for s in votes:groups[root(s)].append(s)
    for group in groups.values():
        # Conflicting groups abstain. Unanimous groups receive at most the
        # maximum reliability weight of a member, rather than sum of copies.
        values={votes[s] for s in group}
        if len(values)==1:
            scores["error_group_weighted"][next(iter(values))]+=max(weights.get(s,0.5) for s in group)
    result={}
    for m,sc in scores.items():
        ranked=sorted(sc.items(),key=lambda x:(-x[1],x[0]))
        if not ranked or (len(ranked)>1 and math.isclose(ranked[0][1],ranked[1][1],abs_tol=1e-12)):
            result[m]=(None,0.0)
        else:result[m]=(ranked[0][0],ranked[0][1]/sum(sc.values()))
    return result


def evaluate(books,gold):
    folds={k:int(digest(("qepic-book-v1:"+k).encode())[:8],16)%5 for k in gold}
    rows=[];fit_stats=[]
    for fold in range(5):
        train=sorted(k for k in gold if folds[k]!=fold)
        test=sorted(k for k in gold if folds[k]==fold)
        weights,edges,info=fit(books,gold,train);fit_stats.append(dict(info,fold=fold,test=len(test)))
        for k in test:
            reports=books.get(k,[])
            predictions=score(reports,weights,edges)
            rows.append({"book":k,"fold":fold,"reports":len(reports),
                         "truth_in_candidates":gold[k] in {v for _,v in reports},
                         "methods":{m:{"accepted":v is not None,"share":s,"correct":v==gold[k]}
                                    for m,(v,s) in predictions.items()}})
    if len(rows)!=len(gold):raise ValueError("evaluation coverage mismatch")
    metrics={}
    for m in METHODS:
        curve=[]
        for t in THRESHOLDS:
            accepted=[r for r in rows if r["methods"][m]["accepted"] and r["methods"][m]["share"]>=t]
            wrong=sum(not r["methods"][m]["correct"] for r in accepted)
            curve.append({"threshold":t,"accepted":len(accepted),"wrong":wrong,
                          "coverage":len(accepted)/len(rows),
                          "selective_error":wrong/len(accepted) if accepted else None})
        metrics[m]=curve
    return {"gold_evaluation_books":len(rows),"candidate_recall":sum(r["truth_in_candidates"] for r in rows)/len(rows),
            "folds":fit_stats,"curves":metrics,"per_book":rows}


def controls():
    assert norm("Smith, John; Doe, Jane") == norm("Jane Doe; John Smith")
    assert norm("John Smith") != norm("J. Smith")
    rows=[("a",("x",)),("a",("x",)),("b",("y",)),("c",("x",))]
    a=score(rows,{},[("a","c")])
    assert a["row_plurality"][0]==("x",) and a["source_plurality"][0]==("x",)
    assert a["error_group_weighted"][0] is None
    assert collapse([("a",("x",)),("a",("y",))])=={}
    assert norm("Not Available")==()
    return 6


def main():
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    n=controls();books,gold,meta=load(args.cache)
    result={"scope":"real bookstore source reports; strict normalized author-list equality; error-sharing proxy not annotated lineage; descriptive cross-fit evaluation",
            "dataset":meta,"controls":n,"evaluation":evaluate(books,gold)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_BOOK_REAL",json.dumps(dict(result,evaluation={k:v for k,v in result["evaluation"].items() if k!="per_book"}),sort_keys=True),flush=True)


if __name__=="__main__":main()
