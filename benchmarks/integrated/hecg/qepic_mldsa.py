"""ML-DSA-65 authentication comparison on the pinned KEV development corpus.

Benchmark-generated keys attest to our reconstruction, not CISA authorship,
independent timestamping, or factual truth. Uses cryptography's implementation
of FIPS 204; no custom signature primitive. A trusted external key is required.
Batch signatures cover a fixed finalized history, not an online append log.
"""
import argparse
import json
import statistics
import struct
import time
from pathlib import Path

import cryptography
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.mldsa import (
    MLDSA65PrivateKey, MLDSA65PublicKey,
)
from kev_history import PINS, load
from qepic_merkle import canon,h,build_tree,prove,verify,commitment,stable_build,stable_verify,STABLE_CAPACITY

CONTEXT=b"QEPIC-KEV-auth-v1"
SIG_SIZE=3309
PUB_SIZE=1952


def envelope(kind,receipt,slot=None,raw=None,root=None):
    return canon({"schema":"qepic-auth-v1","kind":kind,"receipt":receipt,
                  "slot":slot,"record_sha256":h(raw).hex() if raw is not None else None,
                  "commitment":root.hex() if root is not None else None})


def sign(key,message):
    start=time.perf_counter_ns()
    sig=key.sign(message,context=CONTEXT)
    elapsed=time.perf_counter_ns()-start
    if len(sig)!=SIG_SIZE:
        raise ValueError("unexpected signature size")
    return sig,elapsed


def check(key,sig,message):
    if len(sig)!=SIG_SIZE:
        raise ValueError("invalid signature length")
    start=time.perf_counter_ns()
    key.verify(sig,message,context=CONTEXT)
    return time.perf_counter_ns()-start


def reject(fn):
    try:
        fn()
    except (InvalidSignature,ValueError):
        return
    raise ValueError("tampered authentication accepted")


def pack_signatures(kind,pub,sigs):
    # Explicit wire header, public key, signature count, fixed-size signatures.
    # Receipts and Merkle indices are already charged in the history benchmark.
    tag=kind.encode()
    if len(pub)!=PUB_SIZE or any(len(s)!=SIG_SIZE for s in sigs):
        raise ValueError("invalid signature archive")
    return b"QPS1"+struct.pack(">BI",len(tag),len(sigs))+tag+pub+b"".join(sigs)


def unpack_signatures(blob,kind,trusted_pub,expected_count):
    tag=kind.encode()
    prefix=b"QPS1"+struct.pack(">BI",len(tag),expected_count)+tag
    if (not blob.startswith(prefix) or len(blob)!=len(prefix)+PUB_SIZE+expected_count*SIG_SIZE
            or blob[len(prefix):len(prefix)+PUB_SIZE]!=trusted_pub):
        raise ValueError("signature archive mismatch")
    start=len(prefix)+PUB_SIZE
    return [blob[i:i+SIG_SIZE] for i in range(start,len(blob),SIG_SIZE)]


def run(cache):
    snapshots=[];receipts=[]
    for pin in PINS:
        data,receipt=load(cache,pin)
        snapshots.append(data);receipts.append(receipt)
    trees,roots,_,mappings=stable_build(snapshots,receipts)
    private=MLDSA65PrivateKey.generate()
    public=private.public_key().public_bytes_raw()
    verifier=MLDSA65PublicKey.from_public_bytes(public)
    other=MLDSA65PrivateKey.generate().public_key()
    count=sum(r["count"] for r in receipts)
    total_records=0
    stats={}
    # Same historical record payloads across all arms; per-record signing
    # binds the full receipt, stable slot, and exact canonical record digest.
    # Signature timing excludes envelope construction and serialization.
    arms=("record","snapshot","batch")
    batch_receipt={"schema":"qepic-batch-v1","count":len(roots),
                   "first_revision":receipts[0]["revision"],
                   "last_revision":receipts[-1]["revision"]}
    batch_rows=[envelope("snapshot",r,root=root) for r,root in zip(receipts,roots,strict=True)]
    batch_tree=build_tree(batch_rows)
    batch_root=commitment(batch_receipt,batch_tree[-1][0])
    batch_message=envelope("batch",batch_receipt,root=batch_root)
    for arm in arms:
        messages=[]
        if arm=="record":
            for data,receipt,mapping in zip(snapshots,receipts,mappings,strict=True):
                messages.extend(envelope("record",receipt,slot=slot,raw=canon(row))
                                for row,slot in zip(data["vulnerabilities"],mapping,strict=True))
        elif arm=="snapshot":
            messages=batch_rows
        else:
            messages=[batch_message]
        signatures=[];sign_ns=[]
        for message in messages:
            sig,elapsed=sign(private,message)
            signatures.append(sig);sign_ns.append(elapsed)
        blob=pack_signatures(arm,public,signatures)
        reopened=unpack_signatures(blob,arm,public,len(messages))
        verify_ns=[check(verifier,sig,msg) for sig,msg in zip(reopened,messages,strict=True)]
        if reopened!=signatures:
            raise ValueError("signature serialization mismatch")
        negative=0
        for idx in sorted({0,len(messages)//2,len(messages)-1}):
            msg=messages[idx];sig=reopened[idx]
            reject(lambda:check(verifier,sig,msg+b"x"))
            reject(lambda:check(other,sig,msg))
            reject(lambda:check(verifier,bytes([sig[0]^1])+sig[1:],msg))
            reject(lambda:check(verifier,sig[:-1],msg))
            reject(lambda:verifier.verify(sig,msg,context=b"wrong-context"))
            negative+=5
        reject(lambda:unpack_signatures(blob,arm,other.public_bytes_raw(),len(messages)))
        negative+=1
        # Validate the complete membership chain for every record, using
        # signatures verified once for this fixed trusted session.
        checked=0;chain_times=[]
        if arm!="record":
            for i,(data,receipt,tree,mapping) in enumerate(zip(snapshots,receipts,trees,mappings,strict=True)):
                if arm=="batch":
                    p=prove(batch_tree,len(roots),i)
                    verify(batch_receipt,i,batch_rows[i],p,batch_root)
                for row,slot in zip(data["vulnerabilities"],mapping,strict=True):
                    raw=canon(row)
                    start=time.perf_counter_ns()
                    proof=prove(tree,STABLE_CAPACITY,slot)
                    stable_verify(receipt,row["cveID"],slot,raw,proof,roots[i])
                    chain_times.append(time.perf_counter_ns()-start)
                    checked+=1
            if checked!=count:
                raise ValueError("incomplete membership coverage")
        else:
            checked=len(messages)
        # Batch tree can be regenerated from the eight committed rows.
        # Charge its full leaf/internal hash state and batch receipt + root
        # conservatively, even though it is not required for persisted replay.
        batch_extra=(sum(len(layer)*32 for layer in batch_tree)+len(canon(batch_receipt))+32
                     if arm=="batch" else 0)
        stats[arm]={"signed_messages":len(messages),"records_authenticated":checked,
                    "signature_archive_bytes":len(blob),"batch_additional_bytes":batch_extra,
                    "total_signature_layer_bytes":len(blob)+batch_extra,
                    "median_sign_ns":statistics.median(sign_ns),
                    "median_signature_verify_ns":statistics.median(verify_ns),
                    "total_sign_ns":sum(sign_ns),"total_signature_verify_ns":sum(verify_ns),
                    "median_cached_membership_ns":statistics.median(chain_times) if chain_times else None,
                    "negative_controls":negative,"archive_sha256":h(blob).hex()}
        total_records+=checked
    # Explicitly reject snapshot substitution in the signed batch chain.
    reject(lambda:verify(batch_receipt,0,batch_rows[1],prove(batch_tree,len(roots),0),batch_root))
    return {"scope":"local experimental ML-DSA-65 attestation; externally pinned verification key; no CISA signature or independent timestamp",
            "cryptography_version":cryptography.__version__,"public_key_bytes":len(public),
            "signature_bytes":SIG_SIZE,"record_occurrences":count,"total_authenticated":total_records,
            "batch_snapshot_proof_bytes":len(prove(batch_tree,len(roots),0)),
            "arms":stats,"batch_substitution_rejections":1,
            "timing_scope":"signature operations only; cached membership excludes repeated signature verification; no independent cold-query comparison"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_MLDSA",json.dumps(result,sort_keys=True),flush=True)
