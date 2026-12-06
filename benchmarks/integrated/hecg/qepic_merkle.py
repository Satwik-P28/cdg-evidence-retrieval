"""Domain-separated SHA-256 record proofs for pinned historical snapshots.

The external trusted commitment binds an exact snapshot receipt and the
ordered tree. It is NOT a signature, proof of publisher identity, or
evidence of truth. Proofs authenticate canonical record bytes, not source
whitespace. The proof index is an optional, fully charged auxiliary file.
"""
import hashlib
import json
import random
import statistics
import struct
import time
import zlib

HASH_SIZE=32


def canon(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),
                      ensure_ascii=False,allow_nan=False).encode()


def h(raw):
    return hashlib.sha256(raw).digest()


def leaf(i,raw):
    return h(b"\x00"+struct.pack(">Q",i)+raw)


def pad(i):
    return h(b"\x02"+struct.pack(">Q",i))


def node(left,right):
    return h(b"\x01"+left+right)


def commitment(receipt,root):
    return h(b"\x03"+h(canon(receipt))+root)


def width(count):
    if type(count) is not int or not 1<=count<=1_000_000:
        raise ValueError("invalid record count")
    return 1<<(count-1).bit_length()


def build_tree(records):
    n=len(records);w=width(n)
    layer=tuple(leaf(i,raw) if i<n else pad(i) for i,raw in
                enumerate(list(records)+[None]*(w-n)))
    levels=[layer]
    while len(layer)>1:
        layer=tuple(node(layer[i],layer[i+1]) for i in range(0,len(layer),2))
        levels.append(layer)
    return tuple(levels)


def prove(levels,count,ordinal):
    if type(ordinal) is not int or not 0<=ordinal<count:
        raise ValueError("record ordinal out of range")
    if len(levels)!=width(count).bit_length():
        raise ValueError("tree depth mismatch")
    out=[]
    i=ordinal
    for layer in levels[:-1]:
        out.append(layer[i^1])
        i//=2
    return b"".join(out)


def verify(receipt,ordinal,raw,proof,trusted):
    n=receipt["count"];w=width(n)
    if type(ordinal) is not int or not 0<=ordinal<n:
        raise ValueError("record ordinal out of range")
    if type(raw) is not bytes or type(proof) is not bytes or type(trusted) is not bytes:
        raise ValueError("invalid proof input type")
    if len(trusted)!=HASH_SIZE or len(proof)!=HASH_SIZE*(w.bit_length()-1):
        raise ValueError("invalid proof length")
    digest=leaf(ordinal,raw)
    i=ordinal
    for pos in range(0,len(proof),HASH_SIZE):
        sibling=proof[pos:pos+HASH_SIZE]
        digest=node(sibling,digest) if i&1 else node(digest,sibling)
        i//=2
    if commitment(receipt,digest)!=trusted:
        raise ValueError("record proof did not match trusted commitment")
    return True


def serialize(trees,receipts):
    """Store complete levels; charge every byte, including compressed header."""
    header=canon(receipts)
    out=bytearray(b"QMP1"+struct.pack(">I",len(header))+header)
    for levels,receipt in zip(trees,receipts,strict=True):
        if len(levels)!=width(receipt["count"]).bit_length():
            raise ValueError("invalid tree depth")
        for layer in levels:
            for digest in layer:
                if len(digest)!=HASH_SIZE:
                    raise ValueError("invalid node")
                out+=digest
    return zlib.compress(bytes(out),9)


def deserialize(blob,expected_receipts,trusted):
    """Reopen index with exact external receipt/commitment checks."""
    decoder=zlib.decompressobj()
    expected_bytes=8+len(canon(expected_receipts))+sum(
        (2*width(r["count"])-1)*HASH_SIZE for r in expected_receipts)
    raw=decoder.decompress(blob,expected_bytes+1)
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw)!=expected_bytes or raw[:4]!=b"QMP1"):
        raise ValueError("invalid proof index")
    n=struct.unpack_from(">I",raw,4)[0]
    if raw[8:8+n]!=canon(expected_receipts):
        raise ValueError("proof index receipt mismatch")
    pos=8+n;trees=[]
    for receipt,root in zip(expected_receipts,trusted,strict=True):
        layers=[];w=width(receipt["count"])
        while w:
            layer=tuple(raw[pos+i*HASH_SIZE:pos+(i+1)*HASH_SIZE] for i in range(w))
            pos+=w*HASH_SIZE
            if layers and layer!=tuple(node(layers[-1][i],layers[-1][i+1])
                                       for i in range(0,len(layers[-1]),2)):
                raise ValueError("internal Merkle index inconsistency")
            layers.append(layer)
            w//=2
        if commitment(receipt,layers[-1][0])!=root:
            raise ValueError("proof index commitment mismatch")
        trees.append(tuple(layers))
    if pos!=len(raw):
        raise ValueError("trailing proof index data")
    return trees


def reject(call):
    try:
        call()
    except (ValueError,zlib.error):
        return
    raise ValueError("tampered proof accepted")


def controls():
    rng=random.Random(621214)
    checked=0
    for _ in range(300):
        n=rng.randrange(1,65)
        records=[rng.randbytes(rng.randrange(1,100)) for _ in range(n)]
        receipt={"count":n,"revision":str(checked)}
        tree=build_tree(records)
        trusted=commitment(receipt,tree[-1][0])
        index=serialize([tree],[receipt])
        if deserialize(index,[receipt],[trusted])!=[tree]:
            raise ValueError("index round-trip mismatch")
        for i,raw in enumerate(records):
            proof=prove(tree,n,i)
            verify(receipt,i,raw,proof,trusted)
            reject(lambda:verify(receipt,i,raw+b"x",proof,trusted))
            reject(lambda:verify(dict(receipt,revision="other"),i,raw,proof,trusted))
            reject(lambda:verify(receipt,i,raw,proof+b"x",trusted))
            if len(proof):
                bad=bytes([proof[0]^1])+proof[1:]
                reject(lambda:verify(receipt,i,raw,bad,trusted))
            if n>1:
                reject(lambda:verify(receipt,(i+1)%n,raw,proof,trusted))
            checked+=1
    return checked


def proof_probe(snapshots,receipts):
    synthetic=controls()
    records=[[canon(row) for row in data["vulnerabilities"]] for data in snapshots]
    trees=[];roots=[]
    start=time.perf_counter_ns()
    for rows,receipt in zip(records,receipts,strict=True):
        if len(rows)!=receipt["count"]:
            raise ValueError("receipt count mismatch")
        tree=build_tree(rows)
        trees.append(tree);roots.append(commitment(receipt,tree[-1][0]))
    index=serialize(trees,receipts)
    build_ns=time.perf_counter_ns()-start
    start=time.perf_counter_ns()
    reopened=deserialize(index,receipts,roots)
    open_ns=time.perf_counter_ns()-start
    if reopened!=trees:
        raise ValueError("reopened proof tree mismatch")
    # Each receipt is treated as an externally trusted input for the experiment.
    # Additional 32-byte commitments are charged, even though their eventual
    # signature/checkpoint envelope is not yet implemented.
    checked=0;times=[];sizes=[];tamper=0
    for i,(rows,receipt,tree,trusted) in enumerate(zip(records,receipts,reopened,roots,strict=True)):
        for j,raw in enumerate(rows):
            start=time.perf_counter_ns()
            proof=prove(tree,len(rows),j)
            generated=time.perf_counter_ns()-start
            start=time.perf_counter_ns()
            verify(receipt,j,raw,proof,trusted)
            verified=time.perf_counter_ns()-start
            times.append((generated,verified));sizes.append(len(proof));checked+=1
            if j%101==0:
                reject(lambda:verify(receipt,j,raw+b"x",proof,trusted))
                reject(lambda:verify(receipt,j,raw,proof,roots[(i+1)%len(roots)]))
                tamper+=2
    bad=bytearray(index);bad[len(bad)//2]^=1
    reject(lambda:deserialize(bytes(bad),receipts,roots));tamper+=1
    return {"scope":"ordered canonical record membership under externally trusted SHA-256 snapshot commitments; no signature or truth guarantee",
            "synthetic_records_checked":synthetic,"historical_records_checked":checked,
            "tamper_rejections":tamper,"proof_bytes_min":min(sizes),"proof_bytes_max":max(sizes),
            "proof_index_bytes":len(index),"external_commitments_bytes":32*len(roots),
            "total_additional_bytes":len(index)+32*len(roots),"index_sha256":h(index).hex(),
            "snapshot_commitments":[r.hex() for r in roots],
            "build_ns":build_ns,"reopen_ns":open_ns,
            "median_proof_generation_ns":statistics.median(t[0] for t in times),
            "median_proof_verification_ns":statistics.median(t[1] for t in times)}
