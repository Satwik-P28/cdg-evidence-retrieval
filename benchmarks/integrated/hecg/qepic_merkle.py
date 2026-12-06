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


# Exposed-development capacity selected for this catalog, not a held-out result.
STABLE_CAPACITY=2048
STABLE_MAX_SNAPSHOTS=64


def stable_commitment(receipt,root,capacity):
    return h(b"\x04"+struct.pack(">I",capacity)+h(canon(receipt))+root)


def stable_verify(receipt,key,slot,raw,proof,trusted,capacity=STABLE_CAPACITY):
    if capacity!=STABLE_CAPACITY or type(slot) is not int or not 0<=slot<capacity:
        raise ValueError("invalid stable slot")
    if not isinstance(key,str) or not key or type(raw) is not bytes:
        raise ValueError("invalid record identity")
    row=json.loads(raw)
    if not isinstance(row,dict) or row.get("cveID")!=key or canon(row)!=raw:
        raise ValueError("record identity or canonical encoding mismatch")
    if (type(proof) is not bytes or len(proof)!=32*(capacity.bit_length()-1)
            or type(trusted) is not bytes or len(trusted)!=32):
        raise ValueError("invalid stable proof")
    value=leaf(slot,raw)
    i=slot
    for p in range(0,len(proof),32):
        sibling=proof[p:p+32]
        value=node(sibling,value) if i&1 else node(value,sibling)
        i//=2
    if stable_commitment(receipt,value,capacity)!=trusted:
        raise ValueError("stable proof commitment mismatch")
    return True


def stable_layers(active,capacity):
    layer=tuple(leaf(i,active[i]) if i in active else pad(i) for i in range(capacity))
    levels=[layer]
    while len(layer)>1:
        layer=tuple(node(layer[i],layer[i+1]) for i in range(0,len(layer),2))
        levels.append(layer)
    return tuple(levels)


def flatten(tree):
    return tuple(digest for layer in tree for digest in layer)


def expand_flat(flat,capacity):
    if len(flat)!=2*capacity-1:
        raise ValueError("invalid flat tree size")
    out=[];pos=0
    while capacity:
        layer=tuple(flat[pos:pos+capacity])
        if out and layer!=tuple(node(out[-1][i],out[-1][i+1])
                               for i in range(0,len(out[-1]),2)):
            raise ValueError("inconsistent stable tree")
        out.append(layer);pos+=capacity;capacity//=2
    return tuple(out)


def stable_pack(trees,receipts,keys,mappings,mode,capacity):
    if mode not in ("dense","delta"):
        raise ValueError("unknown stable index mode")
    header=canon({"schema":"stable-key-membership-v1","capacity":capacity,
                  "receipts":receipts,"keys":keys,"mappings":mappings,"mode":mode})
    out=bytearray(b"QMS1"+struct.pack(">I",len(header))+header)
    previous=None
    changed=[]
    for tree in trees:
        flat=flatten(tree)
        if previous is None or mode=="dense":
            out+=b"".join(flat)
            changed.append(len(flat))
        else:
            edits=[(i,value) for i,value in enumerate(flat) if value!=previous[i]]
            out+=struct.pack(">I",len(edits))
            for i,value in edits:
                out+=struct.pack(">I",i)+value
            changed.append(len(edits))
        previous=flat
    return zlib.compress(bytes(out),9),changed


def stable_open(blob,expected_receipts,trusted,capacity=STABLE_CAPACITY):
    if (capacity!=STABLE_CAPACITY or not 1<=len(expected_receipts)<=STABLE_MAX_SNAPSHOTS
            or len(trusted)!=len(expected_receipts)):
        raise ValueError("invalid stable index parameters")
    # Fixed archive-size bound; no unbounded decompression of untrusted input.
    maximum=16_000_000+len(expected_receipts)*(2*capacity-1)*36
    decoder=zlib.decompressobj()
    raw=decoder.decompress(blob,maximum+1)
    if (len(raw)>maximum or not decoder.eof or decoder.unused_data
            or decoder.unconsumed_tail or raw[:4]!=b"QMS1" or len(raw)<8):
        raise ValueError("invalid stable index")
    size=struct.unpack_from(">I",raw,4)[0]
    if size>16_000_000 or 8+size>len(raw):
        raise ValueError("invalid stable header length")
    header=json.loads(raw[8:8+size])
    if (header.get("schema")!="stable-key-membership-v1" or header.get("capacity")!=capacity
            or header.get("receipts")!=expected_receipts or header.get("mode") not in ("dense","delta")):
        raise ValueError("stable header mismatch")
    keys=header["keys"];mappings=header["mappings"]
    if (len(keys)>capacity or any(not isinstance(k,str) or not k for k in keys)
            or len(set(keys))!=len(keys) or len(mappings)!=len(expected_receipts)):
        raise ValueError("invalid stable key directory")
    for mapping,receipt in zip(mappings,expected_receipts,strict=True):
        if (len(mapping)!=receipt["count"]
                or any(type(i) is not int or not 0<=i<len(keys) for i in mapping)
                or len(set(mapping))!=len(mapping)):
            raise ValueError("invalid snapshot mapping")
    # The mappings are navigational metadata, not authenticated by the
    # commitment. The actual requested key must be checked in stable_verify.
    pos=8+size;previous=None;trees=[]
    n=2*capacity-1
    for receipt,root in zip(expected_receipts,trusted,strict=True):
        if previous is None or header["mode"]=="dense":
            end=pos+32*n
            if end>len(raw):
                raise ValueError("truncated stable tree")
            flat=tuple(raw[i:i+32] for i in range(pos,end,32));pos=end
        else:
            if pos+4>len(raw):
                raise ValueError("truncated delta count")
            count=struct.unpack_from(">I",raw,pos)[0];pos+=4
            if count>n or pos+36*count>len(raw):
                raise ValueError("invalid delta extent")
            values=list(previous);last=-1
            for _ in range(count):
                i=struct.unpack_from(">I",raw,pos)[0]
                value=raw[pos+4:pos+36];pos+=36
                if not last<i<n or value==previous[i]:
                    raise ValueError("noncanonical stable delta")
                values[i]=value;last=i
            flat=tuple(values)
        tree=expand_flat(flat,capacity)
        if stable_commitment(receipt,tree[-1][0],capacity)!=root:
            raise ValueError("stable root mismatch")
        trees.append(tree);previous=flat
    if pos!=len(raw):
        raise ValueError("trailing stable index")
    return trees,keys,mappings


def stable_build(snapshots,receipts):
    keys=[];slots={};mappings=[];trees=[];roots=[]
    for data,receipt in zip(snapshots,receipts,strict=True):
        active={};mapping=[]
        for row in data["vulnerabilities"]:
            key=row["cveID"]
            if key not in slots:
                if len(keys)==STABLE_CAPACITY:
                    raise ValueError("stable slot capacity exceeded")
                slots[key]=len(keys);keys.append(key)
            slot=slots[key]
            if slot in active:
                raise ValueError("duplicate key")
            active[slot]=canon(row);mapping.append(slot)
        if len(active)!=receipt["count"]:
            raise ValueError("stable count mismatch")
        tree=stable_layers(active,STABLE_CAPACITY)
        trees.append(tree);mappings.append(mapping)
        roots.append(stable_commitment(receipt,tree[-1][0],STABLE_CAPACITY))
    return trees,roots,keys,mappings


def stable_proof_probe(snapshots,receipts):
    start=time.perf_counter_ns()
    trees,roots,keys,mappings=stable_build(snapshots,receipts)
    tree_build_ns=time.perf_counter_ns()-start
    stats={}
    for mode in ("dense","delta"):
        start=time.perf_counter_ns()
        blob,changed=stable_pack(trees,receipts,keys,mappings,mode,STABLE_CAPACITY)
        pack_ns=time.perf_counter_ns()-start
        start=time.perf_counter_ns()
        reopened,k,m=stable_open(blob,receipts,roots)
        reopen_ns=time.perf_counter_ns()-start
        if (reopened,k,m)!=(trees,keys,mappings):
            raise ValueError("stable replay mismatch")
        generated=[];verified=[];checks=0;negative=0
        for i,(data,receipt,tree,mapping) in enumerate(zip(
                snapshots,receipts,reopened,m,strict=True)):
            for j,row in enumerate(data["vulnerabilities"]):
                slot=mapping[j];raw=canon(row)
                start=time.perf_counter_ns()
                proof=prove(tree,STABLE_CAPACITY,slot)
                generated.append(time.perf_counter_ns()-start)
                start=time.perf_counter_ns()
                stable_verify(receipt,row["cveID"],slot,raw,proof,roots[i])
                verified.append(time.perf_counter_ns()-start)
                checks+=1
                if j%101==0:
                    reject(lambda:stable_verify(receipt,"wrong-key",slot,raw,proof,roots[i]))
                    reject(lambda:stable_verify(receipt,row["cveID"],(slot+1)%STABLE_CAPACITY,
                                                raw,proof,roots[i]))
                    reject(lambda:stable_verify(receipt,row["cveID"],slot,raw,proof,
                                                roots[(i+1)%len(roots)]))
                    reject(lambda:stable_verify(receipt,row["cveID"],slot,raw,
                                                bytes([proof[0]^1])+proof[1:],roots[i]))
                    negative+=4
        bad=bytearray(blob);bad[len(bad)//2]^=1
        reject(lambda:stable_open(bytes(bad),receipts,roots));negative+=1
        stats[mode]={"index_bytes":len(blob),"commitments_bytes":32*len(roots),
                     "total_additional_bytes":len(blob)+32*len(roots),
                     "changed_nodes":changed,"verified_records":checks,"negative_controls":negative,
                     "pack_ns":pack_ns,"reopen_ns":reopen_ns,"sha256":h(blob).hex(),
                     "median_generation_ns":statistics.median(generated),
                     "median_verification_ns":statistics.median(verified)}
    prefix_checks=0
    for i in range(len(snapshots)):
        _,prefix_roots,prefix_keys,prefix_mappings=stable_build(snapshots[:i+1],receipts[:i+1])
        if prefix_roots!=roots[:i+1] or prefix_mappings!=mappings[:i+1] or prefix_keys!=keys[:len(prefix_keys)]:
            raise ValueError("future snapshot changed stable proof state")
        prefix_checks+=i+1
    # Synthetic deletion and reappearance: same key retains its slot, but
    # prior contents cannot verify at the deleted version.
    rows=[{"cveID":"A","value":1},{"cveID":"B","value":2}]
    ss=[{"vulnerabilities":rows},{"vulnerabilities":[rows[1]]},
        {"vulnerabilities":[{"cveID":"A","value":3},rows[1]]}]
    rr=[{"count":len(s["vulnerabilities"]),"revision":str(i)} for i,s in enumerate(ss)]
    tt,rt,kk,mm=stable_build(ss,rr)
    if mm!=[[0,1],[1],[0,1]]:
        raise ValueError("stable slot reuse contract failed")
    reject(lambda:stable_verify(rr[1],"A",0,canon(rows[0]),
                                prove(tt[1],STABLE_CAPACITY,0),rt[1]))
    reject(lambda:stable_verify(rr[2],"A",0,canon(rows[0]),
                                prove(tt[2],STABLE_CAPACITY,0),rt[2]))
    return {"scope":"canonical key membership, not ordered position membership or publisher authenticity",
            "capacity":STABLE_CAPACITY,"keys":len(keys),"tree_build_ns":tree_build_ns,
            "prefix_checks":prefix_checks,"proof_bytes":32*(STABLE_CAPACITY.bit_length()-1),
            "arms":stats,"delta_reduction":1-stats["delta"]["total_additional_bytes"]/stats["dense"]["total_additional_bytes"]}
