#!/usr/bin/env python3
"""R240 Phase 3: genuine external source-archive baselines on shared corpora.

Every arm here is executed, not approximated, and every arm is charged its complete
persistent bytes (payload + index + dictionary + offset tables). Only the *source*
region is compared, because the positional index, ranking ledger and receipt contract
are identical across arms and are measured by the CDG archive rounds; a combined
figure is labelled an experimental composition.

Arms
----
zstd-snap-L6 / zstd-snap-L19   independent per-revision Zstandard frames
zstd-dict-dev / zstd-dict-all  one shared dictionary per corpus, charged in full;
                               "all" trains on the evaluation revisions and is an
                               oracle, not a deployable configuration
git-pack-{D}-{W}-{L}-offline   native `git repack -adf --depth D --window W` with a
                               fixed compression level, parsed from `git verify-pack`
git-pack-{D}-{W}-{L}-seg{S}    bounded-lookback causal variant: the same repack
                               parameters, but each segment of S revisions is packed
                               in its own repository so no arm sees a future revision
xdelta-prev                    VCDIFF against the immediately preceding revision
xdelta-ckpt-{k}                snapshot every k revisions, VCDIFF elsewhere
xdelta-anchors-{budget}        greedy byte-budget anchors, VCDIFF against nearest
                               previous anchor
ckpt-{k}-zstd                  snapshot every k revisions, zstd delta otherwise
cdc-gear / fixed-16k           content-defined / fixed-boundary chunk store with
                               SHA-256 deduplication

Causal versus offline is recorded per arm: `git repack` chooses delta bases with the
whole object population visible, which an online archiver cannot do.
"""
import argparse, collections, hashlib, json, os, random, resource, shutil, statistics, struct, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "round-131"))
sys.path.insert(0, str(ROOT / "experiments" / "round-206"))
sys.path.insert(0, str(ROOT / "experiments" / "round-115"))
import zstandard as zstd  # noqa: E402
from anchor_bench import C, delta_encode, delta_decode  # noqa: E402  (frozen CDG frames)

CORPORA = ("cpython", "bips", "flaskdocs")
XD = Path("/tmp/xdelta/bin/xdelta3")
GEAR_MASK = (1 << 13) - 1   # 8 KiB average
GEAR_MIN, GEAR_MAX = 2048, 32768
FIXED_CHUNK = 16384
SEGMENT = 64
GIT_DEPTHS = (1, 2, 4, 8, 16, 50)
GIT_WINDOWS = (10, 50, 250)
GIT_LEVELS = (1, 6, 9)
CAUSAL_CELLS = [(1, 10, 6), (8, 10, 6), (50, 10, 6), (1, 250, 6), (8, 250, 6), (50, 250, 6)]


# ------------------------------------------------------------------ corpora
def load(corpus):
    if corpus in ("cpython", "bips"):
        import budget_archive as collector
        events, manifest = collector.collect(ROOT / "corpora" / corpus, corpus)
        frozen = json.loads((ROOT / "experiments" / "round-129" / ("results-" + corpus + ".json")).read_text())
        digest = collector.sha(collector.canonical(manifest)).hex()
        if digest != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift " + corpus)
        events = [(p, i, raw) for p, i, raw in events]
    else:
        import corpus as r206
        events, manifest = r206.collect(corpus, ROOT / "corpora" / "flask")
        frozen = json.loads((ROOT / "experiments" / "round-206" / ("results-" + corpus + ".json")).read_text())
        import heldout_archive as h
        digest = h.sha(h.canonical(manifest)).hex()
        if digest != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift " + corpus)
    return events, manifest


def clear(tmp):
    for child in Path(tmp).iterdir():
        shutil.rmtree(child, ignore_errors=True)


def quant(xs):
    if not xs:
        return dict(n=0)
    return dict(n=len(xs), median_us=statistics.median(xs),
                p95_us=sorted(xs)[int(0.95 * (len(xs) - 1))], total_us=sum(xs))


# ------------------------------------------------------------------ arms
def arm_zstd_snapshots(events, level):
    comp = zstd.ZstdCompressor(level=level)
    frames = [comp.compress(raw) for _a, _i, raw in events]
    return dict(payload_bytes=sum(len(f) for f in frames), index_bytes=0, metadata_bytes=0,
                max_depth=0, max_decode_ratio=1.0,
                decoded_bytes=sum(len(raw) for _a, _i, raw in events), decoded_per_request=[])


def arm_zstd_dict(events, train_on_dev, dict_size=112640):
    paths = sorted({a for a, _i, _r in events})
    train = set(paths[0::2] if train_on_dev else paths)
    samples = [raw for a, _i, raw in events if a in train]
    dictionary = zstd.train_dictionary(dict_size, samples)
    comp = zstd.ZstdCompressor(level=6, dict_data=dictionary)
    frames = [comp.compress(raw) for _a, _i, raw in events]
    return dict(payload_bytes=sum(len(f) for f in frames), index_bytes=0,
                metadata_bytes=len(dictionary.as_bytes()),
                dictionary_bytes=len(dictionary.as_bytes()),
                max_depth=0, max_decode_ratio=1.0, decoded_bytes=sum(len(raw) for _a, _i, raw in events),
                trained_on="dev-odd-paths" if train_on_dev else "all-paths-oracle")


def git_env():
    env = dict(os.environ)
    env.update(GIT_AUTHOR_NAME="cdg", GIT_AUTHOR_EMAIL="cdg@local", GIT_COMMITTER_NAME="cdg",
               GIT_COMMITTER_EMAIL="cdg@local")
    return env


def write_blobs(repo, raws):
    """Content-addressed object store: identical contents are one object."""
    ids = {}
    p = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin-paths"],
                       input=("\n".join(str(path) for path, _ in raws) + "\n").encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if p.returncode:
        raise RuntimeError("hash-object " + p.stderr.decode()[-400:])
    for (path, raw), oid in zip(raws, p.stdout.decode().split()):
        expect = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if oid != expect:
            raise RuntimeError("object identity mismatch")
        ids[oid] = raw
    return ids


def pack_once(dirpath, objects, depth, window, level):
    repo = dirpath / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare", str(repo)], check=True, env=git_env())
    files = []
    for k, (oid, raw) in enumerate(sorted(objects.items())):
        p = dirpath / ("obj%06d" % k)
        p.write_bytes(raw)
        files.append((p, raw))
    ids = write_blobs(repo, files)
    for oid, raw in objects.items():
        if oid not in ids:
            raise RuntimeError("object missing from store")
    # `git repack` does not accept --depth/--window in git 2.43, so the documented
    # native knobs are driven through `git pack-objects`, which is what repack calls.
    (repo / "objects" / "pack").mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["git", "-C", str(repo), "-c", "pack.compression=%d" % level,
                        "-c", "core.compression=%d" % level, "pack-objects",
                        "--depth=%d" % depth, "--window=%d" % window,
                        "--no-reuse-delta", "--no-reuse-object", "--non-empty",
                        "objects/pack/pack"],
                       input=("\n".join(sorted(ids)) + "\n").encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if p.returncode:
        raise RuntimeError("pack-objects " + p.stderr.decode()[-400:])
    prune = subprocess.run(["git", "-C", str(repo), "prune-packed"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if prune.returncode:
        raise RuntimeError("prune-packed " + prune.stderr.decode()[-400:])
    packs = list((repo / "objects" / "pack").glob("*.pack"))
    idxs = list((repo / "objects" / "pack").glob("*.idx"))
    if len(packs) != 1 or len(idxs) != 1:
        raise RuntimeError("unexpected pack count")
    loose = subprocess.run(["git", "-C", str(repo), "count-objects", "-v"],
                           stdout=subprocess.PIPE, env=git_env()).stdout.decode()
    loose_count = int(loose.splitlines()[0].split(":")[1])
    if loose_count:
        raise RuntimeError("loose objects remain: " + loose)
    info = {}
    vp = subprocess.run(["git", "-C", str(repo), "verify-pack", "-v", str(idxs[0])],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=git_env())
    if vp.returncode:
        raise RuntimeError("verify-pack " + vp.stderr.decode()[-400:])
    for line in vp.stdout.decode().splitlines():
        parts = line.split()
        if len(parts) >= 5 and len(parts[0]) == 40 and parts[1] == "blob":
            oid, size, inpack = parts[0], int(parts[2]), int(parts[3])
            depthv = int(parts[5]) if len(parts) >= 7 else 0
            base = parts[6] if len(parts) >= 7 else None
            info[oid] = dict(size=size, in_pack=inpack, depth=depthv, base=base)
    # decoded cost = materialized object + every base materialized on the chain
    def chain(oid):
        total, d, cur = 0, 0, oid
        while cur is not None:
            node = info.get(cur)
            if node is None:
                break
            total += node["size"]
            d = max(d, node["depth"])
            cur = node["base"]
        return total, d
    chains = {oid: chain(oid) for oid in info}
    return dict(pack_bytes=packs[0].stat().st_size, idx_bytes=idxs[0].stat().st_size,
                objects=len(info), chains=chains, repo=repo)


def arm_git_offline(events, depth, window, level, tmp):
    objects = {}
    for _a, _i, raw in events:
        objects[hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()] = raw
    d = Path(tempfile.mkdtemp(dir=tmp))
    r = pack_once(d, objects, depth, window, level)
    order = [hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
             for _a, _i, raw in events]
    decoded = [r["chains"][oid][0] for oid in order]
    depths = [r["chains"][oid][1] for oid in order]
    raw_total = sum(len(raw) for _a, _i, raw in events)
    return dict(payload_bytes=r["pack_bytes"], index_bytes=r["idx_bytes"], metadata_bytes=0,
                objects=r["objects"], max_depth=max(depths), mean_depth=statistics.mean(depths),
                decoded_bytes=sum(decoded),
                max_decode_ratio=max(d / max(1, len(raw)) for d, (_a, _i, raw) in zip(decoded, events)),
                causal=False, future_revisions_visible=True)


def arm_git_segmented(events, depth, window, level, tmp, segment=SEGMENT):
    payload = idx = 0
    objects_total = 0
    decoded = []
    depths = []
    for start in range(0, len(events), segment):
        chunk = events[start:start + segment]
        objects = {}
        for _a, _i, raw in chunk:
            objects[hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()] = raw
        d = Path(tempfile.mkdtemp(dir=tmp))
        r = pack_once(d, objects, depth, window, level)
        payload += r["pack_bytes"]
        idx += r["idx_bytes"]
        objects_total += r["objects"]
        for _a, _i, raw in chunk:
            oid = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
            decoded.append(r["chains"][oid][0])
            depths.append(r["chains"][oid][1])
    return dict(payload_bytes=payload, index_bytes=idx, metadata_bytes=0,
                objects=objects_total, max_depth=max(depths), mean_depth=statistics.mean(depths),
                decoded_bytes=sum(decoded),
                max_decode_ratio=max(d / max(1, len(raw)) for d, (_a, _i, raw) in zip(decoded, events)),
                causal=True, future_revisions_visible=False, segment=segment)


def xdelta_encode(raw, base, tmp):
    with tempfile.NamedTemporaryFile(dir=tmp, delete=False) as f:
        f.write(base)
        base_path = f.name
    with tempfile.NamedTemporaryFile(dir=tmp, delete=False) as f:
        f.write(raw)
        raw_path = f.name
    out = raw_path + ".vcdiff"
    p = subprocess.run([str(XD), "-f", "-e", "-s", base_path, raw_path, out],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("xdelta " + p.stderr.decode()[-300:])
    payload = Path(out).read_bytes()
    dec = subprocess.run([str(XD), "-d", "-s", base_path, out, out + ".out"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if dec.returncode or Path(out + ".out").read_bytes() != raw:
        raise RuntimeError("xdelta reconstruction failed")
    for s in (base_path, raw_path, out, out + ".out"):
        Path(s).unlink(missing_ok=True)
    return payload


def arm_xdelta(events, mode, tmp, param=None):
    """VCDIFF arms. Decoded cost is the whole chain the decoder replays, not one hop."""
    by_doc = collections.OrderedDict()
    for a, _i, raw in events:
        by_doc.setdefault(a, []).append(raw)
    frames = []
    decoded = []
    depths = []
    raws = []
    for _a, seq in by_doc.items():
        anchor_at = []
        for i, raw in enumerate(seq):
            base = None
            if mode == "prev" and i:
                base = i - 1
            elif mode == "ckpt":
                base = None if i % param == 0 else i - 1
            elif mode == "anchors" and i:
                anchors = [j for j in range(i) if anchor_at[j] == j]
                for cand in reversed(anchors):
                    if sum(len(seq[j]) for j in range(cand, i + 1)) <= param:
                        base = cand
                        break
            if base is None:
                payload = C.compress(raw)
                anchor_at.append(i)
                depth = 0
            else:
                payload = xdelta_encode(raw, seq[base], tmp)
                anchor_at.append(anchor_at[base])
                depth = i - anchor_at[base]
            start = anchor_at[-1]
            frames.append(len(payload))
            decoded.append(sum(len(seq[j]) for j in range(start, i + 1)))
            depths.append(depth)
            raws.append(len(raw))
    return dict(payload_bytes=sum(frames), index_bytes=0, metadata_bytes=0,
                max_depth=max(depths), mean_depth=statistics.mean(depths),
                decoded_bytes=sum(decoded),
                max_decode_ratio=max(d / max(1, n) for d, n in zip(decoded, raws)),
                causal=True, future_revisions_visible=False)


def arm_ckpt_zstd(events, k, tmp):
    by_doc = collections.OrderedDict()
    for a, _i, raw in events:
        by_doc.setdefault(a, []).append(raw)
    payload = decoded = 0
    depths, raws, ratios = [], [], []
    for _a, seq in by_doc.items():
        hist = []
        for i, raw in enumerate(seq):
            if i % k == 0:
                frame = C.compress(raw)
                depth = 0
                base_bytes = 0
            else:
                frame = delta_encode(raw, seq[i - 1])
                if frame is None:
                    frame = C.compress(raw)
                    depth = 0
                    base_bytes = 0
                else:
                    depth = 1
                    base_bytes = hist[-1][1]
            dec = len(raw) + (len(seq[i - 1]) if depth else 0)
            payload += len(frame)
            decoded += dec
            depths.append(depth)
            raws.append(len(raw))
            ratios.append(dec / max(1, len(raw)))
            hist.append((raw, len(frame)))
    return dict(payload_bytes=payload, index_bytes=0, metadata_bytes=0, max_depth=max(depths),
                decoded_bytes=decoded, causal=True, future_revisions_visible=False,
                max_decode_ratio=max(ratios))


def _gear_table(seed=240):
    x = seed
    table = []
    for _ in range(256):
        x ^= (x << 13) & 0xFFFFFFFFFFFFFFFF
        x ^= x >> 7
        x ^= (x << 17) & 0xFFFFFFFFFFFFFFFF
        table.append(x & 0xFFFFFFFFFFFFFFFF)
    return table


GEAR = _gear_table()


def chunk_cdc(raw):
    out, start, h = [], 0, 0
    for pos, b in enumerate(raw):
        h = ((h << 1) + GEAR[b]) & 0xFFFFFFFFFFFFFFFF
        n = pos + 1 - start
        if n >= GEAR_MIN and ((h & GEAR_MASK) == 0 or n >= GEAR_MAX):
            out.append(raw[start:pos + 1])
            start, h = pos + 1, 0
    if start < len(raw):
        out.append(raw[start:])
    return out


def chunk_fixed(raw, size=FIXED_CHUNK):
    return [raw[i:i + size] for i in range(0, len(raw), size)] or [b""]


def arm_content_defined(events, chunker):
    store = bytearray()
    index = {}
    per_rev = []
    for _a, _i, raw in events:
        ids = []
        for chunk in chunker(raw):
            key = hashlib.sha256(chunk).digest()
            if key not in index:
                index[key] = (len(store), len(chunk))
                store += chunk
            ids.append(key)
        per_rev.append(ids)
    # Persistent index encoding: 32-byte key, 8-byte offset, 4-byte length per chunk,
    # plus 4-byte id per revision chunk reference.
    idmap = {key: n for n, key in enumerate(index)}
    idx = bytearray()
    for key, (off, size) in index.items():
        idx += key + struct.pack(">QI", off, size)
    refs = bytearray()
    for ids in per_rev:
        refs += struct.pack(">I", len(ids))
        for key in ids:
            refs += struct.pack(">I", idmap[key])
    store_z = zstd.ZstdCompressor(level=6).compress(bytes(store))
    decoded = []
    raws = []
    for ids, (_a, _i, raw) in zip(per_rev, events):
        decoded.append(sum(index[k][1] for k in ids))
        raws.append(len(raw))
    return dict(payload_bytes=len(store_z), index_bytes=len(idx) + len(refs), metadata_bytes=0,
                chunk_store_uncompressed=len(store), chunks=len(index),
                max_depth=0, decoded_bytes=sum(decoded),
                max_decode_ratio=max(d / max(1, n) for d, n in zip(decoded, raws)),
                causal=True, future_revisions_visible=False)


# ------------------------------------------------------------------ driver
def run(corpus, out):
    events, manifest = load(corpus)
    raw_bytes = sum(len(raw) for _a, _i, raw in events)
    print("CORPUS %s revisions=%d documents=%d raw=%d" %
          (corpus, len(events), len(manifest["retained_paths"]), raw_bytes), flush=True)
    arms = {}
    tmp = Path(tempfile.mkdtemp(prefix="r240-codecs-"))
    try:
        for level in (6, 19):
            t = time.perf_counter()
            r = arm_zstd_snapshots(events, level)
            arms["zstd-snap-L%d" % level] = dict(r, encode_s=time.perf_counter() - t,
                                                 causal=True, future_revisions_visible=False)
            print("ARM zstd-snap-L%d %d" % (level, r["payload_bytes"]), flush=True)
        for dev in (True, False):
            t = time.perf_counter()
            r = arm_zstd_dict(events, dev)
            arms["zstd-dict-%s" % ("dev" if dev else "all")] = dict(
                r, encode_s=time.perf_counter() - t, causal=dev, future_revisions_visible=not dev)
            print("ARM zstd-dict-%s %d" % ("dev" if dev else "all", r["payload_bytes"]), flush=True)
        for depth in GIT_DEPTHS:
            for window in GIT_WINDOWS:
                for level in GIT_LEVELS:
                    name = "git-pack-d%d-w%d-l%d" % (depth, window, level)
                    t = time.perf_counter()
                    r = arm_git_offline(events, depth, window, level, tmp)
                    arms[name] = dict(r, encode_s=time.perf_counter() - t)
                    print("ARM %-22s pack=%d idx=%d depth=%d maxdec=%.2f" %
                          (name, r["payload_bytes"], r["index_bytes"], r["max_depth"],
                           r["max_decode_ratio"]), flush=True)
                    clear(tmp)
        for depth, window, level in CAUSAL_CELLS:
            name = "git-pack-d%d-w%d-l%d-seg%d" % (depth, window, level, SEGMENT)
            t = time.perf_counter()
            r = arm_git_segmented(events, depth, window, level, tmp)
            arms[name] = dict(r, encode_s=time.perf_counter() - t)
            print("ARM %-26s pack=%d maxdec=%.2f" % (name, r["payload_bytes"], r["max_decode_ratio"]),
                  flush=True)
            clear(tmp)
        if XD.exists():
            xd_version = subprocess.run([str(XD), "-V"], stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT).stdout.decode().strip()
            for name, mode, param in (("xdelta-prev", "prev", None),
                                      ("xdelta-ckpt-5", "ckpt", 5),
                                      ("xdelta-ckpt-20", "ckpt", 20),
                                      ("xdelta-anchors-1.0x", "anchors", None)):
                t = time.perf_counter()
                if mode == "anchors":
                    budget = int(1.0 * raw_bytes / max(1, len(manifest["retained_paths"])))
                    r = arm_xdelta(events, mode, tmp, budget)
                else:
                    r = arm_xdelta(events, mode, tmp, param)
                arms[name] = dict(r, encode_s=time.perf_counter() - t)
                print("ARM %-22s payload=%d maxdec=%.2f depth=%d" %
                      (name, r["payload_bytes"], r["max_decode_ratio"], r["max_depth"]), flush=True)
                clear(tmp)
        else:
            xd_version = None
        for k in (1, 2, 4, 8):
            name = "ckpt-%d-zstd" % k
            t = time.perf_counter()
            r = arm_ckpt_zstd(events, k, tmp)
            arms[name] = dict(r, encode_s=time.perf_counter() - t)
            print("ARM %-22s payload=%d maxdec=%.2f" % (name, r["payload_bytes"], r["max_decode_ratio"]),
                  flush=True)
        for name, chunker in (("cdc-gear", chunk_cdc), ("fixed-16k", chunk_fixed)):
            t = time.perf_counter()
            r = arm_content_defined(events, chunker)
            arms[name] = dict(r, encode_s=time.perf_counter() - t)
            print("ARM %-22s store=%d idx=%d chunks=%d" %
                  (name, r["payload_bytes"], r["index_bytes"], r["chunks"]), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, arm in arms.items():
        arm["total_source_bytes"] = arm["payload_bytes"] + arm["index_bytes"] + arm["metadata_bytes"]
        arm["bytes_per_raw"] = arm["total_source_bytes"] / raw_bytes
        arm["mean_decode_ratio"] = arm["decoded_bytes"] / raw_bytes
    result = dict(round=240, phase=3, corpus=corpus, revisions=len(events),
                  documents=len(manifest["retained_paths"]), raw_bytes=raw_bytes,
                  manifest_sha256=manifest.get("manifest_sha256"),
                  xdelta_version=xd_version, segment=SEGMENT,
                  git_version=subprocess.run(["git", "--version"], stdout=subprocess.PIPE).stdout.decode().strip(),
                  arms=arms,
                  limits=["source region only: the positional index, ledger, receipts and provenance are identical across arms and are not re-measured here",
                          "git repack chooses bases with the whole object population visible; the -seg arms bound the lookback to %d revisions and are a causal approximation, not git's fetch behaviour" % SEGMENT,
                          "git object identity deduplicates identical contents, which is charged as git's own behaviour",
                          "xdelta arms charge each VCDIFF payload; no secondary index is needed because dependencies are recorded per revision",
                          "content-defined and fixed-chunk arms charge a compressed chunk store plus a 44-byte-per-chunk index and 4-byte revision references",
                          "timings are single-process descriptive measurements"])
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", choices=CORPORA, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    run(args.corpus, args.out)


if __name__ == "__main__":
    main()
