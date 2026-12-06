"""Sparse Merkle membership/nonmembership development benchmark.

A key determines its 256-bit path; empty subtrees use canonical default
hashes. Proof bitmap omits default siblings. This is an established
authenticated-dictionary technique, not a novel cryptographic primitive.
A signed root attests to the local reconstruction, not upstream truth.
"""
import argparse
import bisect
import json
import random
import statistics
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from cryptography.exceptions import InvalidSignature
from kev_history import PINS,load
from qepic_merkle import canon,h,build_tree,commitment,prove,verify
from qepic_mldsa import CONTEXT

DEPTH=256
EMPTY=[h(b"\x11")]


def branch(a,b):
    return h(b"\x12"+a+b)


for _ in range(DEPTH):
    EMPTY.append(branch(EMPTY[-1],EMPTY[-1]))


def path(key):
    if not isinstance(key,str) or not key or len(key.encode())>1024:
        raise ValueError("invalid dictionary key")
    return int.from_bytes(h(b"\x13"+key.encode()),"big")


def leaf(key,raw):
    if type(raw) is not bytes:
        raise ValueError("invalid record bytes")
    row=json.loads(raw)
    if not isinstance(row,dict) or row.get("cveID")!=key or canon(row)!=raw:
        raise ValueError("canonical key/value mismatch")
    return h(b"\x10"+h(key.encode())+h(raw))


def sparse_build(rows):
    bottom={}
    for key,raw in rows.items():
        i=path(key)
        if i in bottom:
            raise ValueError("key path collision")
        bottom[i]=leaf(key,raw)
    layers=[bottom]
    for level in range(DEPTH):
        current=layers[-1]
        parents={}
        for i in {x//2 for x in current}:
            parents[i]=branch(current.get(i*2,EMPTY[level]),
                              current.get(i*2+1,EMPTY[level]))
        layers.append(parents)
    return layers


def sparse_root(layers):
    return layers[-1].get(0,EMPTY[DEPTH])


def sparse_prove(layers,key):
    i=path(key);bitmap=0;parts=[]
    for level in range(DEPTH):
        value=layers[level].get(i^1,EMPTY[level])
        if value!=EMPTY[level]:
            bitmap|=1<<level
            parts.append(value)
        i//=2
    return bitmap.to_bytes(32,"little")+b"".join(parts)


def sparse_verify(key,raw,proof,root):
    if type(proof) is not bytes or len(proof)<32 or type(root) is not bytes or len(root)!=32:
        raise ValueError("invalid proof")
    i=path(key)
    value=EMPTY[0] if raw is None else leaf(key,raw)
    bitmap=int.from_bytes(proof[:32],"little")
    if len(proof)!=32+32*bitmap.bit_count():
        raise ValueError("invalid bitmap length")
    pos=32
    for level in range(DEPTH):
        if bitmap&(1<<level):
            sibling=proof[pos:pos+32];pos+=32
            if sibling==EMPTY[level]:
                raise ValueError("noncanonical explicit default")
        else:
            sibling=EMPTY[level]
        value=branch(sibling,value) if i&1 else branch(value,sibling)
        i//=2
    if value!=root:
        raise ValueError("dictionary root mismatch")
    return raw is not None


def sorted_build(rows,receipt):
    keys=sorted(rows)
    # Explicit signed ordering contract. A malicious signer could violate it;
    # the sparse verifier has no such ordering assumption.
    r={"schema":"qepic-sorted-record-dictionary-v1","source":receipt,"count":len(keys)}
    if not keys:
        raise ValueError("sorted baseline requires nonempty dictionary")
    tree=build_tree([rows[k] for k in keys])
    return keys,tree,r,commitment(r,tree[-1][0])


def sorted_prove(keys,tree,rows,key):
    i=bisect.bisect_left(keys,key)
    if i<len(keys) and keys[i]==key:
        indices=[i]
    else:
        indices=[j for j in (i-1,i) if 0<=j<len(keys)]
    return [(j,rows[keys[j]],prove(tree,len(keys),j)) for j in indices]


def sorted_verify(key,proof,receipt,root,present):
    if len(proof) not in (1,2):
        raise ValueError("invalid sorted witness count")
    found=[]
    for i,raw,auth in proof:
        row=json.loads(raw)
        if not isinstance(row,dict) or canon(row)!=raw or not isinstance(row.get("cveID"),str):
            raise ValueError("invalid sorted record")
        verify(receipt,i,raw,auth,root)
        found.append((i,row["cveID"]))
    if present:
        if len(found)!=1 or found[0][1]!=key:
            raise ValueError("membership mismatch")
    elif len(found)==2:
        if not (found[0][0]+1==found[1][0] and found[0][1]<key<found[1][1]):
            raise ValueError("nonadjacent or nonbracketing neighbors")
    else:
        i,k=found[0]
        if not ((i==0 and key<k) or (i==receipt["count"]-1 and key>k)):
            raise ValueError("invalid boundary witness")
    return present


def reject(fn):
    try:
        fn()
    except (InvalidSignature,ValueError):
        return
    raise ValueError("invalid proof accepted")


def synthetic_controls():
    rng=random.Random(621216)
    positive=negative=0
    for trial in range(128):
        keys=sorted({f"k{rng.randrange(1000):04d}" for _ in range(rng.randrange(1,40))})
        rows={k:canon({"cveID":k,"v":trial}) for k in keys}
        layers=sparse_build(rows);root=sparse_root(layers)
        sk,tree,sr,st=sorted_build(rows,{"trial":trial})
        absent=[f"k{j:04d}" for j in rng.sample(range(1000),12) if f"k{j:04d}" not in rows]
        for key in keys+["a","z"]+[f"missing-{trial}"]+absent:
            raw=rows.get(key)
            p=sparse_prove(layers,key)
            if sparse_verify(key,raw,p,root)!=(raw is not None):
                raise ValueError("sparse control mismatch")
            q=sorted_prove(sk,tree,rows,key)
            if sorted_verify(key,q,sr,st,raw is not None)!=(raw is not None):
                raise ValueError("sorted control mismatch")
            positive+=2
            reject(lambda:sparse_verify(key,raw,p+b"x",root))
            reject(lambda:sparse_verify(key,raw,p,bytes([root[0]^1])+root[1:]))
            if raw is None:
                reject(lambda:sparse_verify(key,canon({"cveID":key}),p,root))
                reject(lambda:sorted_verify(key,q,sr,st,True))
            else:
                reject(lambda:sparse_verify(key,None,p,root))
                reject(lambda:sorted_verify(key,q,sr,st,False))
            negative+=4
    # Empty sparse dictionary has a canonical proof with no explicit siblings.
    layers=sparse_build({})
    p=sparse_prove(layers,"empty")
    if p!=bytes(32) or sparse_verify("empty",None,p,sparse_root(layers)):
        raise ValueError("empty dictionary contract failed")
    return {"positive":positive,"negative":negative,"empty":1}


def run(cache):
    datasets=[];receipts=[]
    for pin in PINS:
        data,receipt=load(cache,pin)
        datasets.append({row["cveID"]:canon(row) for row in data["vulnerabilities"]})
        receipts.append(receipt)
    signer=MLDSA65PrivateKey.generate()
    public=signer.public_key()
    stats={m:{"membership":[],"nonmembership":[],"build_ns":[]}
           for m in ("sparse","sorted")}
    historical_absences=0;tamper=0
    union=set().union(*(set(d) for d in datasets))
    for i,(rows,receipt) in enumerate(zip(datasets,receipts,strict=True)):
        start=time.perf_counter_ns()
        layers=sparse_build(rows);root=sparse_root(layers)
        stats["sparse"]["build_ns"].append(time.perf_counter_ns()-start)
        start=time.perf_counter_ns()
        keys,tree,sr,sroot=sorted_build(rows,receipt)
        stats["sorted"]["build_ns"].append(time.perf_counter_ns()-start)
        # Signed binding between exact source version and both dictionary roots.
        message=canon({"schema":"qepic-dictionary-attestation-v1","receipt":receipt,
                       "sparse":root.hex(),"sorted":sroot.hex()})
        sig=signer.sign(message,context=CONTEXT)
        public.verify(sig,message,context=CONTEXT)
        reject(lambda:public.verify(sig,message+b"x",context=CONTEXT));tamper+=1
        future=sorted(union-set(rows))
        historical_absences+=len(future)
        queries=[(k,True) for k in keys]+[(k,False) for k in future]
        queries.extend((f"QEPIC-ABSENT-{i}-{j}",False) for j in range(128))
        for j,(key,present) in enumerate(queries):
            if (key in rows)!=present:
                raise ValueError("query truth mismatch")
            arms=("sparse","sorted") if j%2==0 else ("sorted","sparse")
            for arm in arms:
                start=time.perf_counter_ns()
                if arm=="sparse":
                    p=sparse_prove(layers,key)
                    payload=len(p)
                    extra=0
                else:
                    p=sorted_prove(keys,tree,rows,key)
                    payload=sum(len(auth) for _,_,auth in p)
                    # Wire estimate: 8-byte ordinal and 4-byte length per
                    # neighbor plus its canonical record. Common query,
                    # requested present-record bytes and signed receipt
                    # are excluded equally.
                    extra=sum(12+(0 if present else len(raw)) for _,raw,_ in p)
                gen=time.perf_counter_ns()-start
                start=time.perf_counter_ns()
                result=(sparse_verify(key,rows.get(key),p,root) if arm=="sparse"
                        else sorted_verify(key,p,sr,sroot,present))
                ver=time.perf_counter_ns()-start
                if result!=present:
                    raise ValueError("dictionary answer mismatch")
                stats[arm]["membership" if present else "nonmembership"].append(
                    (payload,extra,gen,ver))
                if j%101==0:
                    if arm=="sparse":
                        reject(lambda:sparse_verify(key,rows.get(key),p,bytes([root[0]^1])+root[1:]))
                    else:
                        reject(lambda:sorted_verify(key,p,sr,bytes([sroot[0]^1])+sroot[1:],present))
                    tamper+=1
        # Deliberately exclude in-memory index storage from the comparison;
        # report node counts so a later persisted implementation must charge it.
        stats["sparse"].setdefault("node_counts",[]).append(sum(map(len,layers)))
        stats["sorted"].setdefault("node_counts",[]).append(sum(map(len,tree)))
    result={}
    for arm,data in stats.items():
        result[arm]={"build_ns":data["build_ns"],"node_counts":data["node_counts"]}
        for kind in ("membership","nonmembership"):
            rows=data[kind]
            result[arm][kind]={"checks":len(rows),
                "median_hash_proof_bytes":statistics.median(r[0] for r in rows),
                "median_auxiliary_record_bytes":statistics.median(r[1] for r in rows),
                "median_total_proof_bytes":statistics.median(r[0]+r[1] for r in rows),
                "median_generation_ns":statistics.median(r[2] for r in rows),
                "median_verification_ns":statistics.median(r[3] for r in rows)}
    return {"scope":"local signed historical dictionaries; absence from a pinned catalog, not absence of exploitation",
            "historical_future_key_absences":historical_absences,"synthetic_absences":128*len(datasets),
            "tamper_controls":tamper,"synthetic_controls":synthetic_controls(),"arms":result,
            "storage_scope":"in-memory node counts only; no persisted archive comparison",
            "timing_scope":"warm signed-root session; includes proof generation and verification separately"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_NONMEMBERSHIP",json.dumps(result,sort_keys=True),flush=True)
