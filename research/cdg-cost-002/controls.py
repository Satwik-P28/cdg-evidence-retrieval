#!/usr/bin/env python3
"""Stage D/E controls for CDG-COST-002.

The instrument must show a difference that is known before it is asked to report
one.  Three arms decode the *same* frame's own block payloads with the same code
path, so the only difference between the arms is how many blocks they decode:

* ``null``   — both arms decode every block.  Expected ratio 1.0.
* ``half``   — arm B decodes the first half of the blocks.  Expected 0.5.
* ``eighth`` — arm B decodes the first eighth.  Expected 0.125.

The trade is known by construction: the report prints the exact byte count each
arm decodes, so the expected ratio is a property of the data, not of the timing.
Pairs are interleaved with a seeded coin, exactly as the measured run does.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import sys
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import corpus  # noqa: E402
import harness as H  # noqa: E402
from cdg import partial_frame  # noqa: E402

PAIRS = 40
SEED = 20261215
CLASS = "S4"
EXPECTED = {"null": 1.0, "half": 0.5, "eighth": 0.125}
ACCEPT = {"null": (0.90, 1.10), "half": (0.40, 0.62), "eighth": (0.08, 0.18)}


def blocks_of(blob: bytes, block_records: int) -> list[tuple[int, int, int, bytes]]:
    """(block, first_id, span, payload) for every block of one frame."""
    scan = partial_frame.scan_frame(blob)
    records = scan["records"]
    out = []
    for position in range(0, len(records), block_records):
        start = records[position][1]
        end = (
            records[position + block_records][1]
            if position + block_records < len(records)
            else scan["postings_end"]
        )
        out.append((position // block_records, records[position][0], end - start, blob[start:end]))
    return out


def decode(blocks, count, scan, vocab_size) -> int:
    """Decode the first ``count`` blocks; return the bytes decoded."""
    decoded = 0
    for _block, first_id, span, payload in blocks[:count]:
        partial_frame._decode_region(
            payload,
            first_id=first_id,
            n_tokens=scan["n_tokens"],
            block_size=scan["block_size"],
            vocab_size=vocab_size,
        )
        decoded += span
    return decoded


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "controls.json")
    args = parser.parse_args(argv)
    started = time.time()
    rng = random.Random(SEED)

    workdir = Path(tempfile.mkdtemp(prefix="cdg-cost-002-controls-"))
    classes = [item for item in corpus.build()["classes"] if item["class"] == CLASS]
    H.build_store(workdir, classes)
    store = workdir / CLASS
    default, flagged = H.open_readers(store)
    record = H.active_records(default)[0]
    blob = H._frame_path(store, record["frame_sha256"]).read_bytes()
    scan = partial_frame.scan_frame(blob)
    blocks = blocks_of(blob, H.BLOCK_RECORDS)
    vocab_size = len(default._vocab_list)
    frame_bytes = len(blob)

    out = {
        "experiment": "CDG-COST-002",
        "stage": "D/E controls",
        "class": CLASS,
        "frame_bytes": frame_bytes,
        "n_blocks": len(blocks),
        "block_records": H.BLOCK_RECORDS,
        "pairs": PAIRS,
        "seed": SEED,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": H.machine(),
        "arms": {},
    }

    for name, numerator in (("null", 1), ("half", 2), ("eighth", 8)):
        whole = len(blocks) if name == "null" else max(1, len(blocks) // numerator)
        ratios = []
        a_us = []
        b_us = []
        a_bytes = 0
        b_bytes = 0
        for _ in range(PAIRS):
            coin = rng.random() < 0.5
            if coin:
                started_ns = H.NOW()
                a_bytes = decode(blocks, len(blocks), scan, vocab_size)
                a_us.append(H.us(H.NOW() - started_ns))
                started_ns = H.NOW()
                b_bytes = decode(blocks, whole, scan, vocab_size)
                b_us.append(H.us(H.NOW() - started_ns))
            else:
                started_ns = H.NOW()
                b_bytes = decode(blocks, whole, scan, vocab_size)
                b_us.append(H.us(H.NOW() - started_ns))
                started_ns = H.NOW()
                a_bytes = decode(blocks, len(blocks), scan, vocab_size)
                a_us.append(H.us(H.NOW() - started_ns))
            ratios.append(b_us[-1] / a_us[-1])
        low, high = H.bootstrap_median_ci(ratios, SEED + len(name))
        median = statistics.median(ratios)
        known = b_bytes / a_bytes
        passed = ACCEPT[name][0] <= low and high <= ACCEPT[name][1]
        out["arms"][name] = {
            "arm_a_blocks": len(blocks),
            "arm_b_blocks": whole,
            "arm_a_bytes": a_bytes,
            "arm_b_bytes": b_bytes,
            "known_byte_ratio": known,
            "expected_ratio": EXPECTED[name],
            "accept_band": list(ACCEPT[name]),
            "pairs": len(ratios),
            "arm_a_us_median": statistics.median(a_us),
            "arm_b_us_median": statistics.median(b_us),
            "ratio_median": median,
            "ratio_mean": statistics.fmean(ratios),
            "ratio_ci": [low, high],
            "ci_half_width": (high - low) / 2,
            "accept_band_met": passed,
        }
    out["resolution_floor"] = out["arms"]["null"]["ci_half_width"]
    out["controls_pass"] = all(arm["accept_band_met"] for arm in out["arms"].values())
    out["wall_seconds"] = time.time() - started
    user, system = H.cpu_seconds()
    out["resources"] = {
        "cpu_user_s": user,
        "cpu_system_s": system,
        "vm_hwm_bytes": H.vm_bytes("VmHWM"),
        "rchar_bytes": H.rchar(),
    }
    out["sha256_of_this_file"] = zlib.crc32(json.dumps(out, sort_keys=True).encode())
    default.close()
    flagged.close()
    shutil.rmtree(workdir, ignore_errors=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: out[key] for key in ("controls_pass", "resolution_floor")}, indent=2))
    for name, arm in out["arms"].items():
        print(name, arm["expected_ratio"], [round(value, 4) for value in arm["ratio_ci"]],
              arm["accept_band_met"])
    return 0 if out["controls_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
