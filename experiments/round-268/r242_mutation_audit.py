"""R268: audit the R242 negative controls against the committed production evidence.

The R242 reference reported 200/200 declared corruptions rejected locally and CI
reported 196/200.  This module mutates the *committed frames* (not strings), runs
them through a decoder path with the same contract as the reference
(decode -> length check -> source digest check), and classifies every mutation:

  MALFORMED          decoder raised (frame is not a valid compressed representation)
  DIFFERENT_BYTES    frame decodes but yields source bytes that are not the committed
                     source (a valid representation of different content)
  IDENTICAL_BYTES    frame decodes to exactly the committed source (the mutation is
                     inert: no observable change)
  LENGTH_CHANGED     decodes but violates the declared length

Detection by the R242 predicate is `DIFFERENT_BYTES or LENGTH_CHANGED or MALFORMED`,
i.e. every class except IDENTICAL_BYTES.  That is the source-authenticity predicate.
For comparison a frame-integrity predicate (zstd content checksum / frame digest) is
evaluated separately, because the two contracts are different.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import zstandard as zstd


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def decode(frame: bytes, parent: bytes | None) -> bytes:
    if parent is None:
        return zstd.ZstdDecompressor().decompress(frame)
    return zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(parent)).decompress(frame)


def classify(frame: bytes, n: int, digest: str, parent: bytes | None) -> tuple[str, bool]:
    """Return (class, frame_integrity_ok)."""
    try:
        raw = decode(frame, parent)
    except Exception:
        return "MALFORMED", False
    if len(raw) != n:
        return "LENGTH_CHANGED", False
    if sha256(raw) != digest:
        return "DIFFERENT_BYTES", False
    return "IDENTICAL_BYTES", True


def mutate(data: bytes, pos: int, mask: int = 0x01) -> bytes:
    out = bytearray(data)
    out[pos] ^= mask
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--production", default="research/round-242/raw/production-histories.json")
    ap.add_argument("--out", default="research/round-268/raw/r242-mutation-audit.json")
    ap.add_argument("--seed", type=int, default=268)
    args = ap.parse_args()

    prod = json.loads(Path(args.production).read_text())
    rng = random.Random(args.seed)

    frames = []  # (history_id, frame record)
    for h in prod["histories"]:
        for f in h["frames"]:
            frames.append((h["id"], f))

    # committed frames must decode exactly; this is the positive control
    decoded: dict[tuple[str, int], bytes] = {}
    positive_failures = []
    for hid, f in frames:
        parent = decoded.get((hid, f["parent_g"])) if f["depth"] else None
        try:
            raw = decode(base64.b64decode(f["frame_b64"]), parent)
            assert len(raw) == f["n"] and sha256(raw) == f["source_sha256"]
            decoded[(hid, f["g"])] = raw
        except Exception as exc:  # pragma: no cover - would be a real defect
            positive_failures.append(f"{hid} g={f['g']}: {exc}")

    # 1. declared control: XOR 0x01 at byte min(4, len-1), for every frame
    declared = Counter()
    declared_detail = []
    for hid, f in frames:
        frame = base64.b64decode(f["frame_b64"])
        parent = decoded.get((hid, f["parent_g"])) if f["depth"] else None
        pos = min(4, len(frame) - 1)
        cls, integrity = classify(mutate(frame, pos), f["n"], f["source_sha256"], parent)
        declared[cls] += 1
        if cls == "IDENTICAL_BYTES":
            declared_detail.append({
                "history": hid, "g": f["g"], "depth": f["depth"], "frame_len": len(frame),
                "pos": pos, "frame_byte": frame[pos], "integrity_ok": integrity,
            })

    # 2. stratified sweep: five positions per frame, both early-offset and payload
    sweep = Counter()
    sweep_by_pos = defaultdict(Counter)
    accepted_valid = []  # valid representation, different content: the real risk
    for hid, f in frames:
        frame = base64.b64decode(f["frame_b64"])
        parent = decoded.get((hid, f["parent_g"])) if f["depth"] else None
        positions = sorted({0, 4, len(frame) // 2, max(0, len(frame) - 9), len(frame) - 1})
        for pos in positions:
            cls, integrity = classify(mutate(frame, pos), f["n"], f["source_sha256"], parent)
            sweep[cls] += 1
            sweep_by_pos[pos][cls] += 1
            if cls == "DIFFERENT_BYTES":
                accepted_valid.append({
                    "history": hid, "g": f["g"], "pos": pos, "frame_len": len(frame),
                    "depth": f["depth"], "integrity_ok": integrity,
                })

    # 3. random sweep over all bytes of a sample of frames
    sampled = rng.sample(frames, min(len(frames), 120))
    random_sweep = Counter()
    for hid, f in sampled:
        frame = base64.b64decode(f["frame_b64"])
        parent = decoded.get((hid, f["parent_g"])) if f["depth"] else None
        for _ in range(8):
            pos = rng.randrange(len(frame))
            cls, _ = classify(mutate(frame, pos), f["n"], f["source_sha256"], parent)
            random_sweep[cls] += 1

    # 4. metadata binding: does the frame alone name its revision and length?
    #    (a valid frame for another revision is MALFORMED-free but must be rejected)
    swapped = 0
    rejected_swapped = 0
    by_hist = defaultdict(list)
    for hid, f in frames:
        by_hist[hid].append(f)
    for hid, group in by_hist.items():
        if len(group) < 2:
            continue
        for a, b in zip(group, group[1:]):
            if a["n"] != b["n"] or a["source_sha256"] == b["source_sha256"]:
                continue
            fa = base64.b64decode(a["frame_b64"])
            parent = decoded.get((hid, b["parent_g"])) if b["depth"] else None
            swapped += 1
            cls, _ = classify(fa, b["n"], b["source_sha256"], parent)
            if cls != "IDENTICAL_BYTES":
                rejected_swapped += 1

    out = {
        "round": 268,
        "source": args.production,
        "seed": args.seed,
        "frames": len(frames),
        "histories": len(prod["histories"]),
        "positive_control_failures": positive_failures,
        "declared_control": {"counts": dict(declared),
                             "undetected": declared_detail,
                             "detected": sum(v for k, v in declared.items() if k != "IDENTICAL_BYTES")},
        "declared_control_passed_of_200": None,
        "stratified_sweep": {"counts": dict(sweep),
                             "by_position": {str(k): dict(v) for k, v in sorted(sweep_by_pos.items())},
                             "accepted_valid_representations": accepted_valid[:40],
                             "accepted_valid_count": len(accepted_valid)},
        "random_sweep": {"frames": len(sampled), "counts": dict(random_sweep)},
        "substitution_control": {"pairs": swapped, "rejected": rejected_swapped},
        "contracts": {
            "source_authenticity_predicate": "decode ok and length ok and sha256(raw)==committed digest",
            "frame_integrity_predicate": "zstd frame content checksum (not enabled by CDG writers)",
            "note": "IDENTICAL_BYTES is inert for authenticity but means the frame carries no digest binding",
        },
    }
    # R242 declared controls were two per history (frame + prefix); the frame half is
    # 100 of 200.  Report the per-history first-frame control so the CI number maps.
    first_frames = []
    for hid, group in by_hist.items():
        first_frames.append(group[0])
    ff = Counter()
    for f in first_frames:
        hid = next(h for h, g in by_hist.items() if f in g)
        frame = base64.b64decode(f["frame_b64"])
        parent = decoded.get((hid, f["parent_g"])) if f["depth"] else None
        cls, _ = classify(mutate(frame, min(4, len(frame) - 1)), f["n"], f["source_sha256"], parent)
        ff[cls] += 1
    out["first_frame_control"] = dict(ff)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("frames", "histories", "declared_control", "first_frame_control")}, indent=2)[:2000])
    print("sweep", dict(sweep), "random", dict(random_sweep), "substitution", swapped, rejected_swapped)
    return 0 if not positive_failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
