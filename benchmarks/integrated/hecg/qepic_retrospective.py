"""Retrospective temporal validation, fixed earlier KEV snapshots.

Separate from the eight recent development snapshots. Same publisher;
not an independent corpus or a blind holdout. Compare Git snapshot and
Git record-object packs with grouped and individual record archives.
All query arms use the same signed stable-key membership commitment.
"""
import argparse
import json
import os
import random
import statistics
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from kev_history import Archive,GitPackArchive,build,load,canonical,sha,MAX_BYTES
from qepic_merkle import stable_build,stable_pack,stable_open,stable_verify,prove,STABLE_CAPACITY,canon
from qepic_mldsa import CONTEXT

PINS=(
("207c44fe2d859d01290c786e643390866758efac","9dfd8fcf6ed5d1e06a116f2ada797274adf21e65",1447),
("4448c2f15823de7813a5676ab5b0ff49465a2008","4011aa7d16b80403591bb2a6b6eb5f93f0cbd310",1522),
("6421d388bdd703be4687ea5f380b699adc9df965","aba4e0b2b55276d9457ddfef094ced698f804560",1606),
("5c49961ae9bbd72889b9d0ed7220cc8c75fc7d92","2ab060e2fcb9ed6c853f9c37de971eb859683d64",1653),
("b9e084904113c07f6e2d4b059af7048e313f6381","ba1cc7974bff4164448ce744b5b286431beed54e",1676),
("43e8cd69d9dde4353897ca63f8a172c1b071de21","2191fec68db30cf8385df92f1d7a224fcbc5221a",1721),
("fd12990e9c566a1ad3060e1a2073129778f438cc","0612968385c8d76c66d3b5e5ee6d67a7142271ca",1754),
("e5b3a9b25050a8da26c96266c5bfe438ee0bdebc","9100b9e667514b65cd38edd4ceeacb4e3b1c40f2",1769),
)


class GitRecordArchive:
    """Actual Git record-blob pack with complete compressed ordinal manifests."""
    def __init__(self,root,snapshots,receipts):
        self.root=root
        self.process=None
        self.env=dict(os.environ,GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null",
                      GIT_DEFAULT_HASH="sha1",LC_ALL="C")
        root.mkdir()
        self.git("init","--bare","--object-format=sha1")
        records={};entries=[]
        for data,receipt in zip(snapshots,receipts,strict=True):
            entry=dict(receipt,metadata={k:v for k,v in data.items() if k!="vulnerabilities"})
            ids=[]
            for row in data["vulnerabilities"]:
                raw=canonical(row);key=sha(raw)
                if key in records and records[key]!=raw:
                    raise ValueError("record digest collision")
                records[key]=raw;ids.append(key)
            entry["records"]=ids;entries.append(entry)
        # Hash all record files in one invocation. Temporary staging is not
        # retained; actual packed object files and manifests are charged.
        with tempfile.TemporaryDirectory() as staging:
            files=[]
            for key,raw in sorted(records.items()):
                file=Path(staging)/key
                file.write_bytes(raw);files.append(str(file))
            oids=self.git("hash-object","-w","--stdin-paths",
                          data=("\n".join(files)+"\n").encode()).decode().splitlines()
        if len(oids)!=len(records) or len(set(oids))!=len(records):
            raise ValueError("Git record identity collision")
        self.ids=dict(zip(sorted(records),oids,strict=True))
        payload=zlib.compress(canonical({"snapshots":entries,"objects":self.ids}),9)
        manifest=root/"record-manifest.z"
        manifest.write_bytes(payload)
        self.git("pack-objects","--window=32","--depth=8","--compression=9","--threads=1",
                 str(root/"objects"/"pack"/"pack"),data=("\n".join(oids)+"\n").encode())
        for oid in oids:
            (root/"objects"/oid[:2]/oid[2:]).unlink()
        files=sorted((root/"objects"/"pack").glob("*"))
        if sorted(x.suffix for x in files) not in ([".idx",".pack"],[".idx",".pack",".rev"]):
            raise ValueError("unexpected pack files")
        self.git("verify-pack","-v",str(next(x for x in files if x.suffix==".idx")))
        self.serialized_bytes=sum(x.stat().st_size for x in files+[manifest])
        saved=json.loads(zlib.decompress(manifest.read_bytes()))
        self.entries=saved["snapshots"];self.ids=saved["objects"]
        self.process=subprocess.Popen(["git","--git-dir",str(root),"cat-file","--batch"],
                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=self.env)

    def git(self,*args,data=None):
        return subprocess.run(["git","--git-dir",str(self.root),*args],input=data,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,
                              env=self.env).stdout

    def record(self,i,j):
        digest=self.entries[i]["records"][j];oid=self.ids[digest]
        self.process.stdin.write(oid.encode()+b"\n");self.process.stdin.flush()
        fields=self.process.stdout.readline().split()
        if len(fields)!=3 or fields[0].decode()!=oid or fields[1]!=b"blob":
            raise ValueError("Git record unavailable")
        n=int(fields[2])
        if not 0<=n<=MAX_BYTES:
            raise ValueError("invalid record size")
        raw=self.process.stdout.read(n)
        if len(raw)!=n or self.process.stdout.read(1)!=b"\n" or sha(raw)!=digest:
            raise ValueError("Git record digest mismatch")
        return raw

    def snapshot(self,i):
        entry=self.entries[i]
        obj=dict(entry["metadata"])
        obj["vulnerabilities"]=[json.loads(self.record(i,j)) for j in range(entry["count"])]
        raw=canonical(obj)
        if sha(raw)!=entry["canonical_sha256"]:
            raise ValueError("Git record snapshot mismatch")
        return raw

    def close(self):
        if self.process is not None:
            self.process.stdin.close();self.process.stdout.close()
            self.process.wait(timeout=10);self.process=None


def run(cache):
    snapshots=[];receipts=[]
    for pin in PINS:
        data,receipt=load(cache,pin)
        snapshots.append(data);receipts.append(receipt)
    if [r["release"] for r in receipts]!=sorted({r["release"] for r in receipts}):
        raise ValueError("nonmonotone revision sequence")
    trees,roots,keys,mappings=stable_build(snapshots,receipts)
    proof_blob,changed_nodes=stable_pack(trees,receipts,keys,mappings,"delta",STABLE_CAPACITY)
    trees,keys,mappings=stable_open(proof_blob,receipts,roots)
    # The common persisted proof index already includes key/slot directories.
    # The in-memory reverse map is derived solely from reopened metadata.
    ordinal_maps=[{keys[slot]:j for j,slot in enumerate(mapping)} for mapping in mappings]
    signer=MLDSA65PrivateKey.generate();pub=signer.public_key()
    message=canon({"schema":"qepic-retrospective-v1","receipts":receipts,
                   "roots":[r.hex() for r in roots]})
    sig=signer.sign(message,context=CONTEXT)
    pub.verify(sig,message,context=CONTEXT)
    auth_bytes=len(proof_blob)+len(message)+len(sig)+len(pub.public_bytes_raw())
    current={};queries=[];changes=[]
    for i,data in enumerate(snapshots):
        new={row["cveID"]:canonical(row) for row in data["vulnerabilities"]}
        added=new.keys()-current.keys()
        revised={k for k in new.keys()&current.keys() if new[k]!=current[k]}
        unchanged=(new.keys()&current.keys())-revised
        removed=current.keys()-new.keys()
        for kind,group in (("added",added),("modified",revised),("unchanged",unchanged)):
            selected=sorted(group,key=lambda k:sha(f"retro-v1:{i}:{kind}:{k}".encode()))[:16]
            queries.extend((i,k,kind,new[k]) for k in selected)
        changes.append({"release":receipts[i]["release"],"added":len(added),"modified":len(revised),
                        "unchanged":len(unchanged),"removed":len(removed)})
        current=new
    rng=random.Random(621217)
    rng.shuffle(queries)
    arms=("records","block32","block128","git_snapshot","git_record")
    stats={};times={m:[] for m in arms};snap_times={m:[] for m in arms}
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);archives={}
        try:
            for mode in arms:
                start=time.perf_counter_ns()
                if mode=="git_snapshot":
                    archive=GitPackArchive(root/mode,snapshots,receipts)
                    size=archive.serialized_bytes
                elif mode=="git_record":
                    archive=GitRecordArchive(root/mode,snapshots,receipts)
                    size=archive.serialized_bytes
                else:
                    blob=build(snapshots,receipts,mode);archive=Archive(blob);size=len(blob)
                archives[mode]=archive
                stats[mode]={"archive_bytes":size,"authentication_bytes":auth_bytes,
                             "total_serialized_bytes":size+auth_bytes,
                             "build_and_open_ns":time.perf_counter_ns()-start}
            for rep in range(3):
                for q,(i,key,kind,expected) in enumerate(queries):
                    shift=(rep+q)%len(arms)
                    for mode in arms[shift:]+arms[:shift]:
                        start=time.perf_counter_ns()
                        j=ordinal_maps[i][key];slot=mappings[i][j]
                        a=archives[mode]
                        if mode=="git_snapshot":
                            raw=canonical(json.loads(a.snapshot(i))["vulnerabilities"][j])
                        else:
                            raw=a.record(i,j)
                        proof=prove(trees[i],STABLE_CAPACITY,slot)
                        stable_verify(receipts[i],key,slot,raw,proof,roots[i])
                        elapsed=time.perf_counter_ns()-start
                        if raw!=expected:
                            raise ValueError("authenticated retrospective record mismatch")
                        times[mode].append({"rep":rep,"query":q,"kind":kind,"ns":elapsed})
                for i,data in enumerate(snapshots):
                    shift=(rep+i)%len(arms)
                    for mode in arms[shift:]+arms[:shift]:
                        start=time.perf_counter_ns()
                        raw=archives[mode].snapshot(i)
                        snap_times[mode].append(time.perf_counter_ns()-start)
                        if raw!=canonical(data):
                            raise ValueError("retrospective snapshot mismatch")
        finally:
            for a in archives.values():
                if hasattr(a,"close"):a.close()
    for mode in arms:
        stats[mode].update({"authenticated_record_checks":len(times[mode]),
            "snapshot_checks":len(snap_times[mode]),
            "median_authenticated_record_ns":statistics.median(t["ns"] for t in times[mode]),
            "median_snapshot_ns":statistics.median(snap_times[mode]),
            "record_latency_by_kind_ns":{kind:statistics.median(t["ns"] for t in times[mode]
                if t["kind"]==kind) for kind in {t["kind"] for t in times[mode]}}})
    return {"scope":"earlier pinned public KEV catalog versions; same-publisher retrospective validation, not blind holdout",
            "pins":receipts,"changes":changes,"record_occurrences":sum(r["count"] for r in receipts),
            "queries":len(queries),"repetitions":3,"changed_merkle_nodes":changed_nodes,
            "common_authentication_bytes":auth_bytes,"arms":stats,"raw_record_timings":times,
            "timing_scope":"warm archive and verified policy session; key lookup, retrieval, proof creation and verification; no repeated signature verification",
            "storage_scope":"persisted archive and common proof index, signed message and public key; no process memory charge"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_RETROSPECTIVE",json.dumps({k:v for k,v in result.items() if k!="raw_record_timings"},sort_keys=True),flush=True)
