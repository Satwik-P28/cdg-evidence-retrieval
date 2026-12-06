"""Pinned real KEV revision replay: source integrity, not claim truth.

Compare separately compressed full snapshots against a content-addressed
record archive with complete snapshot manifests. Both reproduce canonical
catalog JSON (not original whitespace). Raw upstream blob identity and SHA256
are recorded separately. Catalog release timestamps are publisher assertions,
not proof of the first time an analyst could access the records.
"""
import argparse
import hashlib
import json
import statistics
import struct
import time
import urllib.request
import zlib
from pathlib import Path

PINS=(
("9c564f4dfa6dab393748a3b37038cde6a11b3585","8a99fd2e5a5d23ca39c03775afed2123ba31f1ae",1790),
("6192ecdda713e91373a589a5d0e71d9e6b31d872","454324df3c153e3281c3a90942835f3c7a770ed3",1792),
("02cf8df0c1e2a06cc12842214d3c5e9b0ece97d9","86f8b0d264ef843cf2bac2a1434e8396a6c8f948",1795),
("51e0a777743fa06957afbaeb280f8735d292c1be","ff301925e35f2565fe48ed00a7363bad4ee02368",1805),
("2e72167134c741e68926dacbbb632ab543b28f13","605bab62c4453834e61965b3695e774f1ad7a898",1808),
("cba9bd5ebbcdf6e914d9398f08009795aca87dec","bc4868e1bb127cc8dbefc7627f7241a63fce0ab5",1810),
("94a835d12dc0693bb20eb910a117d5727c5b2591","37defea1147e8a4ae5e43256c38d0a7c8dfc0f86",1811),
("3e9ea62d609114762f7e6d3d210bfb89eb8bac66","2507dd6c2fddde47868481364741e9e89249d9ba",1814),
)
MAX_BYTES=10_000_000
MAGIC=b"QKH1"


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,
                      allow_nan=False).encode()


def sha(x):
    return hashlib.sha256(x).hexdigest()


def load(cache,pin):
    rev,blob,count=pin
    path=cache/(rev+".json")
    if path.exists():
        raw=path.read_bytes()
    else:
        url=f"https://raw.githubusercontent.com/cisagov/kev-data/{rev}/known_exploited_vulnerabilities.json"
        with urllib.request.urlopen(url,timeout=60) as response:
            raw=response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES or hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=blob:
        raise ValueError("upstream blob mismatch")
    data=json.loads(raw)
    rows=data["vulnerabilities"]
    if len(rows)!=count or data["count"]!=count or len({r["cveID"] for r in rows})!=count:
        raise ValueError("unexpected or duplicate catalog entries")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(raw)
    return data,{"revision":rev,"git_blob":blob,"raw_sha256":sha(raw),
                 "canonical_sha256":sha(canonical(data)),"release":data["dateReleased"],
                 "raw_bytes":len(raw),"count":count}


def pack(manifest,objects):
    # Both arms use identical framing, compressor, digest and object directory.
    header=zlib.compress(canonical(manifest),9)
    out=bytearray(MAGIC+struct.pack(">II",len(header),len(objects))+header)
    for digest,raw in sorted(objects.items()):
        if sha(raw)!=digest:
            raise ValueError("object identity mismatch")
        payload=zlib.compress(raw,9)
        out+=bytes.fromhex(digest)+struct.pack(">II",len(raw),len(payload))+payload
    return bytes(out)


class Archive:
    def __init__(self,blob):
        if len(blob)<12 or blob[:4]!=MAGIC:
            raise ValueError("bad archive header")
        size,count=struct.unpack_from(">II",blob,4)
        if size>len(blob)-12 or count>(len(blob)-12-size)//40:
            raise ValueError("bad directory bounds")
        self.blob=blob
        self.manifest=json.loads(zlib.decompress(blob[12:12+size]))
        self.directory={}
        pos=12+size
        previous=""
        for _ in range(count):
            if pos+40>len(blob):
                raise ValueError("truncated object header")
            digest=blob[pos:pos+32].hex()
            raw_size,size=struct.unpack_from(">II",blob,pos+32)
            pos+=40
            if digest<=previous or pos+size>len(blob) or raw_size>MAX_BYTES:
                raise ValueError("invalid object directory")
            self.directory[digest]=(pos,size,raw_size)
            pos+=size
            previous=digest
        if pos!=len(blob):
            raise ValueError("trailing archive bytes")

    def get(self,digest):
        pos,size,raw_size=self.directory[digest]
        decoder=zlib.decompressobj()
        raw=decoder.decompress(self.blob[pos:pos+size],raw_size+1)
        if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                or len(raw)!=raw_size or sha(raw)!=digest):
            raise ValueError("object integrity failure")
        return raw

    def snapshot(self,i):
        if type(i) is not int or not 0<=i<len(self.manifest["snapshots"]):
            raise ValueError("invalid snapshot")
        entry=self.manifest["snapshots"][i]
        if self.manifest["mode"]=="full":
            raw=self.get(entry["snapshot"])
        elif self.manifest["mode"]=="records":
            data=dict(entry["metadata"])
            data["vulnerabilities"]=[json.loads(self.get(d)) for d in entry["records"]]
            raw=canonical(data)
        elif self.manifest["mode"] in ("block32","block128"):
            data=dict(entry["metadata"])
            loaded={}
            rows=[]
            for index in entry["record_ids"]:
                block,offset,size,digest=self.manifest["record_directory"][index]
                if block not in loaded:
                    loaded[block]=self.get(block)
                raw=loaded[block][offset:offset+size]
                if len(raw)!=size or sha(raw)!=digest:
                    raise ValueError("record block integrity mismatch")
                rows.append(json.loads(raw))
            data["vulnerabilities"]=rows
            raw=canonical(data)
        elif self.manifest["mode"].startswith("delta"):
            checkpoint=i
            while checkpoint>=0 and "snapshot" not in self.manifest["snapshots"][checkpoint]:
                checkpoint-=1
            if checkpoint<0:
                raise ValueError("missing checkpoint")
            data=json.loads(self.get(self.manifest["snapshots"][checkpoint]["snapshot"]))
            if sha(canonical(data))!=self.manifest["snapshots"][checkpoint]["canonical_sha256"]:
                raise ValueError("checkpoint digest mismatch")
            for j in range(checkpoint+1,i+1):
                step=self.manifest["snapshots"][j]
                delta=json.loads(self.get(step["delta"]))
                data=apply_delta(data,delta)
                if sha(canonical(data))!=step["canonical_sha256"]:
                    raise ValueError("intermediate snapshot digest mismatch")
            raw=canonical(data)
        else:
            raise ValueError("unknown archive mode")
        if sha(raw)!=entry["canonical_sha256"]:
            raise ValueError("snapshot reconstruction mismatch")
        return raw

    def record(self,i,ordinal):
        if type(i) is not int or not 0<=i<len(self.manifest["snapshots"]):
            raise ValueError("invalid snapshot")
        entry=self.manifest["snapshots"][i]
        if type(ordinal) is not int or not 0<=ordinal<entry["count"]:
            raise ValueError("invalid record ordinal")
        mode=self.manifest["mode"]
        if mode=="records":
            return self.get(entry["records"][ordinal])
        if mode in ("block32","block128"):
            index=entry["record_ids"][ordinal]
            block,offset,size,digest=self.manifest["record_directory"][index]
            raw=self.get(block)[offset:offset+size]
            if len(raw)!=size or sha(raw)!=digest:
                raise ValueError("record block integrity mismatch")
            return raw
        return canonical(json.loads(self.snapshot(i))["vulnerabilities"][ordinal])


def make_delta(previous,current):
    """Record changes and deterministic edits to the original CVE order."""
    import difflib
    old_rows={r["cveID"]:r for r in previous["vulnerabilities"]}
    new_rows={r["cveID"]:r for r in current["vulnerabilities"]}
    old_order=list(old_rows);new_order=list(new_rows)
    edits=[]
    matcher=difflib.SequenceMatcher(None,old_order,new_order,autojunk=False)
    for tag,i,j,a,b in matcher.get_opcodes():
        if tag!="equal":
            edits.append([i,j,new_order[a:b]])
    return {"metadata":{k:v for k,v in current.items() if k!="vulnerabilities"},
            "removed":sorted(old_rows.keys()-new_rows.keys()),
            "upserts":[new_rows[k] for k in sorted(new_rows)
                       if k not in old_rows or canonical(new_rows[k])!=canonical(old_rows[k])],
            "order_edits":edits}


def apply_delta(previous,delta):
    old={r["cveID"]:r for r in previous["vulnerabilities"]}
    order=list(old)
    last=0;new_order=[]
    for i,j,replacement in delta["order_edits"]:
        if type(i) is not int or type(j) is not int or not last<=i<=j<=len(order):
            raise ValueError("invalid order delta")
        new_order.extend(order[last:i]);new_order.extend(replacement)
        last=j
    new_order.extend(order[last:])
    for key in delta["removed"]:
        if key not in old:
            raise ValueError("missing removed record")
        del old[key]
    seen=set()
    for row in delta["upserts"]:
        key=row["cveID"]
        if key in seen:
            raise ValueError("duplicate upsert")
        seen.add(key);old[key]=row
    if len(new_order)!=len(old) or set(new_order)!=set(old):
        raise ValueError("record order does not match reconstructed set")
    result=dict(delta["metadata"])
    result["vulnerabilities"]=[old[k] for k in new_order]
    if result["count"]!=len(old):
        raise ValueError("delta count mismatch")
    return result


def delta_controls():
    import random
    rng=random.Random(621213)
    for t in range(500):
        keys=[str(i) for i in range(rng.randrange(1,30))]
        old={"count":len(keys),"release":0,
             "vulnerabilities":[{"cveID":k,"value":rng.randrange(10)} for k in keys]}
        rows=[dict(r) for r in old["vulnerabilities"] if rng.random()>0.25]
        for row in rows:
            if rng.random()<0.3:
                row["value"]+=1
        rows.extend({"cveID":f"new-{i}","value":i} for i in range(rng.randrange(8)))
        rng.shuffle(rows)
        new={"count":len(rows),"release":1,"vulnerabilities":rows}
        if canonical(apply_delta(old,make_delta(old,new)))!=canonical(new):
            raise ValueError("randomized delta oracle failed")
    return 500


def build(snapshots,receipts,mode):
    entries=[]
    objects={}
    record_ids={}
    record_payloads=[]
    for i,(data,receipt) in enumerate(zip(snapshots,receipts,strict=True)):
        item=dict(receipt)
        if mode=="full":
            raw=canonical(data)
            digest=sha(raw)
            objects[digest]=raw
            item["snapshot"]=digest
        elif mode=="records":
            item["metadata"]={k:v for k,v in data.items() if k!="vulnerabilities"}
            item["records"]=[]
            for row in data["vulnerabilities"]:
                raw=canonical(row)
                digest=sha(raw)
                if digest in objects and objects[digest]!=raw:
                    raise ValueError("digest collision")
                objects[digest]=raw
                item["records"].append(digest)
        elif mode in ("block32","block128"):
            item["metadata"]={k:v for k,v in data.items() if k!="vulnerabilities"}
            item["record_ids"]=[]
            for row in data["vulnerabilities"]:
                raw=canonical(row)
                digest=sha(raw)
                if digest not in record_ids:
                    record_ids[digest]=len(record_payloads)
                    record_payloads.append((digest,raw))
                index=record_ids[digest]
                if record_payloads[index][1]!=raw:
                    raise ValueError("record identity collision")
                item["record_ids"].append(index)
        elif mode in ("delta2","delta4","delta8"):
            interval=int(mode[5:])
            if i%interval==0:
                raw=canonical(data)
                digest=sha(raw)
                item["snapshot"]=digest
            else:
                delta=make_delta(snapshots[i-1],data)
                if canonical(apply_delta(snapshots[i-1],delta))!=canonical(data):
                    raise ValueError("delta build verification failed")
                raw=canonical(delta)
                digest=sha(raw)
                item["delta"]=digest
            if digest in objects and objects[digest]!=raw:
                raise ValueError("digest collision")
            objects[digest]=raw
        else:
            raise ValueError("unknown mode")
        entries.append(item)
    manifest={"mode":mode,"snapshots":entries}
    if mode in ("block32","block128"):
        width=int(mode[5:])
        directory=[]
        # First-appearance order: no access to future record text is needed
        # for earlier record IDs. The final partial block may be repacked.
        for start in range(0,len(record_payloads),width):
            batch=record_payloads[start:start+width]
            payload=b"".join(raw for _,raw in batch)
            block=sha(payload)
            if block in objects and objects[block]!=payload:
                raise ValueError("block identity collision")
            objects[block]=payload
            offset=0
            for digest,raw in batch:
                directory.append([block,offset,len(raw),digest])
                offset+=len(raw)
        manifest["record_directory"]=directory
    return pack(manifest,objects)


class GitPackArchive:
    """Actual Git pack+index, canonical JSON manifest, persistent cat-file process.

    No working tree or loose objects counted as retained archive files. Git
    runtime and configuration are environmental dependencies, as with zlib.
    Timing includes pipe protocol and SHA-256 check, not process startup.
    """
    def __init__(self,root,snapshots,receipts):
        import subprocess
        self.root=root
        self.process=None
        root.mkdir(parents=True,exist_ok=True)
        env=dict(__import__("os").environ)
        env.update({"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null",
                    "GIT_DEFAULT_HASH":"sha1","LC_ALL":"C"})
        self.env=env
        def git(*args,data=None):
            return subprocess.run(["git","--git-dir",str(root),*args],input=data,
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  env=env,check=True).stdout
        self.git=git
        git("init","--bare","--object-format=sha1")
        entries=[]
        oids=[]
        for data,receipt in zip(snapshots,receipts,strict=True):
            raw=canonical(data)
            oid=git("hash-object","-w","--stdin",data=raw).decode().strip()
            if len(oid)!=40:
                raise ValueError("unexpected Git object identifier")
            oids.append(oid)
            entries.append(dict(receipt,git_oid=oid))
        manifest=zlib.compress(canonical({"mode":"git_pack","snapshots":entries}),9)
        self.manifest_path=root/"qepic-manifest.z"
        self.manifest_path.write_bytes(manifest)
        prefix=root/"objects"/"pack"/"pack"
        git("pack-objects","--window=32","--depth=8","--compression=9",
            "--threads=1",str(prefix),data=("\n".join(oids)+"\n").encode())
        for oid in set(oids):
            (root/"objects"/oid[:2]/oid[2:]).unlink()
        files=sorted((root/"objects"/"pack").glob("*"))
        suffixes=sorted(x.suffix for x in files)
        if suffixes not in ([".idx",".pack"],[".idx",".pack",".rev"]):
            raise ValueError(f"unexpected Git pack files: {[x.name for x in files]}")
        # Git versions may generate a reverse index. Charge it rather than
        # deleting it or omitting it from the serialized baseline.
        if len({x.stem for x in files})!=1 or not all(x.is_file() for x in files):
            raise ValueError("inconsistent Git pack identity")
        self.files=[*files,self.manifest_path]
        self.serialized_bytes=sum(x.stat().st_size for x in self.files)
        self.archive_sha256=sha(canonical({x.name:sha(x.read_bytes()) for x in self.files}))
        index=next(x for x in files if x.suffix==".idx")
        git("verify-pack","-v",str(index))
        self.manifest=json.loads(zlib.decompress(self.manifest_path.read_bytes()))
        self.process=subprocess.Popen(["git","--git-dir",str(root),"cat-file","--batch"],
                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env)

    def snapshot(self,i):
        entry=self.manifest["snapshots"][i]
        oid=entry["git_oid"]
        self.process.stdin.write(oid.encode()+b"\n")
        self.process.stdin.flush()
        header=self.process.stdout.readline().split()
        if len(header)!=3 or header[0].decode()!=oid or header[1]!=b"blob":
            raise ValueError("Git packed object unavailable")
        n=int(header[2])
        if not 0<=n<=MAX_BYTES:
            raise ValueError("Git blob size outside bounds")
        raw=self.process.stdout.read(n)
        if len(raw)!=n or self.process.stdout.read(1)!=b"\n" or sha(raw)!=entry["canonical_sha256"]:
            raise ValueError("Git packed snapshot integrity mismatch")
        return raw

    def close(self):
        if self.process is not None:
            self.process.stdin.close()
            self.process.stdout.close()
            self.process.wait(timeout=10)
            self.process=None


def git_pack_probe(snapshots,receipts,point_queries):
    import tempfile
    import subprocess
    with tempfile.TemporaryDirectory() as temporary:
        root=Path(temporary)
        start=time.perf_counter_ns()
        full=GitPackArchive(root/"full.git",snapshots,receipts)
        build_ns=time.perf_counter_ns()-start
        try:
            for i,data in enumerate(snapshots):
                if full.snapshot(i)!=canonical(data):
                    raise ValueError("Git baseline reconstruction mismatch")
            prefix_checks=0
            for i in range(len(snapshots)):
                prefix=GitPackArchive(root/f"prefix-{i}.git",snapshots[:i+1],receipts[:i+1])
                try:
                    for j in range(i+1):
                        if prefix.snapshot(j)!=full.snapshot(j):
                            raise ValueError("Git prefix mismatch")
                        prefix_checks+=1
                finally:
                    prefix.close()
            timings=[]
            for rep in range(3):
                for i in range(len(snapshots)):
                    start=time.perf_counter_ns()
                    raw=full.snapshot(i)
                    timings.append(time.perf_counter_ns()-start)
                    if raw!=canonical(snapshots[i]):
                        raise ValueError("Git timed replay mismatch")
            point_timings=[]
            for i,j in point_queries:
                start=time.perf_counter_ns()
                raw=canonical(json.loads(full.snapshot(i))["vulnerabilities"][j])
                point_timings.append(time.perf_counter_ns()-start)
                if raw!=canonical(snapshots[i]["vulnerabilities"][j]):
                    raise ValueError("Git point replay mismatch")
            # Corrupt one byte in a copy of the packed data and verify-pack
            # against the corresponding index. The trusted original is intact.
            import shutil
            bad=root/"corrupt.git"
            shutil.copytree(full.root,bad)
            pack=next((bad/"objects"/"pack").glob("*.pack"))
            idx=next((bad/"objects"/"pack").glob("*.idx"))
            data=bytearray(pack.read_bytes())
            data[len(data)//2]^=1
            # Git pack files are deliberately read-only. Change permissions
            # on the isolated corruption-test copy, never the real archive.
            import stat
            pack.chmod(pack.stat().st_mode | stat.S_IWUSR)
            pack.write_bytes(data)
            outcome=subprocess.run(["git","--git-dir",str(bad),"verify-pack","-v",str(idx)],
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=full.env)
            if outcome.returncode==0:
                raise ValueError("Git accepted corrupt pack")
            return {"serialized_bytes":full.serialized_bytes,"objects":len(snapshots),
                    "build_ns":build_ns,"archive_sha256":full.archive_sha256,
                    "snapshot_checks":len(snapshots),"prefix_checks":prefix_checks,
                    "corruption_checks":1,"median_snapshot_replay_ns":statistics.median(timings),
                    "point_checks":len(point_timings),
                    "median_record_replay_ns":statistics.median(point_timings),
                    "timing_scope":"persistent cat-file pipe + verified bytes; separate timing block",
                    "git_version":subprocess.check_output(["git","--version"]).decode().strip(),
                    "files":{x.suffix:x.stat().st_size for x in full.files}}
        finally:
            full.close()


def run(cache):
    snapshots=[];receipts=[]
    for pin in PINS:
        data,receipt=load(cache,pin)
        snapshots.append(data);receipts.append(receipt)
    if [r["release"] for r in receipts]!=sorted({r["release"] for r in receipts}):
        raise ValueError("nonmonotone release sequence")
    changes=[]
    prior={}
    for i,data in enumerate(snapshots):
        now={r["cveID"]:sha(canonical(r)) for r in data["vulnerabilities"]}
        changes.append({"release":receipts[i]["release"],"added":len(now.keys()-prior.keys()),
                        "removed":len(prior.keys()-now.keys()),
                        "changed":sum(now[k]!=prior[k] for k in now.keys()&prior.keys()),
                        "unchanged":sum(now[k]==prior[k] for k in now.keys()&prior.keys())})
        prior=now
    controls=delta_controls()
    archives={};stats={}
    modes=("full","records","delta2","delta4","delta8","block32","block128")
    for mode in modes:
        start=time.perf_counter_ns()
        blob=build(snapshots,receipts,mode)
        build_ns=time.perf_counter_ns()-start
        archive=Archive(blob)
        archives[mode]=archive
        for i,data in enumerate(snapshots):
            if archive.snapshot(i)!=canonical(data):
                raise ValueError("historical reconstruction mismatch")
        # Rebuild from only the prefix, then verify equality to full archive's
        # as-of output. This tests retrieval leakage, not model knowledge.
        prefix_checks=0
        for i in range(len(snapshots)):
            prefix=Archive(build(snapshots[:i+1],receipts[:i+1],mode))
            for j in range(i+1):
                if prefix.snapshot(j)!=archive.snapshot(j):
                    raise ValueError("future version changed past result")
                prefix_checks+=1
        corrupted=bytearray(blob)
        key=min(archive.directory)
        pos,size,_=archive.directory[key]
        corrupted[pos+size//2]^=1
        try:
            Archive(bytes(corrupted)).get(key)
        except (ValueError,zlib.error):
            pass
        else:
            raise ValueError("corruption was accepted")
        stats[mode]={"serialized_bytes":len(blob),"objects":len(archive.directory),
                     "build_ns":build_ns,"archive_sha256":sha(blob),
                     "snapshot_checks":len(snapshots),"prefix_checks":prefix_checks,
                     "corruption_checks":1}
    # Fixed hash-selected ordinal queries, same inputs for all architectures.
    # Ordinals are supplied, not CVE-ID search; no hidden lookup index.
    point_queries=[]
    for i,data in enumerate(snapshots):
        order=sorted(range(len(data["vulnerabilities"])),key=lambda j:sha(
            f"qepic-point-v1:{i}:{j}".encode()))
        point_queries.extend((i,j) for j in order[:8])
    point_rows=[]
    for i,j in point_queries:
        expected=canonical(snapshots[i]["vulnerabilities"][j])
        row={"snapshot":i,"ordinal":j}
        shift=len(point_rows)%len(modes)
        for mode in modes[shift:]+modes[:shift]:
            start=time.perf_counter_ns()
            raw=archives[mode].record(i,j)
            row[mode]=time.perf_counter_ns()-start
            if raw!=expected:
                raise ValueError("historical point retrieval mismatch")
        point_rows.append(row)
    for mode in modes:
        stats[mode]["point_checks"]=len(point_rows)
        stats[mode]["median_record_replay_ns"]=statistics.median(r[mode] for r in point_rows)
    timings=[]
    for rep in range(3):
        for i in range(len(snapshots)):
            shift=(rep+i)%len(modes)
            arms=modes[shift:]+modes[:shift]
            row={"snapshot":i,"rep":rep}
            for mode in arms:
                start=time.perf_counter_ns()
                actual=archives[mode].snapshot(i)
                row[mode]=time.perf_counter_ns()-start
                if actual!=canonical(snapshots[i]):
                    raise ValueError("timed reconstruction mismatch")
            timings.append(row)
    for mode in stats:
        stats[mode]["median_snapshot_replay_ns"]=statistics.median(r[mode] for r in timings)
    # Import alongside this script when invoked by the pinned workflow.
    from qepic_merkle import proof_probe,stable_proof_probe
    proofs=proof_probe(snapshots,receipts)
    stable=stable_proof_probe(snapshots,receipts)
    print("QEPIC_STABLE_MERKLE",json.dumps(stable,sort_keys=True),flush=True)
    print("QEPIC_MERKLE",json.dumps(proofs,sort_keys=True),flush=True)
    stats["git_pack"]=git_pack_probe(snapshots,receipts,point_queries)
    return {"scope":"eight exposed public KEV snapshots; canonical catalog reconstruction, no real-world claim inference or cryptographic signature validation",
            "pins":receipts,"changes":changes,"arms":stats,"paired_timings":timings,
            "delta_randomized_controls":controls,"point_timings":point_rows,
            "authenticated_record_proofs":proofs,
            "stable_key_record_proofs":stable,
            "record_versions":sum(r["count"] for r in receipts),
            "storage_reduction":1-stats["records"]["serialized_bytes"]/stats["full"]["serialized_bytes"]}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    result=run(args.cache)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("QEPIC_KEV_HISTORY",json.dumps({k:v for k,v in result.items() if k not in ("paired_timings","point_timings")},sort_keys=True),flush=True)
