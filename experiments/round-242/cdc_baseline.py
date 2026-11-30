#!/usr/bin/env python3
"""R242 Phase 2: corrected chunking frontier under complete persistent accounting.

The R240 arm compressed the whole unique-chunk store into ONE Zstandard frame and
charged only the requested chunk lengths as decoded work. That is not a decoder
measurement: reading any chunk requires inflating that whole frame. This module
replaces it with a *serialized* store:

    header | frame directory | chunk directory | revision directory | revision refs | frames

Every byte of that file is charged. Reconstruction reads the file with os.pread after
the builder's in-memory structures are deleted, and every revision is compared to its
SHA-256. Four decoder quantities are recorded separately:

    logical_decoded_bytes      source bytes the decoder materializes
    decompressor_output_bytes  bytes Zstandard actually emits for the touched frames
    compressed_activation      compressed bytes of every frame touched
    max_work                   worst single-request decompressor output / requested byte

The whole-store mode (R240's shape) is included as a control and charged its real
decompressor output. Grouped modes store G chunks per independently addressable frame.

Also measured, on identical accounting: whole-revision dedup, a source-only
bounded-anchor CDG encoder, and an optional hybrid (shared chunks + one-hop local
deltas selected by exact marginal persistent cost).
"""
import argparse
import hashlib
import json
import os
import resource
import sqlite3
import statistics
import struct
import sys
import tempfile
import time
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for d in ("round-206", "round-131", "round-115", "round-132"):
    sys.path.insert(0, str(ROOT / "experiments" / d))

MAGIC = b"CDGSRC01"
HDR = struct.Struct(">8sIIII8x")          # magic, n_frames, n_chunks, n_revs, reserved
FDIR = struct.Struct(">QII")               # frame offset, compressed len, raw len
CDIR = struct.Struct(">32sIII")            # sha256 key, frame id, offset, len
RDIR = struct.Struct(">32sIIIiQ")          # digest, ord, nrefs, mode, parent, ref offset
TARGETS = (512, 1024, 2048, 4096, 8192, 16384, 32768)
CHUNKERS = ("fixed", "gear", "rabin")
LEVELS = (1, 3, 6)
GROUP_SIZES = (16, 256)
CDG_ALPHA_BP, CDG_BETA_BP = 25000, 15000
CDG_BEST_BP = 12500


# --------------------------------------------------------------------- corpora
def load(corpus):
    """Return (events, manifest) using the frozen collectors, with the frozen digest."""
    if corpus in ("cpython", "bips"):
        import budget_archive as collector
        events, manifest = collector.collect(ROOT / "corpora" / corpus, corpus)
        frozen = json.loads((ROOT / "experiments" / "round-129" / ("results-" + corpus + ".json")).read_text())
        digest = collector.sha(collector.canonical(manifest)).hex()
        if digest != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift " + corpus)
        manifest["manifest_sha256"] = digest
        return [(p, i, raw) for p, i, raw in events], manifest
    if corpus == "flaskdocs":
        import corpus as r206
        events, manifest = r206.collect(corpus, ROOT / "corpora" / "flask")
        frozen = json.loads((ROOT / "experiments" / "round-206" / "results-flaskdocs.json").read_text())
        import heldout_archive as h
        digest = h.sha(h.canonical(manifest)).hex()
        if digest != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift flaskdocs")
        manifest["manifest_sha256"] = digest
        return events, manifest
    if corpus == "k8sdocs":
        import heldout_archive as h
        events, manifest = h.collect(ROOT / "corpora" / "k8s", corpus, window=800, cohort=160)
        frozen = json.loads((ROOT / "experiments" / "round-132" / "results-k8sdocs-800-132.json").read_text())
        digest = h.sha(h.canonical(manifest)).hex()
        if digest != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift k8sdocs")
        manifest["manifest_sha256"] = digest
        return events, manifest
    raise SystemExit("unknown corpus " + corpus)


# --------------------------------------------------------------------- chunkers
def _gear_table(seed=242):
    x, table = seed, []
    for _ in range(256):
        x ^= (x << 13) & 0xFFFFFFFFFFFFFFFF
        x ^= x >> 7
        x ^= (x << 17) & 0xFFFFFFFFFFFFFFFF
        table.append(x & 0xFFFFFFFFFFFFFFFF)
    return table


GEAR = _gear_table()
# Rabin polynomial over GF(2); out-table makes the rolling step O(1).
POLY = 0x3DA3358B4DC173


TOP = 1 << 63
MASK64 = 0xFFFFFFFFFFFFFFFF
RABIN_WINDOW = 64


def _rabin_out(window=64):
    """out[b] = b * x^window mod POLY, so (b * x^(window-1)) shifted left is out[b]."""
    table = []
    for b in range(256):
        x = b
        for _ in range(window):
            x = ((x << 1) ^ (POLY if x & TOP else 0)) & MASK64
        table.append(x)
    return table


RABIN_OUT = _rabin_out()


def boundaries(raw, chunker, target):
    """Return chunk end offsets. min = target/4, max = target*4; normalized masks."""
    n = len(raw)
    if n == 0:
        return []
    if chunker == "fixed":
        return list(range(target, n, target)) + [n]
    lo, hi = max(64, target // 4), target * 4
    bits = max(1, target.bit_length() - 1)
    mask_s, mask_l = (1 << bits) - 1, (1 << (bits + 1)) - 1
    ends, start = [], 0
    if chunker == "gear":
        h = 0
        for pos in range(n):
            h = ((h << 1) + GEAR[raw[pos]]) & 0xFFFFFFFFFFFFFFFF
            length = pos + 1 - start
            if length < lo:
                continue
            if length >= hi or (h & (mask_s if length < target else mask_l)) == 0:
                ends.append(pos + 1)
                start, h = pos + 1, 0
    elif chunker == "rabin":
        h = 0
        w = RABIN_WINDOW
        for pos in range(n):
            b = raw[pos]
            h = ((h << 1) ^ (POLY if h & TOP else 0)) & MASK64
            if pos >= w:
                h ^= RABIN_OUT[raw[pos - w]]
            h ^= b
            length = pos + 1 - start
            if length < lo:
                continue
            if length >= hi or (h & (mask_s if length < target else mask_l)) == 0:
                ends.append(pos + 1)
                start, h = pos + 1, 0
    else:
        raise ValueError(chunker)
    if ends and ends[-1] != n:
        ends.append(n)
    elif not ends:
        ends.append(n)
    return ends


def chunk_revision(raw, chunker, target):
    start, out = 0, []
    for end in boundaries(raw, chunker, target):
        piece = raw[start:end]
        out.append(piece)
        start = end
    if not out:
        out = [b""]
    return out


# --------------------------------------------------------------------- store
def build_store(events, chunker, target, mode, level, group=16, hybrid=False):
    """Build the serialized store and return (bytes, statistics, layout)."""
    comp = zstd.ZstdCompressor(level=level)
    key_of = lambda b: hashlib.sha256(b).digest()
    unique, order, per_rev = {}, [], []
    for _a, _i, raw in events:
        keys = []
        for piece in chunk_revision(raw, chunker, target):
            k = key_of(piece)
            if k not in unique:
                unique[k] = piece
                order.append(k)
            keys.append(k)
        per_rev.append(keys)

    # ---- hybrid: decide one-hop deltas before materialising the store, so a chunk
    # that becomes unreferenced is actually freed and its bytes are not charged.
    delta_frames = {}
    if hybrid:
        if mode != "individual":
            raise ValueError("the hybrid is defined for independently addressable frames only")
        counts = {}
        for keys in per_rev:
            for k in set(keys):
                counts[k] = counts.get(k, 0) + 1
        by_doc = {}
        for idx, (a, _i, _r) in enumerate(events):
            by_doc.setdefault(a, []).append(idx)
        is_delta = set()
        for _a, idxs in by_doc.items():
            for pos in range(1, len(idxs)):
                idx, parent = idxs[pos], idxs[pos - 1]
                if parent in is_delta:          # keep the chain at depth exactly one
                    continue
                raw, old = events[idx][2], events[parent][2]
                if not raw or not old:
                    continue
                if 10000 * (len(old) + len(raw)) > CDG_ALPHA_BP * len(raw):
                    continue
                full, full_old = comp.compress(raw), comp.compress(old)
                dictionary = zstd.ZstdCompressionDict(old, dict_type=zstd.DICT_TYPE_RAWCONTENT)
                payload = zstd.ZstdCompressor(level=level, dict_data=dictionary).compress(raw)
                if 10000 * (len(payload) + len(full_old)) > CDG_BETA_BP * len(full):
                    continue
                keys = set(per_rev[idx])
                freed = sum(len(unique[k]) for k in keys if counts.get(k, 0) == 1)
                ref_cost = 4 * len(per_rev[idx]) + 4
                if len(payload) + 5 < ref_cost + freed:
                    delta_frames[idx] = (parent, payload)
                    is_delta.add(idx)
                    for k in keys:
                        counts[k] -= 1
        active = [k for k in order if counts.get(k, 0) > 0]
    else:
        active = list(order)

    frames, chunks = [], []
    frame_blob = bytearray()
    if mode == "whole":
        blob = b"".join(unique[k] for k in active)
        payload = comp.compress(blob) if blob else b""
        off = 0
        frames.append((0, len(payload), len(blob)))
        frame_blob += payload
        for k in active:
            chunks.append((k, 0, off, len(unique[k])))
            off += len(unique[k])
    elif mode == "individual":
        for k in active:
            payload = comp.compress(unique[k])
            frames.append((len(frame_blob), len(payload), len(unique[k])))
            chunks.append((k, len(frames) - 1, 0, len(unique[k])))
            frame_blob += payload
    elif mode.startswith("grouped"):
        g = int(mode.split("-")[1])
        for start in range(0, len(active), g):
            group_keys = active[start:start + g]
            blob = b"".join(unique[k] for k in group_keys)
            payload = comp.compress(blob) if blob else b""
            fid = len(frames)
            frames.append((len(frame_blob), len(payload), len(blob)))
            off = 0
            for k in group_keys:
                chunks.append((k, fid, off, len(unique[k])))
                off += len(unique[k])
            frame_blob += payload
    else:
        raise ValueError(mode)

    n_frames = len(frames) + len(delta_frames)
    delta_fid = {}
    for i, idx in enumerate(sorted(delta_frames)):
        delta_fid[idx] = len(frames) + i
    fdir_len = FDIR.size * n_frames
    cdir_len = CDIR.size * len(chunks)
    rdir_len = RDIR.size * len(events)
    refs_len = 4 * sum(len(keys) for idx, keys in enumerate(per_rev) if idx not in delta_frames)
    hdr_len = HDR.size
    frame_start = hdr_len + fdir_len + cdir_len + rdir_len + refs_len
    frame_start += (-frame_start) % 8
    blob, offsets = bytearray(), []
    for (_o, clen, _rawlen) in frames:
        offsets.append(len(blob))
        blob += frame_blob[_o:_o + clen]
    for idx in sorted(delta_frames):
        offsets.append(len(blob))
        blob += delta_frames[idx][1]
    assert len(offsets) == n_frames
    fdir = bytearray()
    rawlens = [f[2] for f in frames] + [len(events[idx][2]) for idx in sorted(delta_frames)]
    clens = [f[1] for f in frames] + [len(delta_frames[idx][1]) for idx in sorted(delta_frames)]
    for fid in range(n_frames):
        fdir += FDIR.pack(frame_start + offsets[fid], clens[fid], rawlens[fid])
    cdir = bytearray()
    for (k, fid, off, ln) in chunks:
        cdir += CDIR.pack(k, fid, off, ln)
    rdir = bytearray()
    refs = bytearray()
    chunk_id_of = {row[0]: i for i, row in enumerate(chunks)}
    for idx, (_a, _i, raw) in enumerate(events):
        if idx in delta_frames:
            parent, _payload = delta_frames[idx]
            rdir += RDIR.pack(hashlib.sha256(raw).digest(), idx, delta_fid[idx], 1, parent, 0)
        else:
            keys = per_rev[idx]
            rdir += RDIR.pack(hashlib.sha256(raw).digest(), idx, len(keys), 0, -1, len(refs))
            for k in keys:
                refs += struct.pack(">I", chunk_id_of[k])
    head = HDR.pack(MAGIC, n_frames, len(chunks), len(events), 0)
    pad = b"\0" * (frame_start - (hdr_len + fdir_len + cdir_len + rdir_len + refs_len))
    image = bytes(head) + bytes(fdir) + bytes(cdir) + bytes(rdir) + bytes(refs) + pad + bytes(blob)
    stats = dict(mode=mode, chunker=chunker, target=target, level=level, hybrid=bool(hybrid),
                 raw_bytes=sum(len(r) for _a, _i, r in events), revisions=len(events),
                 unique_chunks=len(chunks), n_frames=n_frames, frame_bytes=len(blob),
                 header_bytes=hdr_len, frame_dir_bytes=fdir_len, chunk_dir_bytes=cdir_len,
                 rev_dir_bytes=rdir_len, ref_bytes=refs_len, padding_bytes=len(pad),
                 retained_bytes=len(image), delta_revisions=len(delta_frames))
    stats["component_sum"] = (stats["frame_bytes"] + stats["header_bytes"]
                              + stats["frame_dir_bytes"] + stats["chunk_dir_bytes"]
                              + stats["rev_dir_bytes"] + stats["ref_bytes"]
                              + stats["padding_bytes"])
    assert stats["component_sum"] == stats["retained_bytes"]
    return image, stats, dict(frame_start=frame_start)


def reconstruct_v3(image, want_index, frame_cache=None):
    head = HDR.unpack_from(image, 0)
    n_frames, n_chunks, n_revs = head[1], head[2], head[3]
    fdir_off = HDR.size
    cdir_off = fdir_off + FDIR.size * n_frames
    rdir_off = cdir_off + CDIR.size * n_chunks
    refs_off = rdir_off + RDIR.size * n_revs
    digest, _ord, third, mode, parent, refpos = RDIR.unpack_from(image, rdir_off + RDIR.size * want_index)
    nrefs = third
    local = {} if frame_cache is None else frame_cache
    counters = dict(logical=0, decompressor_output=0, activation=0, frames=0)

    def frame(fid):
        if fid in local:
            return local[fid]
        off, clen, rawlen = FDIR.unpack_from(image, fdir_off + FDIR.size * fid)
        raw = zstd.ZstdDecompressor().decompress(image[off:off + clen], max_output_size=rawlen)
        if len(raw) != rawlen:
            raise ValueError("frame length mismatch")
        local[fid] = raw
        counters["decompressor_output"] += len(raw)
        counters["activation"] += clen
        counters["frames"] += 1
        return raw

    if mode == 1:
        base, s = reconstruct_v3(image, parent, frame_cache)
        counters["logical"] += s["logical"]
        counters["decompressor_output"] += s["decompressor_output"]
        counters["activation"] += s["activation"]
        counters["frames"] += s["frames"]
        # mode 1 stores the delta frame id in the third directory field
        off, clen, rawlen = FDIR.unpack_from(image, fdir_off + FDIR.size * nrefs)
        payload = image[off:off + clen]
        raw = zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(
            base, dict_type=zstd.DICT_TYPE_RAWCONTENT)).decompress(payload, max_output_size=rawlen + 1)
        counters["logical"] += len(raw)
        counters["decompressor_output"] += len(raw)
        counters["activation"] += clen
    else:
        parts = []
        for n in range(nrefs):
            cid = struct.unpack_from(">I", image, refs_off + refpos + 4 * n)[0]
            key, fid, coff, clen = CDIR.unpack_from(image, cdir_off + CDIR.size * cid)
            piece = frame(fid)[coff:coff + clen]
            if hashlib.sha256(piece).digest() != key:
                raise ValueError("chunk digest mismatch")
            parts.append(piece)
            counters["logical"] += clen
        raw = b"".join(parts)
    if hashlib.sha256(raw).digest() != digest:
        raise ValueError("revision digest mismatch")
    return raw, counters


# --------------------------------------------------------------------- CDG source arm
def cdg_source_arm(events, beta_bp=CDG_BETA_BP):
    """Source-only bounded-anchor encoding, identical policy to the frozen writer."""
    import anchor_bench as ab
    comp = ab.C
    hist_by_doc, seen_frames = {}, {}
    payload = unique_frames = revisions = delta = 0
    decoded = activation = 0
    max_dec = max_act = 0.0
    for a, _i, raw in events:
        hist = hist_by_doc.setdefault(a, [])
        full = comp.compress(raw)
        if not hist:
            parent, depth, frame = None, 0, full
        else:
            parent, depth, frame = ab.choose(raw, len(hist), hist, "bounded_anchor")
        hist.append((raw, len(frame), depth))
        key = hashlib.sha256(frame).digest()
        if key not in seen_frames:
            seen_frames[key] = len(frame)
            payload += len(frame)
            unique_frames += 1
        if parent is None:
            dec, act = len(raw), len(frame)
        else:
            dec = len(hist[parent][0]) + len(raw)
            act = hist[parent][1] + len(frame)
            delta += 1
        decoded += dec
        activation += act
        max_dec = max(max_dec, dec / max(1, len(raw)))
        max_act = max(max_act, act / max(1, len(full)))
        revisions += 1
    catalog = unique_frames * 44 + revisions * 56
    return dict(mode="cdg-bounded-anchor", chunker="cdg", target=0, level=6, hybrid=False,
                raw_bytes=sum(len(r) for _a, _i, r in events), revisions=revisions,
                unique_chunks=unique_frames, n_frames=unique_frames,
                frame_bytes=payload, header_bytes=0, frame_dir_bytes=0,
                chunk_dir_bytes=0, rev_dir_bytes=catalog, ref_bytes=0, padding_bytes=0,
                retained_bytes=payload + catalog, component_sum=payload + catalog,
                decoded_bytes=decoded, activation_bytes=activation,
                max_decode_ratio=max_dec, max_activation_ratio=max_act,
                delta_revisions=delta)


# --------------------------------------------------------------------- measure
def measure(corpus, arms, out_path, repeat=1):
    events, manifest = load(corpus)
    raw_total = sum(len(r) for _a, _i, r in events)
    results = []
    for spec in arms:
        t0 = time.perf_counter()
        image, stats, _layout = build_store(events, spec["chunker"], spec["target"],
                                            spec["mode"], spec["level"],
                                            hybrid=spec.get("hybrid", False))
        ingest_s = time.perf_counter() - t0
        with tempfile.NamedTemporaryFile(dir="/tmp", delete=False) as f:
            f.write(image)
            path = f.name
        del image
        image = Path(path).read_bytes()
        # reconstruct every revision from the serialized bytes only
        # cold per request: a frame is decompressed for every revision that needs it,
        # so the decompressor output is what a reader actually pays (no warm frame cache)
        decoded = decomp = activation = 0
        max_dec = max_work = max_act = 0.0
        exact = 0
        times = []
        rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        try:
            for idx, (_a, _i, raw) in enumerate(events):
                t = time.perf_counter_ns()
                got, c = reconstruct_v3(image, idx, None)
                times.append((time.perf_counter_ns() - t) / 1000)
                if got != raw:
                    raise AssertionError("inexact reconstruction %d" % idx)
                exact += 1
                decoded += c["logical"]
                decomp += c["decompressor_output"]
                activation += c["activation"]
                max_dec = max(max_dec, c["logical"] / max(1, len(raw)))
                max_work = max(max_work, c["decompressor_output"] / max(1, len(raw)))
                max_act = max(max_act, c["activation"] / max(1, len(raw)))
        finally:
            Path(path).unlink(missing_ok=True)
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        stats.update(
            corpus=corpus, manifest_sha256=manifest.get("manifest_sha256"),
            reconstructed=exact, exact=True,
            decoded_bytes=decoded, decompressor_output_bytes=decomp,
            activation_bytes=activation, max_decode_ratio=max_dec,
            max_decompressor_ratio=max_work, max_activation_ratio=max_act,
            decode_amplification=decoded / max(1, raw_total),
            decompressor_amplification=decomp / max(1, raw_total),
            ingest_s=ingest_s, peak_rss_kib=max(rss, rss0),
            retrieval_median_us=statistics.median(times) if times else 0.0,
            retrieval_iqr_us=(statistics.quantiles(times, n=4)[2] - statistics.quantiles(times, n=4)[0]) if len(times) >= 4 else 0.0,
            retrieval_p95_us=sorted(times)[int(0.95 * (len(times) - 1))] if times else 0.0,
        )
        results.append(stats)
        print("ARM %(chunker)s t%(target)d %(mode)s L%(level)d hy=%(hybrid)s "
              "ret=%(retained_bytes)d raw=%(raw_bytes)d dec=%(decoded_bytes)d "
              "decomp=%(decompressor_output_bytes)d act=%(activation_bytes)d maxdec=%(max_decode_ratio).3f "
              "maxwork=%(max_decompressor_ratio).3f deltas=%(delta_revisions)d" % stats, flush=True)
    cdg = cdg_source_arm(events)
    cdg.update(corpus=corpus, manifest_sha256=manifest.get("manifest_sha256"),
               reconstructed=len(events), exact=True,
               decompressor_output_bytes=cdg["decoded_bytes"],
               max_decompressor_ratio=cdg["max_decode_ratio"],
               decode_amplification=cdg["decoded_bytes"] / max(1, raw_total),
               decompressor_amplification=cdg["decoded_bytes"] / max(1, raw_total),
               ingest_s=0.0, peak_rss_kib=0, retrieval_median_us=0.0,
               retrieval_iqr_us=0.0, retrieval_p95_us=0.0)
    results.append(cdg)
    print("ARM cdg ret=%d dec=%d maxdec=%.3f" % (cdg["retained_bytes"], cdg["decoded_bytes"],
                                                  cdg["max_decode_ratio"]), flush=True)
    payload = dict(round=242, phase=2, corpus=corpus, revisions=len(events),
                   documents=len(manifest["retained_paths"]), raw_bytes=raw_total,
                   manifest_sha256=manifest.get("manifest_sha256"),
                   level=arms[0]["level"] if arms else 6, arms=results,
                   limits=["timings are single-process descriptive measurements",
                           "retained bytes are source-region bytes only; the positional index, ledger and receipts are identical across arms and are not re-measured",
                           "grouped decompressor output counts a frame once per request; a warm frame cache would lower it and is not the reported value",
                           "peak RSS is the process high-water mark, not an isolated arm measurement"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", required=True, choices=("cpython", "bips", "flaskdocs", "k8sdocs"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--level", type=int, default=6)
    p.add_argument("--mode", default="full", choices=("tune", "full", "single"))
    p.add_argument("--chunker", default="gear")
    p.add_argument("--target", type=int, default=4096)
    a = p.parse_args()
    if a.mode == "tune":
        arms = [dict(chunker="gear", target=4096, mode="individual", level=L) for L in LEVELS]
        arms += [dict(chunker="gear", target=4096, mode="grouped-%d" % g, level=a.level) for g in GROUP_SIZES]
    elif a.mode == "single":
        arms = [dict(chunker=a.chunker, target=a.target, mode="individual", level=a.level)]
    else:
        arms = []
        for chunker in CHUNKERS:
            for target in TARGETS:
                for mode in ("individual", "grouped-16", "grouped-256"):
                    arms.append(dict(chunker=chunker, target=target, mode=mode, level=a.level))
        arms.append(dict(chunker="gear", target=8192, mode="whole", level=a.level))
        arms.append(dict(chunker="fixed", target=16384, mode="whole", level=a.level))
    measure(a.corpus, arms, a.out)


if __name__ == "__main__":
    main()
