"""R307: bounded source reconstruction for the R292 archive.

R292 stores one outer zstd frame over a container of individually compressed
source records, and ``Archive.sources()`` decompresses the whole outer section
and *every* inner frame before a single excerpt can be read.  That is not bounded
selective access.  This module keeps the raw source bytes and provenance fixed
and compares independent, seekable and bounded-dependency representations:

``r292_bundle``      the current double-compressed bundle (whole-section read).
``independent``      one compressed frame per record plus a byte directory;
                     an excerpt reads exactly one frame.
``seekable``         same as independent with explicit offset/size/length
                     directory entries (the directory is charged).
``shared_dict``      one trained Zstandard dictionary shared by every record and
                     retained once; dependency depth 1 (the dictionary).
``bounded_delta``    keyframe every K revisions, other revisions compressed with
                     the previous raw revision as dictionary; an excerpt decodes
                     at most K-1 parents (explicit maximum dependency depth).
``git_pack``         the same raw bytes committed in order to a real Git
                     repository and packed with ``git gc`` (external control).

For each: total stored bytes, the compressed bytes actually read for one excerpt,
the decompressor output, the number of frames decoded, maximum dependency depth
and excerpt latency (paired, counterbalanced repetitions).  An excerpt is a
whole revision here; partial-range projection is measured as the byte count that
would be read, not claimed as a working reader.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for _p in (HERE.parent / "round-292", HERE.parent / "round-290",
           HERE.parent / "round-268", HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common292 as C  # noqa: E402
import qcodec as Q  # noqa: E402
import zstandard as zstd  # noqa: E402

KEYFRAME_EVERY = 8


def uvarint(n):
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def read_uvarint(buf, i):
    n = shift = 0
    while True:
        b = buf[i]
        i += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, i
        shift += 7


def frame(raw, dict_data=None):
    c = zstd.ZstdCompressor(level=3, dict_data=dict_data) if dict_data else \
        zstd.ZstdCompressor(level=3)
    return c.compress(raw)


def decompress(data, dict_data=None):
    d = zstd.ZstdDecompressor(dict_data=dict_data) if dict_data else \
        zstd.ZstdDecompressor()
    return d.decompress(data)


def container(frames):
    """Directory (raw len, compressed len) + concatenated frames."""
    out = bytearray()
    Q.put_varint(out, len(frames))
    for raw_len, data in frames:
        Q.put_varint(out, raw_len)
        Q.put_varint(out, len(data))
    directory = len(out)
    for _raw_len, data in frames:
        out += data
    return bytes(out), directory


class Store:
    def __init__(self, blob, frames, directory):
        self.blob = blob
        self.frames = frames          # [(raw_len, data, deps)]
        self.total_bytes = len(blob)
        self.directory_bytes = directory
        self.offsets = []
        i = 0
        n, i = read_uvarint(blob, i)
        meta = []
        for _ in range(n):
            raw_len, i = read_uvarint(blob, i)
            clen, i = read_uvarint(blob, i)
            meta.append((raw_len, clen))
        pos = i
        for raw_len, clen in meta:
            self.offsets.append((pos, clen, raw_len))
            pos += clen

    def excerpt(self, k, dict_data=None, chain=None):
        """Read and decode exactly the frames needed for record ``k``."""
        if chain is not None:
            todo = chain(k)
        else:
            todo = [k]
        out = None
        read = 0
        produced = 0
        for j in todo:
            off, clen, _raw = self.offsets[j]
            data = self.blob[off:off + clen]
            read += clen
            prev = None
            if j > 0 and dict_data is None and self.frames[j][2] == "prev":
                prev = out
            out = decompress(data, dict_data or (zstd.ZstdCompressionDict(prev)
                                                 if prev else None))
            produced += len(out)
        return out, read, produced, len(todo)


def r292_bundle(raws):
    body = bytearray()
    Q.put_varint(body, len(raws))
    for raw in raws:
        f = Q.pack(raw)
        Q.put_varint(body, len(f))
        body += f
    return Q.pack(bytes(body))


def build_variants(raws):
    n = len(raws)
    out = {}

    # current R292 representation: one outer frame over all inner frames
    bundle = r292_bundle(raws)
    out["r292_bundle"] = {
        "total_bytes": len(bundle),
        "directory_bytes": 0,
        "excerpt_frames": n,
        "excerpt_read_bytes": len(bundle),
        "excerpt_output_bytes": sum(len(r) for r in raws),
        "max_dependency_depth": 0,
        "kind": "whole-section decompression, no selective access",
    }

    # independent frames + directory
    frames = [(len(r), frame(r)) for r in raws]
    blob, directory = container(frames)
    store = Store(blob, [(l, d, None) for l, d in frames], directory)
    out["independent"] = {
        "total_bytes": store.total_bytes,
        "directory_bytes": directory,
        "max_dependency_depth": 0,
        "kind": "one frame per record, directory-addressed",
    }

    # seekable: identical bytes to independent; offsets are already recorded
    out["seekable"] = dict(out["independent"], kind="same bytes, random-access "
                                                  "directory (no whole-section read)")

    # shared dictionary
    samples = [r for r in raws]
    dict_bytes = zstd.train_dictionary(112640, samples).as_bytes()
    ddata = zstd.ZstdCompressionDict(dict_bytes)
    dframes = [(len(r), frame(r, ddata)) for r in raws]
    dblob, ddir = container(dframes)
    dstore = Store(dblob, [(l, d, "dict") for l, d in dframes], ddir)
    out["shared_dict"] = {
        "total_bytes": dstore.total_bytes + len(dict_bytes),
        "directory_bytes": ddir,
        "dictionary_bytes": len(dict_bytes),
        "max_dependency_depth": 1,
        "kind": "one retained dictionary; each excerpt reads one frame",
    }

    # bounded delta chain with keyframes
    kframes = []
    deps = []
    for i, raw in enumerate(raws):
        if i % KEYFRAME_EVERY == 0:
            kframes.append((len(raw), frame(raw)))
            deps.append(None)
        else:
            prev = zstd.ZstdCompressionDict(raws[i - 1])
            kframes.append((len(raw), frame(raw, prev)))
            deps.append("prev")
    kblob, kdir = container(kframes)
    kstore = Store(kblob, [(l, d, dep) for (l, d), dep in zip(kframes, deps)],
                   kdir)

    def chain(k):
        kf = (k // KEYFRAME_EVERY) * KEYFRAME_EVERY
        return list(range(kf, k + 1))

    out["bounded_delta"] = {
        "total_bytes": len(kblob),
        "directory_bytes": kdir,
        "keyframe_every": KEYFRAME_EVERY,
        "max_dependency_depth": KEYFRAME_EVERY - 1,
        "kind": "keyframe + previous-revision dictionaries, bounded depth",
    }

    # git packfile over the identical bytes, in the same order
    tmp = tempfile.mkdtemp()
    repo = Path(tmp) / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo)]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["config", "user.email", "r307@example.invalid"], check=True)
    subprocess.run(git + ["config", "user.name", "r307"], check=True)
    t0 = time.perf_counter()
    commits = []
    for i, raw in enumerate(raws):
        (repo / "doc").write_bytes(raw)
        subprocess.run(git + ["add", "doc"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "rev %d" % i], check=True)
        commits.append(subprocess.run(git + ["rev-parse", "HEAD"], check=True,
                                      capture_output=True, text=True).stdout.strip())
    subprocess.run(git + ["gc", "-q", "--prune=now"], check=True)
    git_build = time.perf_counter() - t0
    pack = list((repo / ".git" / "objects" / "pack").glob("*.pack"))
    pack_bytes = sum(p.stat().st_size for p in pack) + sum(
        p.stat().st_size for p in (repo / ".git" / "objects" / "pack").glob("*.idx"))
    out["git_pack"] = {
        "total_bytes": pack_bytes, "directory_bytes": 0,
        "max_dependency_depth": None,
        "build_seconds": git_build,
        "kind": "git gc over identical revision bytes (whole repository pack)",
        "pack_files": [p.name for p in pack],
    }

    return out, store, kstore, dstore, bundle, chain, ddata, raws, commits, repo


def run(history="europe", reps=5):
    hist = C.load("tz-64", only=[history])[0]
    raws = [v["raw"] for v in hist["versions"]] + [hist["ref_raw"]]
    print("  [r307] %s records=%d raw=%d bytes"
          % (history, len(raws), sum(len(r) for r in raws)), flush=True)
    out, store, kstore, dstore, bundle, chain, ddata, raws, commits, repo = \
        build_variants(raws)
    # the bundle length must equal the archive's own sources section
    base = None
    try:
        import json
        rec = json.loads((ROOT / "research" / "round-292" / "raw" /
                          "r304-matched-europe.json").read_text())
        base = rec["histories"][0]["matched_sections"]["source_bytes"]
    except Exception:
        base = None
    out["r292_bundle"]["archive_source_section_bytes"] = base
    out["r292_bundle"]["matches_archive"] = (base == out["r292_bundle"]["total_bytes"]
                                             if base else None)

    # excerpt latency, paired and counterbalanced over record positions
    picks = [5, 17, 33, 40, min(61, len(raws) - 1)]

    def bundle_excerpt(_k):
        body, _ = Q.unpack(bundle)
        i = 0
        n, i = read_uvarint(body, i)
        got = []
        for _ in range(n):
            ln, i = read_uvarint(body, i)
            got.append(Q.unpack(body[i:i + ln])[0])
            i += ln
        return got[_k], len(bundle), sum(len(x) for x in got), n

    fns = {
        "r292_bundle": bundle_excerpt,
        "independent": lambda k: store.excerpt(k),
        "seekable": lambda k: store.excerpt(k),
        "shared_dict": lambda k: dstore.excerpt(k, ddata),
        "bounded_delta": lambda k: kstore.excerpt(k, chain=chain),
    }
    for name, info in out.items():
        info["excerpt_latency_ms"] = None
    samples = C.counterbalanced(fns, picks, reps=reps)
    for name, vals in samples.items():
        out[name]["excerpt_latency_ms"] = C.qstats([v * 1000 for v in vals])

    # actual per-excerpt read/output/work for the declared path
    for name in ("r292_bundle", "independent", "seekable", "shared_dict",
                 "bounded_delta"):
        k = 40
        if name == "r292_bundle":
            _raw, read, produced, nframes = bundle_excerpt(k)
        elif name == "shared_dict":
            _raw, read, produced, nframes = dstore.excerpt(k, ddata)
        elif name == "bounded_delta":
            _raw, read, produced, nframes = kstore.excerpt(k, chain=chain)
        else:
            _raw, read, produced, nframes = store.excerpt(k)
        out[name]["excerpt_read_bytes"] = read
        out[name]["excerpt_output_bytes"] = produced
        out[name]["excerpt_frames"] = nframes
        out[name]["excerpt_ratio_of_record"] = read / max(1, len(raws[k]))

    # exactness of every excerpt, independent of the container
    wrong = 0
    for k in range(len(raws)):
        for name, fn in (("r292_bundle", bundle_excerpt),
                         ("independent", lambda k: store.excerpt(k)),
                         ("shared_dict", lambda k: dstore.excerpt(k, ddata)),
                         ("bounded_delta", lambda k: kstore.excerpt(k, chain=chain))):
            raw = fn(k)[0]
            if raw != raws[k]:
                wrong += 1
    out["exact"] = {"records": len(raws), "wrong": wrong}

    # git excerpt latency (external process; reported separately)
    ts = []
    for rep in range(reps):
        seq = picks if rep % 2 == 0 else list(reversed(picks))
        for k in seq:
            t0 = time.perf_counter()
            got = subprocess.run(["git", "-C", str(repo), "show",
                                  "%s:doc" % commits[k]], capture_output=True)
            ts.append((time.perf_counter() - t0) * 1000.0)
            if got.stdout != raws[k]:
                wrong += 1
    out["git_pack"]["excerpt_latency_ms"] = C.qstats(ts)
    out["git_pack"]["excerpt_read_bytes"] = out["git_pack"]["total_bytes"]
    out["git_pack"]["excerpt_output_bytes"] = sum(len(r) for r in raws)
    out["exact"]["wrong"] = wrong
    out["exact"]["git_checked"] = True
    # partial-range projection: bytes that must be read for a byte range of a
    # record under each representation (frame granularity, stated not claimed)
    out["partial_range"] = {
        "r292_bundle": out["r292_bundle"]["total_bytes"],
        "independent_frame_atomic": "whole frame of the record",
        "note": "no representation here projects a compressed byte range; a "
                "range read costs its containing frame",
    }
    out["provenance"] = "raw bytes and revision order identical to the R292 " \
                        "archive; git pack is the same bytes committed in order"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", default="europe")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--out", default="r307-sources.json")
    args = ap.parse_args()
    path = C.write_json(args.out, {"result": run(args.history, args.reps)})
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
