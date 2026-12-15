"""Matched R129 archive CDC development adapter.

One standalone process, frozen R129 archive/index/oracle, existing R114 gear
partition and Zstd settings. Adds a chunk table only to the CDC arm.
Synthetic cohorts only; no frozen data, no general performance claim.
"""
import argparse
import hashlib
import json
import math
import random
import resource
import sqlite3
import sys
import tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"round-129"))
import independent_archive as r129
import versioned_evidence as ve
from revision_bench import C,D,partition
from independent_archive import choose,generation,sha,SEED,chain,die
POLICIES=("snapshot","bounded_anchor","cdc1024")
ORIGINAL_RECOVER=ve.recover
ORIGINAL_SETUP=r129.integrated_setup
ORIGINAL_COMPACT=r129.compact
SEED_FIXTURE=1292027
CUTS=(6,18,36,48)

def has_chunks(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks'").fetchone() is not None

def setup(path,ext,manifest):
    db=ORIGINAL_SETUP(path,ext,manifest)
    if path.stem=="cdc1024":
        db.execute("""CREATE TABLE chunks(digest BLOB PRIMARY KEY CHECK(length(digest)=32),
             n INTEGER NOT NULL CHECK(n BETWEEN 1 AND 4096),payload BLOB NOT NULL) WITHOUT ROWID""")
        db.commit()
    return db

def recover(db,article,i,expected=None):
    if not has_chunks(db):
        return ORIGINAL_RECOVER(db,article,i,expected)
    row=db.execute("SELECT n,digest,depth,parent_ord,payload FROM versions WHERE article=? AND ord=?",(article,i)).fetchone()
    if row is None:
        raise ValueError("missing revision")
    n,digest,depth,parent,manifest=row
    if depth!=0 or parent is not None or expected not in (None,0) or len(manifest)%32:
        raise ValueError("invalid chunk manifest")
    if len(manifest)//32>n or (n==0)!=(len(manifest)==0):
        raise ValueError("invalid chunk count")
    activated=len(manifest)
    decoded=0
    cache={}
    parts=[]
    total=0
    for j in range(0,len(manifest),32):
        key=manifest[j:j+32]
        if key not in cache:
            row=db.execute("SELECT n,payload FROM chunks WHERE digest=?",(key,)).fetchone()
            if row is None:
                raise ValueError("missing chunk")
            length,payload=row
            if not 1<=length<=4096:
                raise ValueError("invalid chunk length")
            body=D.decompress(payload,max_output_size=length)
            if len(body)!=length or sha(body)!=key:
                raise ValueError("corrupt chunk")
            cache[key]=body
            activated+=len(payload)
            decoded+=len(body)
        body=cache[key]
        total+=len(body)
        if total>n:
            raise ValueError("manifest exceeds requested source")
        parts.append(body)
    raw=b"".join(parts)
    if len(raw)!=n or sha(raw)!=digest:
        raise ValueError("source digest mismatch")
    return raw,activated,decoded,0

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
        if policy=="cdc1024":
            keys=[]
            for part in partition(raw,"cdc1024"):
                key=sha(part)
                keys.append(key)
                # Charge compression work only for absent chunks; transaction
                # includes chunk rows, manifest and all ordinary archive rows.
                if db.execute("SELECT 1 FROM chunks WHERE digest=?",(key,)).fetchone() is None:
                    db.execute("INSERT INTO chunks VALUES(?,?,?)",(key,len(part),C.compress(part)))
            parent,depth,payload=None,0,b"".join(keys)
        else:
            parent,depth,payload=choose(raw,i,history,policy)
        digest=sha(raw)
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


def compact(db,path):
    stats=ORIGINAL_COMPACT(db,path)
    stats["version_payload_bytes"]=stats["payload_bytes"]
    stats["chunk_payload_bytes"]=0
    stats["chunk_count"]=0
    if has_chunks(db):
        count,size=db.execute("SELECT count(*),coalesce(sum(length(payload)),0) FROM chunks").fetchone()
        stats["chunk_count"]=count
        stats["chunk_payload_bytes"]=size
        stats["payload_bytes"]+=size
    return stats

def strict_verify(got,expected):
    if any(not math.isfinite(s) for rows in (got,expected) for _,s in rows):
        raise AssertionError("nonfinite score")
    if [g for g,_ in got]!=[g for g,_ in expected]:
        raise AssertionError("ordered rank mismatch")
    error=max((abs(s-t) for (_,s),(_,t) in zip(got,expected)),default=0.0)
    if error>1e-11:
        raise AssertionError("score mismatch")
    return error

def fixture(family):
    rng=random.Random(SEED_FIXTURE+(family=="distinct"))
    vocab=["token"+str(i) for i in range(400)]
    paths=["fixture-"+str(i) for i in range(6)]
    shared=["common","historical","evidence"]+[rng.choice(vocab) for _ in range(900)]
    initial=[]
    for j in range(6):
        core=list(shared) if family=="shared" else ["common","historical","evidence"]+[rng.choice(vocab) for _ in range(900)]
        initial.append(core+["suffix"+str(j)]*8)
    versions=[list(x) for x in initial]
    events=[]; origins=[]
    for i in range(8):
        for j,a in enumerate(paths):
            words=list(versions[j])
            if i:
                if j==1 and i==3: words=words[:3]
                elif j==1 and i==4: words=list(initial[j])
                elif j==2 and i==5: words=[]
                elif j==2 and i==6: words=list(initial[j])
                elif j==4 and i==4: words=list(versions[0])
                elif words:
                    for _ in range(1+j):
                        words[rng.randrange(len(words))]=rng.choice(vocab)
                versions[j]=words
            raw=" ".join(words).encode()
            commit,ts,blob=r129.fixture_origin(raw,"synthetic-"+family+"-"+str(i))
            g=len(events)+1
            events.append((a,i,raw))
            origins.append(dict(g=g,path=a,ordinal=i,commit=commit,committer_unix=ts,blob_sha1=blob,source_sha256=sha(raw).hex(),bytes=len(raw)))
    manifest=dict(kind="synthetic-development",family=family,seed=SEED_FIXTURE,
        retained_paths=paths,changed_paths=sum(len({raw for a,i,raw in events if a==p})>1 for p in paths),
        cutoffs=list(CUTS),origins=origins)
    return events,manifest

def mutation_controls(ext):
    # Actual persisted source reader controls, independently of rank results.
    with tempfile.TemporaryDirectory() as tmp:
        db=setup(Path(tmp)/"cdc1024.sqlite",ext,{"fixture":True})
        data=(b"ab cd ef gh "*500)+b"tail"
        for i,body in enumerate((data,data,b"")):
            append_policy(db,"fixture",body,r129.fixture_origin(body,str(i)),"cdc1024")
        assert recover(db,"fixture",0)[0]==data
        assert recover(db,"fixture",1)[0]==data
        assert recover(db,"fixture",2)[0]==b""
        payload=db.execute("SELECT payload FROM versions WHERE article='fixture' AND ord=0").fetchone()[0]
        key=payload[:32]
        tests=(
            ("missing chunk","DELETE FROM chunks WHERE digest=?",(key,)),
            ("corrupt chunk","UPDATE chunks SET payload=? WHERE digest=?",(b"bad",key)),
            ("malformed manifest","UPDATE versions SET payload=? WHERE article='fixture' AND ord=0",(payload+b"x",)),
            ("wrong manifest","UPDATE versions SET payload=? WHERE article='fixture' AND ord=0",(b"\0"*32+payload[32:],)),
            ("wrong source digest","UPDATE versions SET digest=? WHERE article='fixture' AND ord=0",(b"\0"*32,)),
        )
        checked=[]
        for name,sql,args in tests:
            db.execute("SAVEPOINT mutation")
            try:
                db.execute(sql,args)
                try: recover(db,"fixture",0)
                except (ValueError, __import__("zstandard").ZstdError): checked.append(name)
                else: raise AssertionError("mutation accepted: "+name)
            finally:
                db.execute("ROLLBACK TO mutation")
                db.execute("RELEASE mutation")
        assert recover(db,"fixture",0)[0]==data
        db.close()
    return checked

def run(ext):
    old=r129.POLICIES,r129.append_policy,r129.integrated_setup,r129.compact,r129.verify,ve.recover
    results={}
    try:
        r129.POLICIES,r129.append_policy,r129.integrated_setup,r129.compact,r129.verify,ve.recover=POLICIES,append_policy,setup,compact,strict_verify,recover
        controls=mutation_controls(ext)
        for family in ("shared","distinct"):
            events,manifest=fixture(family)
            with tempfile.TemporaryDirectory() as tmp:
                result=r129.experiment(Path(tmp),events,manifest,ext,repeats=1)
            for policy,s in result["policies"].items():
                if s["source_reads"]!=len(events) or s["receipt_checks"]!=len(CUTS)*result["queries_per_cutoff"]:
                    raise AssertionError("incomplete result")
                s["complete_with_external_receipts_bytes"]=s["sqlite_bytes"]+s["external_receipt_bytes"]
                if policy=="cdc1024" and not s["chunk_count"]:
                    raise AssertionError("CDC not exercised")
            results[family]=dict(dataset_sha256=sha(r129.canonical(manifest)).hex(),manifest=manifest,result=result)
    finally:
        r129.POLICIES,r129.append_policy,r129.integrated_setup,r129.compact,r129.verify,ve.recover=old
    return dict(protocol="matched-cdc-development-v1",families=results,mutations_rejected=controls,
        process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        limits=["synthetic development only, two correlated generated cohorts, not independent corpus",
        "same R129 positional FTS5, ledger, provenance schema, receipts and source codec; CDC adds chunk table and manifest",
        "logical activated bytes include chunk keys; decoded bytes count each unique chunk once per source read, output assembly work not separately timed",
        "common dispatch checks table presence for each read, single warm timing pass, no latency promotion",
        "complete DB charges all chunk metadata; external receipts separately charged, no actual disk IO",
        "no deletion, rename, cross-process crash audit, Git pack comparison or novel codec claim"])

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--extension",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=run(a.extension.resolve())
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({k:{"dataset_sha256":v["dataset_sha256"],"result":v["result"]} for k,v in result["families"].items()},sort_keys=True,allow_nan=False))
