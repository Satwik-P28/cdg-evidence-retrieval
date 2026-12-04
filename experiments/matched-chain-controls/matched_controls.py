"""Development-only matched previous-revision baseline, reusing R129 schema and reader.
No historical fixtures or frozen confirmation data are accessed. Existing R115
Zstd dictionary codec and R129 experiment are reused; no production changes.
Synthetic Git-style origin identifiers are NOT real historical provenance.
"""
import argparse
import collections
import hashlib
import json
import math
import random
import resource
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"round-129"))
import independent_archive as r129
from independent_archive import choose,recover,generation,sha,SEED,chain,die
POLICIES=("snapshot","prev1","prev2","prev8","bounded_anchor")
SEED_FIXTURE=1292026
CUTS=(6,24,48,72)
LIMITS={"snapshot":0,"prev1":1,"prev2":2,"prev8":8,"bounded_anchor":1}

# R129 append_policy, with only a previous-parent load added for the new
# controls. Preserve the transactional source/index/ledger/origin path.
def append_policy(db,article,raw,origin,policy,fault=None):
    if policy not in POLICIES or db.in_transaction:raise ValueError("invalid writer")
    text=raw.decode("utf8",errors="strict")
    commit,ts,blob=origin
    if hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()!=blob:raise ValueError("origin blob mismatch")
    db.execute("BEGIN IMMEDIATE")
    try:
        prior=generation(db);g=prior+1
        if prior:
            prev_total,prev_hash=db.execute("SELECT total,prefix_sha FROM rank_ledger WHERE g=?",(prior,)).fetchone()
        else:prev_total,prev_hash=0,SEED
        rows=db.execute("SELECT ord,length(payload),depth FROM versions WHERE article=? ORDER BY ord",(article,)).fetchall()
        if any(i!=r[0] for i,r in enumerate(rows)):raise ValueError("ordinal")
        i=len(rows);history=[(b"",size,depth) for _,size,depth in rows]
        if policy=="bounded_anchor":
            # R115 only consults the last four literal anchors. Do not decode
            # unrelated history on either arm. Selection policy unchanged.
            for j in [j for j in range(i-1,-1,-1) if rows[j][2]==0][:4]:
                old,_,_,depth=recover(db,article,j,0);history[j]=(old,rows[j][1],depth)
        elif policy.startswith("prev") and i and rows[-1][2]<int(policy[4:]):
            old,_,_,depth=recover(db,article,i-1,rows[-1][2])
            history[-1]=(old,rows[-1][1],depth)
        parent,depth,payload=choose(raw,i,history,policy);digest=sha(raw)
        db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,?)",(article,i,len(raw),digest,depth,parent,payload));die("source",fault)
        db.execute("INSERT INTO revisions VALUES(?,?,?)",(g,article,i))
        db.execute("INSERT INTO origin VALUES(?,?,?,?)",(g,commit,ts,blob))
        db.execute("INSERT INTO docs(rowid,body) VALUES(?,?)",(g,text));die("index",fault)
        dl=db.execute("SELECT cdg_token_count(?)",(text,)).fetchone()[0];total=prev_total+dl
        db.execute("INSERT INTO rank_ledger VALUES(?,?,?,?)",(g,dl,total,chain(prev_hash,g,article,i,digest,dl,total)));die("ledger",fault)
        db.execute("INSERT INTO heads VALUES(?,?) ON CONFLICT(article) DO UPDATE SET ord=excluded.ord",(article,i))
        db.execute("UPDATE meta SET generation=? WHERE singleton=1",(g,));die("meta",fault)
        db.commit();die("commit",fault)
        return g,i
    except BaseException:
        db.rollback();raise


def strict_verify(got,expected):
    if any(not math.isfinite(s) for rows in (got,expected) for _,s in rows):
        raise AssertionError("nonfinite rank score")
    if [g for g,_ in got]!=[g for g,_ in expected]:
        raise AssertionError("ordered rank mismatch")
    error=max((abs(s-t) for (_,s),(_,t) in zip(got,expected)),default=0.0)
    if error>1e-11:
        raise AssertionError("rank score mismatch")
    return error

def fixture():
    rng=random.Random(SEED_FIXTURE)
    vocab=["token"+str(i) for i in range(240)]
    paths=["fixture-"+str(i) for i in range(6)]
    originals=[["common","historical","evidence"]+[rng.choice(vocab) for _ in range(600)] for _ in paths]
    versions=[list(x) for x in originals]
    events=[]; origins=[]
    for i in range(12):
        for j,a in enumerate(paths):
            words=versions[j]
            if i:
                if j==1 and i==5: words=words[:3]
                elif j==1 and i==6: words=list(originals[j])
                elif j==2 and i%4==0: words=list(originals[j])
                else:
                    words=list(words)
                    for _ in range(1+j):
                        words[rng.randrange(len(words))]=rng.choice(vocab)
                if j==3 and i==3: words+=["common","extra"]*300
                if j==4 and i==4: words=list(versions[0])
                versions[j]=words
            raw=" ".join(words).encode()
            commit,ts,blob=r129.fixture_origin(raw,"synthetic-"+str(i))
            g=len(events)+1
            events.append((a,i,raw))
            origins.append(dict(g=g,path=a,ordinal=i,commit=commit,committer_unix=ts,blob_sha1=blob,source_sha256=sha(raw).hex(),bytes=len(raw)))
    manifest=dict(kind="synthetic-development",fixture_seed=SEED_FIXTURE,
        retained_paths=paths,changed_paths=sum(events[j][2]!=events[j+6][2] for j in range(6)),
        cutoffs=list(CUTS),origins=origins,policy_names=list(POLICIES))
    # All six documents have appended revisions; don't conflate a byte-identical revision with no append.
    manifest["changed_paths"]=sum(len({raw for a,i,raw in events if a==p})>1 for p in paths)
    return events,manifest

def negative_controls():
    checked=0
    for x in (float("nan"),float("inf"),float("-inf")):
        for got,expected in (([(1,x)],[(1,0.0)]), ([(1,0.0)],[(1,x)])):
            try: strict_verify(got,expected)
            except AssertionError: checked+=1
            else: raise AssertionError("nonfinite control accepted")
    if strict_verify([(1,-1.0)],[(1,-1.0)])!=0:
        raise AssertionError("finite control")
    return checked

def run(ext):
    events,manifest=fixture()
    controls=negative_controls()
    # R129 experiment closes its own archive handles and independently builds
    # native active-snapshot references. Override only experiment-local
    # globals in this isolated process; restore them even on failure.
    old=r129.POLICIES,r129.append_policy,r129.verify
    try:
        r129.POLICIES,r129.append_policy,r129.verify=POLICIES,append_policy,strict_verify
        with tempfile.TemporaryDirectory() as tmp:
            result=r129.experiment(Path(tmp),events,manifest,ext,repeats=1)
    finally:
        r129.POLICIES,r129.append_policy,r129.verify=old
    for policy,stats in result["policies"].items():
        if stats["source_reads"]!=len(events) or stats["receipt_checks"]!=len(CUTS)*result["queries_per_cutoff"]:
            raise AssertionError("incomplete experiment")
        if max(stats["depth_counts"])>LIMITS[policy]:
            raise AssertionError("dependency cap violated")
        if policy.startswith("prev") and stats["depth_counts"].get(1,0)==0:
            raise AssertionError("previous-revision arm never encoded a delta")
    return dict(protocol="matched-chain-smoke-v1",dataset_sha256=sha(r129.canonical(manifest)).hex(),
        fixture=manifest,result=result,nonfinite_controls_rejected=controls,
        process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        limits=["synthetic development only; not independent corpus, Git provenance or holdout",
        "same R129 full positional FTS5, origin, active stats, receipt ledger and Zstd codec",
        "WAL allocated bytes, logical decode, warm timing, one process; peak RSS is process-wide, not per arm",
        "one timing pass; no inference, crash audit, external Git pack, CDC or source-family generalization",
        "historical R129 code and evidence untouched; nonfinite guard is experiment-local"])

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--extension",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=run(a.extension.resolve())
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="fixture"},sort_keys=True,allow_nan=False))
