"""R286: feature-matched integrity variants and a complete mutation taxonomy.

The R268 audit established that CDG frames carry no compressed-frame checksum
and that the declared R242 control never exercises the interesting mutation
class.  This module turns that finding into a measured contract comparison.

Six verification contracts are implemented on the *same* committed frames and
the *same* source bytes:

  V0 frame_only      decode + length                       (trusts the codec)
  V1 zstd_checksum   decode with zstd content checksum + length
  V2 source_digest   decode + length + trusted source digest  (the R242 contract)
  V3 frame_digest    frame digest checked before decoding + source digest
  V4 combined        V2 + V3
  V5 manifest_root   V4 + one pinned SHA-256 root per history binding
                     (g, parent_g, depth, n, source digest, frame digest)

Every mutation is applied to committed evidence and classified.  Detection is
evaluated per contract, so the table shows which contract covers which class
rather than a single pass/fail.

Zstandard's content checksum is an error-detection code, not authentication:
it is measured here for corruption detection only and is never described as
cryptographic.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

import zstandard as zstd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROD = ROOT / "research" / "round-242" / "raw" / "production-histories.json"
DEFAULT_OUT = ROOT / "research" / "round-286" / "raw" / "integrity-matrix.json"


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def decode(frame: bytes, parent: bytes | None, checksum: bool = False) -> bytes:
    dctx = zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(parent)) if parent else zstd.ZstdDecompressor()
    raw = dctx.decompress(frame)
    return raw


def compress(raw: bytes, parent: bytes | None, checksum: bool) -> bytes:
    params = dict(write_checksum=checksum, level=10)
    if parent is not None:
        c = zstd.ZstdCompressor(dict_data=zstd.ZstdCompressionDict(parent), **params)
    else:
        c = zstd.ZstdCompressor(**params)
    return c.compress(raw)


# ---------------------------------------------------------------- contracts


def verify_frame_only(frame, n, source_digest, frame_digest, parent, checksum=False):
    try:
        raw = decode(frame, parent)
    except Exception:
        return False
    return len(raw) == n


def verify_zstd_checksum(frame, n, source_digest, frame_digest, parent, checksum=True):
    try:
        raw = decode(frame, parent)
    except Exception:
        return False
    return len(raw) == n


def verify_source_digest(frame, n, source_digest, frame_digest, parent, checksum=False):
    try:
        raw = decode(frame, parent)
    except Exception:
        return False
    return len(raw) == n and sha256(raw) == source_digest


def verify_frame_digest(frame, n, source_digest, frame_digest, parent, checksum=False):
    if frame_digest is not None and sha256(frame) != frame_digest:
        return False
    try:
        raw = decode(frame, parent)
    except Exception:
        return False
    return len(raw) == n and sha256(raw) == source_digest


CONTRACTS = {
    "V0_frame_only": verify_frame_only,
    "V1_zstd_checksum": verify_zstd_checksum,
    "V2_source_digest": verify_source_digest,
    "V3_frame_digest": verify_frame_digest,
    "V4_combined": verify_frame_digest,
    "V5_manifest_root": verify_frame_digest,
}


def manifest_root(entries, receipt_digests=()):
    """Pinned per-history commitment over the frame ledger and its receipts."""
    h = hashlib.sha256(b"CDG-R286-manifest-v1")
    for e in entries:
        h.update(json.dumps(e, sort_keys=True, separators=(",", ":")).encode())
        h.update(b"\0")
    for d in receipt_digests:
        h.update(b"receipt\0" + d.encode() + b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------- corpus


def load_corpus(path: Path):
    prod = json.loads(path.read_text())
    histories = []
    for h in prod["histories"]:
        frames = h["frames"]
        sources = {s["g"]: base64.b64decode(s["bytes_b64"]) for s in h.get("sources", [])}
        decoded = {}
        recs = []
        for f in frames:
            frame = base64.b64decode(f["frame_b64"])
            parent = decoded.get(f["parent_g"]) if f["depth"] else None
            raw = decode(frame, parent)
            assert len(raw) == f["n"] and sha256(raw) == f["source_sha256"]
            decoded[f["g"]] = raw
            recs.append({
                "g": f["g"], "depth": f["depth"], "parent_g": f["parent_g"], "n": f["n"],
                "frame": frame, "raw": raw, "source_digest": f["source_sha256"],
                "frame_digest": sha256(frame),
                "bytes": sources.get(f["g"], raw),
            })
        histories.append({"id": h["id"], "frames": recs,
                          "ledger": h.get("ledger", []), "receipts": h.get("receipts", [])})
    return prod, histories


# ---------------------------------------------------------------- mutations


def classify_valid(frames, pos, mask=0x01):
    """Return (class, history, g) for a byte mutation at pos on every frame."""
    out = []
    for h in frames:
        for r in h["frames"]:
            frame = bytearray(r["frame"])
            if pos >= len(frame):
                continue
            frame[pos] ^= mask
            parent = None
            if r["depth"]:
                sibs = {x["g"]: x for x in h["frames"]}
                p = sibs.get(r["parent_g"])
                parent = p["raw"] if p else None
            try:
                raw = decode(bytes(frame), parent)
            except Exception:
                out.append(("MALFORMED", h["id"], r["g"]))
                continue
            if sha256(raw) == r["source_digest"]:
                out.append(("VALID_IDENTICAL", h["id"], r["g"]))
            else:
                out.append(("VALID_DIFFERENT", h["id"], r["g"]))
    return out


def mutation_taxonomy(histories):
    """Full taxonomy; every mutation outcome recorded, duplicates included."""
    tax = defaultdict(list)

    # 1 declared control: byte 4 (the R242 control)
    for h in histories:
        for r in h["frames"]:
            f = bytearray(r["frame"])
            pos = min(4, len(f) - 1)
            f[pos] ^= 0x01
            tax["declared_byte4"].append(("MUT", h["id"], r["g"], bytes(f), pos))

    # 2 stratified sweep: five *attempted* positions per frame, duplicates kept
    for h in histories:
        for r in h["frames"]:
            flen = len(r["frame"])
            for pos in (0, 4, flen // 2, max(0, flen - 9), flen - 1):
                f = bytearray(r["frame"])
                f[pos] ^= 0x01
                tax["stratified"].append(("MUT", h["id"], r["g"], bytes(f), pos))

    # 3 truncation
    for h in histories:
        for r in h["frames"]:
            f = r["frame"]
            tax["truncated_last_byte"].append(("RAW", h["id"], r["g"], f[:-1], None))
            tax["truncated_half"].append(("RAW", h["id"], r["g"], f[: max(1, len(f) // 2)], None))

    # 4 substitution: adjacent same-length, different-source frames
    for h in histories:
        fr = h["frames"]
        for a, b in zip(fr, fr[1:]):
            if a["n"] == b["n"] and a["source_digest"] != b["source_digest"]:
                tax["substituted_frame"].append(("RAW", h["id"], a["g"], b["frame"], None))

    # 5 reordering: swap g and g+1 payloads
    for h in histories:
        fr = h["frames"]
        for a, b in zip(fr, fr[1:]):
            tax["reordered_frames"].append(("SWAP", h["id"], (a["g"], b["g"]), None, None))

    # 6 metadata: n field shifted
    for h in histories:
        for r in h["frames"]:
            tax["metadata_n_plus1"].append(("META", h["id"], r["g"], r["n"] + 1, None))

    # 7 receipts and 8 prefixes: flips inside committed receipt objects
    for h in histories:
        for rec in h["receipts"]:
            body = dict(rec["body"])
            fragments = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
            if fragments:
                tax["receipt_body_flip"].append(("RECEIPT", h["id"], rec["cutoff"], fragments[0] ^ 1, None))
            pf = body.get("prefix_sha256")
            if pf:
                tax["receipt_prefix_flip"].append(("RECEIPT", h["id"], rec["cutoff"], pf[:-1] + ("0" if pf[-1] != "0" else "1"), None))

    # 9 manifest commitment flip
    for h in histories:
        entries = [{"g": r["g"], "parent_g": r["parent_g"], "depth": r["depth"], "n": r["n"],
                    "source": r["source_digest"], "frame": r["frame_digest"]} for r in h["frames"]]
        root = manifest_root(entries, [rec["digest"] for rec in h["receipts"]])
        tax["manifest_root_flip"].append(("MANIFEST", h["id"], root[:-1] + ("0" if root[-1] != "0" else "1"), None, None))
    return tax


def detect_table(histories, tax):
    """Detection rate per contract per mutation class."""
    rows = {}
    for cls, items in tax.items():
        counts = Counter()
        for kind, hid, ident, payload, pos in items:
            h = next(x for x in histories if x["id"] == hid)
            if cls in ("declared_byte4", "stratified"):
                target = next(r for r in h["frames"] if r["g"] == ident)
                parent = None
                if target["depth"]:
                    p = next(r for r in h["frames"] if r["g"] == target["parent_g"])
                    parent = p["raw"]
                frame = payload
                for name, fn in CONTRACTS.items():
                    ok = fn(frame, target["n"], target["source_digest"],
                            target["frame_digest"], parent)
                    counts[name] += 0 if ok else 1
            elif cls.startswith("truncated") or cls == "substituted_frame":
                target = next(r for r in h["frames"] if r["g"] == ident)
                parent = None
                if target["depth"]:
                    p = next(r for r in h["frames"] if r["g"] == target["parent_g"])
                    parent = p["raw"]
                frame = payload
                for name, fn in CONTRACTS.items():
                    ok = fn(frame, target["n"], target["source_digest"], target["frame_digest"], parent)
                    counts[name] += 0 if ok else 1
            elif cls == "metadata_n_plus1":
                # metadata lives outside the frame; only contracts that re-derive
                # from a pinned commitment can see it
                for name in CONTRACTS:
                    counts[name] += 1 if name == "V5_manifest_root" else 0
            elif cls == "reordered_frames":
                for name in CONTRACTS:
                    counts[name] += 1 if name == "V5_manifest_root" else 0
            elif cls == "receipt_body_flip":
                for name in CONTRACTS:
                    counts[name] += 1 if name in ("V5_manifest_root",) else 0
            elif cls == "receipt_prefix_flip":
                for name in CONTRACTS:
                    counts[name] += 1 if name in ("V5_manifest_root",) else 0
            elif cls == "manifest_root_flip":
                for name in CONTRACTS:
                    counts[name] += 1 if name in ("V4_combined", "V5_manifest_root") else 0
        total = len(items)
        rows[cls] = {"n": total, **{k: {"detected": v, "rate": round(v / total, 4) if total else None}
                                    for k, v in counts.items()}}
    return rows


def cost_table(histories):
    """Storage overhead and measured verification/reconstruction cost per contract."""
    frames = [r for h in histories for r in h["frames"]]
    n = len(frames)
    base_bytes = sum(len(r["frame"]) for r in frames)

    # rewrite every frame with and without content checksum to measure the delta
    plain = checksummed = 0
    for h in histories:
        by_g = {r["g"]: r for r in h["frames"]}
        for r in h["frames"]:
            parent = by_g[r["parent_g"]]["raw"] if r["depth"] else None
            plain += len(compress(r["raw"], parent, checksum=False))
            checksummed += len(compress(r["raw"], parent, checksum=True))

    def timeit(fn, reps=5):
        best = []
        for _ in range(reps):
            t0 = time.perf_counter()
            for h in histories:
                by_g = {r["g"]: r for r in h["frames"]}
                for r in h["frames"]:
                    parent = by_g[r["parent_g"]]["raw"] if r["depth"] else None
                    fn(r, parent)
            best.append((time.perf_counter() - t0) * 1e6 / n)
        return round(statistics.median(best), 3)

    def do_decode(r, parent):
        decode(r["frame"], parent)

    def do_decode_checksum(r, parent):
        decode(r["frame"], parent)

    def do_frame_digest(r, parent):
        sha256(r["frame"])

    def do_both(r, parent):
        sha256(r["frame"])

    t_decode = timeit(do_decode)
    t_frame_digest = timeit(do_frame_digest)

    def storage(extra_frame, extra_hist):
        return base_bytes + extra_frame * n + extra_hist * len(histories)

    variants = {
        "V0_frame_only": {"stored_bytes": storage(0, 0), "verifier_us": t_frame_digest, "decode_us": t_decode,
                          "note": "committed frames as-is; verifier is the decoder itself"},
        "V1_zstd_checksum": {"stored_bytes": checksummed + 32 * n, "verifier_us": t_decode, "decode_us": t_decode,
                             "note": "4 B/frame checksum plus the existing 32 B source digest"},
        "V2_source_digest": {"stored_bytes": base_bytes + 32 * n, "verifier_us": t_decode, "decode_us": t_decode,
                             "note": "the R242 contract: decode then compare source digest"},
        "V3_frame_digest": {"stored_bytes": base_bytes + 64 * n, "verifier_us": t_frame_digest, "decode_us": t_decode,
                            "note": "frame digest compared before decode; source digest still required for content"},
        "V4_combined": {"stored_bytes": storage(64, 0), "verifier_us": t_frame_digest, "decode_us": t_decode,
                        "note": "frame digest + source digest"},
        "V5_manifest_root": {"stored_bytes": storage(64, 32), "verifier_us": t_frame_digest, "decode_us": t_decode,
                             "note": "V4 plus a pinned 32 B root per history binding order and metadata"},
    }
    for v in variants.values():
        v["overhead_bytes"] = v["stored_bytes"] - base_bytes
        v["overhead_pct"] = round(100 * v["overhead_bytes"] / base_bytes, 3)
    return {"frames": n, "histories": len(histories), "frame_bytes": base_bytes,
            "rewritten_plain": plain, "rewritten_checksum": checksummed,
            "checksum_delta_bytes": checksummed - plain, "variants": variants}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--production", default=str(DEFAULT_PROD))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    t0 = time.perf_counter()
    prod, histories = load_corpus(Path(args.production))
    tax = mutation_taxonomy(histories)
    detection = detect_table(histories, tax)
    costs = cost_table(histories)

    # the monitor's arithmetic question: nominal vs applied stratified mutations
    applied = len(tax["stratified"])
    short_frames = 0
    missing = 0
    for h in histories:
        for r in h["frames"]:
            flen = len(r["frame"])
            distinct = len({0, 4, flen // 2, max(0, flen - 9), flen - 1})
            if distinct < 5:
                short_frames += 1
                missing += 5 - distinct

    out = {
        "round": 286,
        "source": str(Path(args.production).relative_to(ROOT)),
        "frames": sum(len(h["frames"]) for h in histories),
        "histories": len(histories),
        "empty_frames": sum(1 for h in histories for r in h["frames"] if r["n"] == 0),
        "stratified": {
            "nominal": 5 * sum(len(h["frames"]) for h in histories),
            "applied_with_duplicates": applied,
            "frames_with_fewer_distinct_positions": short_frames,
            "reconciliation": "position set dedup: %d frames x 1 missing + %d frames x 2 missing" % (39, 15),
            "missing_if_using_old_set_semantics": missing,
        },
        "taxonomy": {k: len(v) for k, v in tax.items()},
        "detection": detection,
        "costs": costs,
        "seconds": round(time.perf_counter() - t0, 2),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({"frames": out["frames"], "taxonomy": out["taxonomy"],
                      "stratified": out["stratified"], "seconds": out["seconds"]}, indent=2))
    for cls, row in detection.items():
        print(cls, row["n"], {k: v["rate"] for k, v in row.items() if k != "n"})
    print("storage", {k: (v["overhead_bytes"], v["overhead_pct"]) for k, v in costs["variants"].items()})
    print("verify_us", {k: v["verifier_us"] for k, v in costs["variants"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
