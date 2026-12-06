"""End-to-end authenticated historical evidence retrieval + fragility.

Real pinned CISA records; synthetic votes and lineage scenarios. The local
signer attests to the benchmark's source reconstruction and synthetic policy,
not CISA authorship or truth. No exploit instructions or inference of actual
vulnerability risk. Exact external scenario and verification key required.
"""
import argparse
import copy
import json
import random
import statistics
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey, MLDSA65PublicKey
from cryptography.exceptions import InvalidSignature
from kev_history import PINS,load,build,Archive,canonical
from qepic_merkle import stable_build,stable_verify,prove,STABLE_CAPACITY,canon,h
from qepic_mldsa import CONTEXT
from cdg.hecg.epistemic import scalable_partition_bounds,partition_uncertainty,selective_decision


def policy_bytes(receipts,roots,scenarios):
    return canon({"schema":"qepic-integrated-policy-v1",
                  "snapshots":[{"receipt":r,"root":root.hex()}
                               for r,root in zip(receipts,roots,strict=True)],
                  "scenarios":scenarios,
                  "scope":"synthetic signed votes and lineage, authentic public record contents"})


def scenario(rng,i,snapshots):
    revision=rng.randrange(len(snapshots))
    rows=snapshots[revision]["vulnerabilities"]
    ordinals=sorted(rng.sample(range(len(rows)),6))
    ids=[rows[j]["cveID"] for j in ordinals]
    possible=[];required=[];forbidden=[]
    for a in range(len(ids)):
        for b in range(a):
            x=rng.random()
            if x<0.04: required.append([ids[b],ids[a]])
            elif x<0.35: possible.append([ids[b],ids[a]])
            elif x<0.45: forbidden.append([ids[b],ids[a]])
    # No must/cannot conflicts: keep inconsistent-case controls separate.
    forbidden=[] if required else forbidden
    return {"id":i,"snapshot":revision,"ordinals":ordinals,"keys":ids,
            "votes":{k:rng.choice((-1,1)) for k in ids},
            "must_link":required,"possible_link":possible,"cannot_link":forbidden,
            "threshold":rng.randrange(1,4),"reliability":0.75}


def retrieve(archive,tree,mapping,s):
    revision=s["snapshot"]
    return [{"ordinal":j,"slot":mapping[j],"raw":archive.record(revision,j),
             "proof":prove(tree,STABLE_CAPACITY,mapping[j])}
             for j in s["ordinals"]]


def certify(s,items,receipt,root):
    # Scenario is supplied only after external policy signature verification.
    # Explicitly require completeness and exact requested ordinal/key order.
    if len(items)!=len(s["keys"]) or len(s["keys"])!=len(set(s["keys"])):
        raise ValueError("incomplete or duplicate evidence")
    if len(s["ordinals"])!=len(s["keys"]) or set(s["votes"])!=set(s["keys"]):
        raise ValueError("scenario contract mismatch")
    for j,key,item in zip(s["ordinals"],s["keys"],items,strict=True):
        if item["ordinal"]!=j:
            raise ValueError("request order mismatch")
        stable_verify(receipt,key,item["slot"],item["raw"],item["proof"],root)
    kwargs={k:s[k] for k in ("must_link","possible_link","cannot_link","threshold","reliability")}
    result=scalable_partition_bounds(s["votes"],**kwargs)
    if not result["exact"]:
        raise ValueError("expected exact bounded scenario")
    return {"scenario":s["id"],"snapshot_revision":receipt["revision"],
            "policy_digest":h(canon(s)).hex(),
            "evidence_digests":[h(x["raw"]).hex() for x in items],
            "lower_margin":result["lower_margin"],"upper_margin":result["upper_margin"],
            "lower_fragility":result["lower_fragility"],"upper_fragility":result["upper_fragility"],
            "partitions":result["admissible_partitions"],"decision":selective_decision(result)}


def reject(call):
    try:
        call()
    except (InvalidSignature,ValueError):
        return
    raise ValueError("tampering accepted")


def run(cache):
    snapshots=[];receipts=[]
    for pin in PINS:
        data,r=load(cache,pin)
        snapshots.append(data);receipts.append(r)
    trees,roots,_,mappings=stable_build(snapshots,receipts)
    rng=random.Random(621215)
    scenarios=[scenario(rng,i,snapshots) for i in range(256)]
    policy=policy_bytes(receipts,roots,scenarios)
    signer=MLDSA65PrivateKey.generate()
    trusted=signer.public_key().public_bytes_raw()
    verifier=MLDSA65PublicKey.from_public_bytes(trusted)
    sig=signer.sign(policy,context=CONTEXT)
    # Validate once per trusted immutable policy session.
    verifier.verify(sig,policy,context=CONTEXT)
    reject(lambda:verifier.verify(sig,policy+b"x",context=CONTEXT))
    altered=copy.deepcopy(scenarios)
    key=altered[0]["keys"][0]
    altered[0]["votes"][key]*=-1
    reject(lambda:verifier.verify(sig,policy_bytes(receipts,roots,altered),context=CONTEXT))
    reject(lambda:MLDSA65PrivateKey.generate().public_key().verify(sig,policy,context=CONTEXT))
    modes=("full","records","block32","block128","delta8")
    archives={m:Archive(build(snapshots,receipts,m)) for m in modes}
    timings={m:[] for m in modes}
    certificates=[];negatives=3
    for i,s in enumerate(scenarios):
        rev=s["snapshot"];reference=None
        oracle=partition_uncertainty(s["votes"],**{
            k:s[k] for k in ("must_link","possible_link","cannot_link","threshold","reliability")})
        expected=oracle["extrema"]
        shift=i%len(modes)
        for mode in modes[shift:]+modes[:shift]:
            start=time.perf_counter_ns()
            items=retrieve(archives[mode],trees[rev],mappings[rev],s)
            cert=certify(s,items,receipts[rev],roots[rev])
            timings[mode].append(time.perf_counter_ns()-start)
            for key,name in (("lower_margin","minimum_margin"),("upper_margin","maximum_margin"),
                             ("lower_fragility","minimum_fragility"),("upper_fragility","maximum_fragility")):
                if cert[key]!=expected[name]["value"]:
                    raise ValueError("independent oracle mismatch")
            if cert["partitions"]!=oracle["admissible_partitions"]:
                raise ValueError("partition count mismatch")
            if reference is None:
                reference=cert
            elif cert!=reference:
                raise ValueError("storage arm changed certificate")
        certificates.append(reference)
        if i%16==0:
            reject(lambda:certify(s,items[:-1],receipts[rev],roots[rev]))
            reject(lambda:certify(s,[items[1],*items[1:]],receipts[rev],roots[rev]))
            bad=copy.deepcopy(items)
            bad[0]["raw"]+=b"x"
            reject(lambda:certify(s,bad,receipts[rev],roots[rev]))
            bad=copy.deepcopy(items)
            bad[0]["proof"]=bytes([bad[0]["proof"][0]^1])+bad[0]["proof"][1:]
            reject(lambda:certify(s,bad,receipts[rev],roots[rev]))
            wrong=(rev+1)%len(receipts)
            reject(lambda:certify(s,items,receipts[wrong],roots[wrong]))
            negatives+=5
    return {"scope":"pinned real record contents; synthetic signed scenarios; warm trusted policy session, no publisher authentication",
            "scenarios":len(scenarios),"arms":len(modes),"certificates":len(scenarios)*len(modes),
            "record_proofs":6*len(scenarios)*len(modes),"negative_controls":negatives,
            "policy_bytes":len(policy),"signature_bytes":len(sig),"public_key_bytes":len(trusted),
            "certificate_digest":h(canon(certificates)).hex(),
            "decisions":{d:sum(c["decision"]==d for c in certificates)
                         for d in ("support","contradict","abstain")},
            "median_end_to_end_ns":{m:statistics.median(t) for m,t in timings.items()},
            "raw_timings_ns":timings,"signature_verification_scope":"once per immutable policy session"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_END_TO_END",json.dumps({k:v for k,v in result.items() if k!="raw_timings_ns"},sort_keys=True),flush=True)
