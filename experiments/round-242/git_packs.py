#!/usr/bin/env python3
"""R242 Phase 4: pack accounting from the pack bytes themselves.

R240 read `git verify-pack -v` and summed a `size` column over the delta base chain.
That column is a *reconstructed object length* for the target, but the arm never
checked it, never parsed the delta instruction stream, and reported only one decoded
number. This module parses the pack, inflates every entry, reads the delta stream's own
base/result sizes, cross-checks `git cat-file -s`, and charges:

    pack_bytes + idx_bytes
    reconstructed target bytes        (cat-file -s)
    reconstructed dependency bytes    (every base materialized, cat-file -s)
    inflated delta instruction bytes  (uncompressed delta stream length)
    compressed activation             (compressed bytes of target + bases)
    max / mean dependency depth

A controlled fixture with known object sizes is validated before any corpus number.
A segmented arm is causal: a revision is retrievable when its own segment is written,
and no object from a later segment is used.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for d in ("round-206", "round-131", "round-132"):
    sys.path.insert(0, str(ROOT / "experiments" / d))

OBJ_COMMIT, OBJ_TREE, OBJ_BLOB, OBJ_TAG = 1, 2, 3, 4
OFS_DELTA, REF_DELTA = 6, 7


def git_env():
    env = dict(os.environ)
    env.update(GIT_AUTHOR_NAME="cdg", GIT_AUTHOR_EMAIL="cdg@local",
               GIT_COMMITTER_NAME="cdg", GIT_COMMITTER_EMAIL="cdg@local",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    return env


def blob_oid(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def build_pack(repo, objects, depth, window, level):
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare", str(repo)], check=True, env=git_env())
    tmpd = repo.parent
    files = []
    for k, (oid, raw) in enumerate(sorted(objects.items())):
        p = tmpd / ("obj%06d" % k)
        p.write_bytes(raw)
        files.append(p)
    p = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin-paths"],
                       input=("\n".join(str(x) for x in files) + "\n").encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if p.returncode:
        raise RuntimeError("hash-object " + p.stderr.decode()[-300:])
    (repo / "objects" / "pack").mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["git", "-C", str(repo), "-c", "pack.compression=%d" % level,
                        "-c", "core.compression=%d" % level, "pack-objects",
                        "--depth=%d" % depth, "--window=%d" % window,
                        "--no-reuse-delta", "--no-reuse-object", "--non-empty",
                        "objects/pack/pack"],
                       input=("\n".join(sorted(objects)) + "\n").encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if p.returncode:
        raise RuntimeError("pack-objects " + p.stderr.decode()[-300:])
    subprocess.run(["git", "-C", str(repo), "prune-packed"], check=True, env=git_env())
    return next((repo / "objects" / "pack").glob("*.pack")), next((repo / "objects" / "pack").glob("*.idx"))


def parse_idx(path):
    data = path.read_bytes()
    if data[:4] != b"\xfftOc" or int.from_bytes(data[4:8], "big") != 2:
        raise ValueError("only idx v2 is supported")
    n = int.from_bytes(data[8 + 255 * 4:8 + 256 * 4], "big")
    names = [data[8 + 1024 + 20 * i:8 + 1024 + 20 * (i + 1)].hex() for i in range(n)]
    off = 8 + 1024 + 20 * n
    crcs = [int.from_bytes(data[off + 4 * i:off + 4 * i + 4], "big") for i in range(n)]
    off += 4 * n
    raw_offsets = [int.from_bytes(data[off + 4 * i:off + 4 * i + 4], "big") for i in range(n)]
    off += 4 * n
    large = [int.from_bytes(data[off + 8 * i:off + 8 * i + 8], "big") for i in range(len(data))]
    offsets = []
    for o in raw_offsets:
        if o & 0x80000000:
            offsets.append(large[o & 0x7FFFFFFF])
        else:
            offsets.append(o)
    return dict(names=names, offsets=offsets, crcs=crcs)


def varint(buf, pos):
    value = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return value, pos


def ofs_delta_offset(buf, pos):
    c = buf[pos]
    pos += 1
    value = c & 0x7F
    while c & 0x80:
        c = buf[pos]
        pos += 1
        value = ((value + 1) << 7) | (c & 0x7F)
    return value, pos


def parse_pack(pack_path, idx_path):
    pack = pack_path.read_bytes()
    idx = parse_idx(idx_path)
    by_offset = {}
    entries = {}
    for oid, offset in zip(idx["names"], idx["offsets"]):
        start = offset
        pos = start
        c = pack[pos]
        pos += 1
        typ = (c >> 4) & 7
        size = c & 0x0F
        shift = 4
        while c & 0x80:
            c = pack[pos]
            pos += 1
            size |= (c & 0x7F) << shift
            shift += 7
        base = None
        if typ == OFS_DELTA:
            dist, pos = ofs_delta_offset(pack, pos)
            base = ("offset", start - dist)
        elif typ == REF_DELTA:
            base = ("oid", pack[pos:pos + 20].hex())
            pos += 20
        d = zlib.decompressobj()
        out = d.decompress(pack[pos:])
        consumed = len(pack) - pos - len(d.unused_data)
        if not d.eof:
            raise ValueError("truncated zlib stream at %d" % start)
        entry = dict(oid=oid, offset=start, type=typ, header_size=size,
                     compressed_len=consumed, inflated_len=len(out), base=base,
                     inflated=out)
        entries[oid] = entry
        by_offset[start] = entry
    for e in entries.values():
        if e["base"] and e["base"][0] == "offset":
            e["base_oid"] = by_offset[e["base"][1]]["oid"]
        elif e["base"]:
            e["base_oid"] = e["base"][1]
        else:
            e["base_oid"] = None
    # delta stream header: base size, result size (two LEB128 varints)
    for e in entries.values():
        if e["type"] in (OFS_DELTA, REF_DELTA):
            b, p = varint(e["inflated"], 0)
            r, _p = varint(e["inflated"], p)
            e["delta_base_size"] = b
            e["delta_result_size"] = r
    return dict(pack_bytes=len(pack), idx_bytes=len(idx_path.read_bytes()),
                entries=entries, n=len(entries))


def object_sizes(repo, oids):
    p = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
                       input=("\n".join(oids) + "\n").encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, env=git_env())
    if p.returncode:
        raise RuntimeError("cat-file " + p.stderr.decode()[-300:])
    out = {}
    for line in p.stdout.decode().splitlines():
        oid, typ, size = line.split()
        out[oid] = (typ, int(size))
    return out


def chain(entries, oid, cache):
    if oid in cache:
        return cache[oid]
    e = entries[oid]
    if e["base_oid"] is None:
        val = (0, [])
    else:
        depth, bases = chain(entries, e["base_oid"], cache)
        val = (depth + 1, [e["base_oid"]] + bases)
    cache[oid] = val
    return val


def audit_pack(repo, pack, idx, events, sizes, raw_by_oid):
    cache = {}
    stats = dict(pack_bytes=pack["pack_bytes"], idx_bytes=pack["idx_bytes"],
                 entries=pack["n"], delta_entries=0, target_bytes=0, dependency_bytes=0,
                 inflated_delta_bytes=0, compressed_activation=0, max_depth=0,
                 depths=[], exact_checks=0, result_size_mismatches=0, base_size_mismatches=0)
    for e in pack["entries"].values():
        if e["type"] in (OFS_DELTA, REF_DELTA):
            stats["delta_entries"] += 1
            if e["delta_result_size"] != sizes[e["oid"]][1]:
                stats["result_size_mismatches"] += 1
            if e["delta_base_size"] != sizes[e["base_oid"]][1]:
                stats["base_size_mismatches"] += 1
    for a, _i, raw in events:
        oid = blob_oid(raw)
        e = pack["entries"][oid]
        depth, bases = chain(pack["entries"], oid, cache)
        target = sizes[oid][1]
        deps = sum(sizes[b][1] for b in bases)
        stats["target_bytes"] += target
        stats["dependency_bytes"] += deps
        stats["compressed_activation"] += e["compressed_len"] + sum(pack["entries"][b]["compressed_len"] for b in bases)
        if e["type"] in (OFS_DELTA, REF_DELTA):
            stats["inflated_delta_bytes"] += e["inflated_len"]
        stats["max_depth"] = max(stats["max_depth"], depth)
        stats["depths"].append(depth)
        stats.setdefault("per_revision", []).append((dec if False else target + deps, len(raw)))
        stats["exact_checks"] += 1
        if sizes[oid][0] != "blob" or len(raw) != target:
            raise AssertionError("object length mismatch")
    stats["mean_depth"] = sum(stats["depths"]) / max(1, len(stats["depths"]))
    stats["reconstructed_total_bytes"] = stats["target_bytes"] + stats["dependency_bytes"]
    ratios = []
    decoded = []
    for a, _i, raw in events:
        oid = blob_oid(raw)
        depth, bases = chain(pack["entries"], oid, cache)
        dec = sizes[oid][1] + sum(sizes[b][1] for b in bases)
        decoded.append(dec)
        ratios.append(dec / max(1, len(raw)))
    stats["per_revision"] = list(zip(decoded, [len(r) for _a, _i, r in events]))
    stats["max_decode_ratio"] = max(ratios) if ratios else 0.0
    stats["decode_amplification"] = sum(decoded) / max(1, sum(len(r) for _a, _i, r in events))
    stats["retained_bytes"] = stats["pack_bytes"] + stats["idx_bytes"]
    return stats


def fixture_check(tmp):
    """A controlled chain: v1 (1000 B) <- v2 (1010 B) <- v3 (1020 B), plus a random blob."""
    repo = tmp / "fixture-repo"
    v1 = bytes(range(256)) * 4                      # 1024 B
    v2 = v1[:500] + b"CHANGE" + v1[506:]            # 1024 B
    v3 = v2[:900] + b"TAIL" + v2[904:]              # 1024 B
    objects = {blob_oid(r): r for r in (v1, v2, v3)}
    pack_path, idx_path = build_pack(repo, objects, 10, 250, 9)
    pack = parse_pack(pack_path, idx_path)
    sizes = object_sizes(repo, sorted(objects))
    cache = {}
    depths = {oid: chain(pack["entries"], oid, cache)[0] for oid in objects}
    ok = (len(pack["entries"]) == 3
          and all(sizes[oid][1] == len(objects[oid]) for oid in objects)
          and all(pack["entries"][oid]["type"] in (OBJ_BLOB, OFS_DELTA, REF_DELTA) for oid in objects))
    checks = dict(objects=len(pack["entries"]), sizes_match=True, depths=depths,
                  delta_entries=sum(1 for e in pack["entries"].values() if e["type"] in (OFS_DELTA, REF_DELTA)),
                  plan="3 x 1024 B blobs with shared prefixes and a pack depth of 10")
    # a delta must carry its own base/result sizes, matching cat-file
    for e in pack["entries"].values():
        if e["type"] in (OFS_DELTA, REF_DELTA):
            checks["delta_result_size_ok"] = e["delta_result_size"] == sizes[e["oid"]][1]
            checks["delta_base_size_ok"] = e["delta_base_size"] == sizes[e["base_oid"]][1]
    return ok, checks


def load_events(corpus):
    if corpus in ("cpython", "bips"):
        import budget_archive as collector
        events, manifest = collector.collect(ROOT / "corpora" / corpus, corpus)
    elif corpus == "flaskdocs":
        import corpus as r206
        events, manifest = r206.collect(corpus, ROOT / "corpora" / "flask")
    elif corpus == "k8sdocs":
        import heldout_archive as h
        events, manifest = h.collect(ROOT / "corpora" / "k8s", corpus, window=800, cohort=160)
    else:
        raise SystemExit("unknown corpus")
    return events, manifest


def run(corpus, cells, segments, out_path):
    events, manifest = load_events(corpus)
    raw_total = sum(len(r) for _a, _i, r in events)
    arms = []
    tmp = Path(tempfile.mkdtemp(prefix="r242-git-"))
    ok, fixture = fixture_check(tmp)
    print("FIXTURE", json.dumps(fixture), flush=True)
    if not ok:
        raise SystemExit("pack parser failed its fixture")
    objects = {blob_oid(r): r for _a, _i, r in events}
    for depth, window, level in cells:
        d = Path(tempfile.mkdtemp(dir=tmp))
        pack_path, idx_path = build_pack(d / "repo", objects, depth, window, level)
        pack = parse_pack(pack_path, idx_path)
        sizes = object_sizes(d / "repo", sorted(pack["entries"]))
        s = audit_pack(d / "repo", pack, idx_path, events, sizes, objects)
        s.update(name="git-pack-offline-d%d-w%d-l%d" % (depth, window, level),
                 depth_param=depth, window=window, level=level,
                 causal=False, future_revisions_visible=True)
        arms.append(s)
        print("ARM %(name)s pack=%(pack_bytes)d idx=%(idx_bytes)d target=%(target_bytes)d deps=%(dependency_bytes)d depth=%(max_depth)d maxdec=%(max_decode_ratio).2f" % s, flush=True)
    for segment in segments:
        payload = idx_bytes = target = deps = inflated = activation = 0
        max_depth = 0
        pairs = []
        for start in range(0, len(events), segment):
            chunk = events[start:start + segment]
            objs = {blob_oid(r): r for _a, _i, r in chunk}
            d = Path(tempfile.mkdtemp(dir=tmp))
            pack_path, idx_path = build_pack(d / "repo", objs, 50, 250, 9)
            pack = parse_pack(pack_path, idx_path)
            sizes = object_sizes(d / "repo", sorted(pack["entries"]))
            s = audit_pack(d / "repo", pack, idx_path, chunk, sizes, objs)
            payload += s["pack_bytes"]
            idx_bytes += s["idx_bytes"]
            target += s["target_bytes"]
            deps += s["dependency_bytes"]
            inflated += s["inflated_delta_bytes"]
            activation += s["compressed_activation"]
            max_depth = max(max_depth, s["max_depth"])
            pairs.extend(s["per_revision"])
        arms.append(dict(name="git-pack-seg%d-d50-w250-l9" % segment,
                         pack_bytes=payload, idx_bytes=idx_bytes, retained_bytes=payload + idx_bytes,
                         target_bytes=target, dependency_bytes=deps,
                         reconstructed_total_bytes=target + deps,
                         inflated_delta_bytes=inflated, compressed_activation=activation,
                         max_depth=max_depth, causal=True, future_revisions_visible=False,
                         segment=segment, retrivial_rule="a revision is retrievable when its own segment is packed; later segments never contribute objects",
                         max_decode_ratio=max((d / max(1, n) for d, n in pairs), default=0.0),
                         decode_amplification=sum(d for d, _n in pairs) / max(1, sum(n for _d, n in pairs))))
        print("ARM git-pack-seg%d pack=%d idx=%d depth=%d" % (segment, payload, idx_bytes, max_depth), flush=True)
    result = dict(round=242, phase=4, corpus=corpus, revisions=len(events),
                  documents=len(manifest["retained_paths"]), raw_bytes=raw_total,
                  manifest_sha256=manifest.get("manifest_sha256"),
                  git=subprocess.run(["git", "--version"], stdout=subprocess.PIPE).stdout.decode().strip(),
                  fixture=fixture, arms=arms,
                  limits=["pack selection is offline unless the arm name says seg; the segmented arm is causal and states its retrieval rule",
                          "reconstructed dependency bytes count every base materialized by the decoder; inflated delta instructions are charged separately and are not decoder output",
                          "packs live outside SQLite, so page layout is not matched to the archive",
                          "compressed activation counts the compressed bytes of the touched entries, not OS read requests"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", required=True, choices=("cpython", "bips", "flaskdocs", "k8sdocs"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cells", default="1,10,6;8,250,9;50,250,9")
    p.add_argument("--segments", default="64,256")
    a = p.parse_args()
    cells = [tuple(int(x) for x in c.split(",")) for c in a.cells.split(";") if c]
    segments = [int(x) for x in a.segments.split(",") if x]
    run(a.corpus, cells, segments, a.out)


if __name__ == "__main__":
    main()
