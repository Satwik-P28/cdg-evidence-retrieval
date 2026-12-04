"""Rebuild posting equivalence classes from source sets, independently audit timings.
Does not independently remeasure performance or verify runtime memory."""
import argparse,hashlib,json,statistics
from collections import defaultdict
from pathlib import Path
from full_history_matched import load
def verify(c,r):
    assert c.provenance==r["source"] and len(c.revisions)==r["revisions"]
    sets=defaultdict(set)
    for i,x in enumerate(c.revisions):
        for t in set(x.tokens):sets[t].add(i)
    classes={frozenset(v) for v in sets.values()}
    assert (len(sets),len(classes))==(r["tokens"],r["classes"])
    assert r["pyroaring"]=="1.0.4" and r["mismatches"]==0 and r["corruption_rejections"]==6
    arms={"dense","quotient","roaring","quotient_roaring"}
    b=r["blocks_ns"];micro=r["micro_blocks_ns"]
    assert len(b)==len(micro)==5
    for block in b:
        assert set(block)==arms and all(len(v)==52 and all(type(x)is int and x>0 for x in v) for v in block.values())
    for block in micro:
        assert set(block)==arms and all(type(x)is int and x>0 for x in block.values())
    med={a:statistics.median(sum(x[a]) for x in b) for a in arms}
    assert med==r["median_full_ns"]
    d,q=r["sidecar_bytes"]["dense"],r["sidecar_bytes"]["quotient"]
    assert type(d)is int and type(q)is int and d>0 and q>0
    gate=q*100<=85*d and med["quotient_roaring"]*10<=11*med["dense"]
    assert gate==r["primary_gate"]
    # Compare source set classes against independent direct token-set intersections.
    vocab=sorted(sets);import random
    rng=random.Random(601);cases=0
    classmap={t:frozenset(v) for t,v in sets.items()}
    for _ in range(1000):
        q=[rng.choice(vocab) for _ in range(rng.randrange(1,9))]
        if rng.randrange(5)==0:q.append("cdg_unknown_7348")
        scope={i for i in range(len(c.revisions)) if rng.randrange(2)}
        wanted={i for i in scope if all(t in set(c.revisions[i].tokens) for t in q)}
        result=set(scope)
        for v in {classmap.get(t,frozenset()) for t in q}:result.intersection_update(v)
        assert result==wanted;cases+=1
    return {"status":"PASS","classes_reconstructed":len(classes),"token_sets_reconstructed":len(sets),"additional_source_intersection_cases":cases,"timing_rows":sum(len(v) for x in b for v in x.values()),"gate":gate,"limits":"Separate source-set implementation and arithmetic; not decoder/serialized-byte replication or independent timing."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=[0,3],required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.report.read_bytes();v=verify(load(a.root,a.group),json.loads(raw));v["report_sha256"]=hashlib.sha256(raw).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,sort_keys=True)+"\n");print(json.dumps(v,sort_keys=True))
