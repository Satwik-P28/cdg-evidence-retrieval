"""Same-root proof-index storage/reconstruction tradeoffs.

Existing stable-key membership contract, no new cryptographic primitive.
Compare changed-node, leaf-delta, and archive-derived indices with identical
externally pinned commitments and directories. Both pinned public KEV
windows are exposed development, not independent validation.
"""
import argparse
import json
import random
import statistics
import struct
import time
import zlib
from pathlib import Path

from kev_history import PINS,load,Archive,build
from qepic_retrospective import PINS as EARLY
from qepic_merkle import (STABLE_CAPACITY as CAP,STABLE_MAX_SNAPSHOTS,canon,h,
    leaf,pad,node,stable_build,stable_pack,stable_open,stable_commitment,
    stable_verify,prove)

MODES=("node_delta","leaf_delta","archive_derived")
HEADER_LIMIT=16_000_000


def header(receipts,keys,mappings,mode):
    return canon({"schema":"qepic-derived-v1","capacity":CAP,"mode":mode,
                  "receipts":receipts,"keys":keys,"mappings":mappings})


def pack(trees,receipts,keys,mappings,mode):
    if mode=="node_delta":
        return stable_pack(trees,receipts,keys,mappings,"delta",CAP)[0]
    if mode not in MODES:raise ValueError("invalid mode")
    hd=header(receipts,keys,mappings,mode)
    out=bytearray(b"QDI1"+struct.pack(">I",len(hd))+hd)
    if mode=="leaf_delta":
        previous=tuple(pad(i) for i in range(CAP))
        for tree in trees:
            edits=[(i,x) for i,x in enumerate(tree[0]) if x!=previous[i]]
            out+=struct.pack(">I",len(edits))
            for i,x in edits:out+=struct.pack(">H",i)+x
            previous=tree[0]
    return zlib.compress(bytes(out),9)


def levels_from_leaves(leaves):
    levels=[tuple(leaves)]
    while len(levels[-1])>1:
        layer=levels[-1]
        levels.append(tuple(node(layer[i],layer[i+1]) for i in range(0,len(layer),2)))
    return tuple(levels)


def open_index(blob,receipts,roots,mode,archive=None):
    if not 1<=len(receipts)<=STABLE_MAX_SNAPSHOTS or len(receipts)!=len(roots):
        raise ValueError("invalid receipt count")
    if mode=="node_delta":return stable_open(blob,receipts,roots)
    if mode not in MODES:raise ValueError("unknown index mode")
    limit=8+HEADER_LIMIT+len(receipts)*(4+CAP*34)
    decoder=zlib.decompressobj();raw=decoder.decompress(blob,limit+1)
    if (len(raw)>limit or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw)<8 or raw[:4]!=b"QDI1"):
        raise ValueError("invalid derived index")
    n=struct.unpack_from(">I",raw,4)[0]
    if n>HEADER_LIMIT or n+8>len(raw):raise ValueError("invalid header size")
    hd=json.loads(raw[8:8+n]);pos=8+n
    if not isinstance(hd,dict) or hd.get("schema")!="qepic-derived-v1" or hd.get("capacity")!=CAP or hd.get("mode")!=mode or hd.get("receipts")!=receipts:
        raise ValueError("index metadata mismatch")
    keys=hd.get("keys");mappings=hd.get("mappings")
    if (not isinstance(keys,list) or len(keys)>CAP or
            any(not isinstance(k,str) or not k for k in keys) or len(set(keys))!=len(keys)
            or not isinstance(mappings,list) or len(mappings)!=len(receipts)):
        raise ValueError("invalid directory")
    previous=tuple(pad(i) for i in range(CAP));trees=[]
    for i,(r,root,mapping) in enumerate(zip(receipts,roots,mappings,strict=True)):
        if (not isinstance(mapping,list) or len(mapping)!=r["count"] or
                any(type(slot) is not int or not 0<=slot<len(keys) for slot in mapping)
                or len(set(mapping))!=len(mapping)):
            raise ValueError("invalid mapping")
        if mode=="leaf_delta":
            if pos+4>len(raw):raise ValueError("truncated edit count")
            count=struct.unpack_from(">I",raw,pos)[0];pos+=4
            if count>CAP or pos+34*count>len(raw):raise ValueError("invalid edit extent")
            values=list(previous);last=-1
            for _ in range(count):
                j=struct.unpack_from(">H",raw,pos)[0];value=raw[pos+2:pos+34];pos+=34
                if not last<j<CAP or value==previous[j]:raise ValueError("noncanonical edit")
                values[j]=value;last=j
        else:
            if archive is None:raise ValueError("archive required")
            values=[pad(j) for j in range(CAP)]
            # Snapshot replay is much cheaper than separately decompressing
            # each record block. Verify the archive's snapshot digest via its
            # existing public API; verify every directory-to-record binding.
            data=json.loads(archive.snapshot(i))
            rows=data["vulnerabilities"]
            if len(rows)!=len(mapping):raise ValueError("wrong record count")
            for slot,row in zip(mapping,rows,strict=True):
                if row["cveID"]!=keys[slot]:raise ValueError("wrong record mapping")
                values[slot]=leaf(slot,canon(row))
        tree=levels_from_leaves(values)
        if stable_commitment(r,tree[-1][0],CAP)!=root:
            raise ValueError("trusted root mismatch")
        trees.append(tree);previous=tree[0]
    if pos!=len(raw):raise ValueError("trailing index data")
    return trees,keys,mappings


def reject(fn):
    try:fn()
    except (ValueError,zlib.error):return
    raise ValueError("invalid index accepted")


def controls():
    rng=random.Random(621270)
    checked=0
    for trial in range(40):
        active={};snapshots=[];receipts=[]
        for t in range(5):
            for j in range(6):
                k=f"k{rng.randrange(16)}"
                if rng.random()<.25:active.pop(k,None)
                else:active[k]={"cveID":k,"value":rng.randrange(100)}
            if not active:active["k0"]={"cveID":"k0","value":0}
            rows=list(active.values());rng.shuffle(rows)
            snapshots.append({"vulnerabilities":rows})
            receipts.append({"count":len(rows),"revision":str(t)})
        trees,roots,keys,mappings=stable_build(snapshots,receipts)
        # In-memory fixture implements the same snapshot interface.
        class Fixture:
            def snapshot(self,i):return canon(snapshots[i])
        for mode in MODES:
            blob=pack(trees,receipts,keys,mappings,mode)
            if open_index(blob,receipts,roots,mode,Fixture())!=(trees,keys,mappings):
                raise ValueError("synthetic replay mismatch")
            wrong=list(roots);wrong[-1]=h(b"wrong")
            reject(lambda:open_index(blob,receipts,wrong,mode,Fixture()))
            reject(lambda:open_index(blob[:-1],receipts,roots,mode,Fixture()))
            reject(lambda:open_index(blob+b"x",receipts,roots,mode,Fixture()))
            checked+=1
    return checked


def run_window(cache,pins):
    snapshots=[];receipts=[]
    for pin in pins:
        data,r=load(cache,pin);snapshots.append(data);receipts.append(r)
    trees,roots,keys,mappings=stable_build(snapshots,receipts)
    archives={}
    for width in (32,128):
        blob=build(snapshots,receipts,"block"+str(width))
        archives[width]=(len(blob),Archive(blob))
    arms=[(m,w) for w in archives for m in MODES]
    blobs={m:pack(trees,receipts,keys,mappings,m) for m in MODES}
    build_ns={m:[] for m in MODES}
    opens={arm:[] for arm in arms}
    # Rotate order to reduce deterministic first-arm bias; report raw
    # repeated timings rather than implying independent machine runs.
    for rep in range(7):
        for m in MODES[rep%3:]+MODES[:rep%3]:
            start=time.perf_counter_ns()
            b=pack(trees,receipts,keys,mappings,m)
            build_ns[m].append(time.perf_counter_ns()-start)
            if b!=blobs[m]:raise ValueError("nonreproducible index")
        shift=rep%len(arms)
        for m,w in arms[shift:]+arms[:shift]:
            start=time.perf_counter_ns()
            opened=open_index(blobs[m],receipts,roots,m,archives[w][1])
            opens[m,w].append(time.perf_counter_ns()-start)
            if opened!=(trees,keys,mappings):raise ValueError("proof state mismatch")
    stats={}
    for mode,w in arms:
        size,archive=archives[w];blob=blobs[mode]
        opened,k,mp=open_index(blob,receipts,roots,mode,archive)
        checks=0;times=[]
        for i,(data,r,tree,mapping) in enumerate(zip(snapshots,receipts,opened,mp,strict=True)):
            for j,row in enumerate(data["vulnerabilities"]):
                raw=canon(row);slot=mapping[j]
                start=time.perf_counter_ns()
                proof=prove(tree,CAP,slot)
                stable_verify(r,row["cveID"],slot,raw,proof,roots[i])
                times.append(time.perf_counter_ns()-start);checks+=1
        wrong=list(roots);wrong[0]=h(b"wrong")
        reject(lambda:open_index(blob,receipts,wrong,mode,archive))
        reject(lambda:open_index(blob[:-1],receipts,roots,mode,archive))
        stats[f"{mode}_block{w}"]={"archive_bytes":size,"index_bytes":len(blob),
                    "root_bytes":32*len(roots),"total_bytes":size+len(blob)+32*len(roots),
                    "index_sha256":h(blob).hex(),"proof_checks":checks,
                    "median_open_ns":statistics.median(opens[mode,w]),
                    "median_pack_ns":statistics.median(build_ns[mode]),
                    "median_warm_proof_ns":statistics.median(times),
                    "raw_open_ns":opens[mode,w],"negative_controls":2}
    return {"records":sum(r["count"] for r in receipts),"arms":stats}


def main():
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    result={"scope":"same stable-key trusted commitments; source archives charged; root storage only, common signature layer excluded; warm proofs use canonical fixture bytes, not retrieval latency",
            "synthetic_index_checks":controls(),
            "windows":{"recent":run_window(args.cache,PINS),"earlier":run_window(args.cache,EARLY)}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_DERIVED_INDEX",json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":main()
