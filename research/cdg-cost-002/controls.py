#!/usr/bin/env python3
"""Stage D/E controls for CDG-COST-002, as amended in PROTOCOL-AMENDMENT-1.md.

Four arms, each with a ratio that is known before the timing starts:

* ``null``        — both arms decode every block of the frame.  Expected 1.0.
* ``unit2``       — both arms decode the *same* payload, once and twice.
                    Expected 0.5 by identity of the work.
* ``unit8``       — the same payload, once and eight times.  Expected 0.125.
* ``blocks_half`` — both arms decode real blocks; arm B decodes the first half.
                    Expected = the arms' own byte ratio, printed.

Attempt 1 (`results/controls-attempt-1.json`) used block-count halves and
expected 0.5 and 0.125; it failed at 0.806 and 0.480 because the first blocks hold
the most positions.  The amendment records that and replaces the arms above.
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import corpus  # noqa: E402
import harness as H  # noqa: E402
from cdg import partial_frame  # noqa: E402

PAIRS = 40
SEED = 20261215
CLASS = "S4"
EXPECTED = {"null": 1.0, "unit2": 0.5, "unit8": 0.125}
ACCEPT = {"null": (0.90, 1.10), "unit2": (0.40, 0.62), "unit8": (0.08, 0.18)}
RELATIVE_TOLERANCE = 0.25


def blocks_of(blob: bytes, block_records: int) -> list[tuple[int, int, int, bytes]]:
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


def decode_blocks(blocks, count, scan, vocab_size) -> int:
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


def decode_repeats(block, copies, scan, vocab_size) -> int:
    _block, first_id, span, payload = block
    for _ in range(copies):
        partial_frame._decode_region(
            payload,
            first_id=first_id,
            n_tokens=scan["n_tokens"],
            block_size=scan["block_size"],
            vocab_size=vocab_size,
        )
    return span * copies


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "controls.json")
    args = parser.parse_args(argv)
    started_wall = time.time()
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
    unit_block = blocks[len(blocks) // 2]
    # Warm-up: one decode of the unit payload before any pair is timed.
    decode_repeats(unit_block, 1, scan, vocab_size)

    out = {
        "experiment": "CDG-COST-002",
        "stage": "D/E controls, amended set",
        "amendment": "research/cdg-cost-002/PROTOCOL-AMENDMENT-1.md",
        "class": CLASS,
        "frame_bytes": len(blob),
        "n_blocks": len(blocks),
        "block_records": H.BLOCK_RECORDS,
        "unit_block_span": unit_block[2],
        "pairs": PAIRS,
        "seed": SEED,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": H.machine(),
        "arms": {},
    }

    for name in ("null", "unit2", "unit8", "blocks_half"):
        ratios, a_us, b_us = [], [], []
        a_bytes = b_bytes = 0
        for _ in range(PAIRS):
            coin = rng.random() < 0.5
            if coin:
                started = H.NOW()
                if name == "null":
                    a_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                elif name == "unit2":
                    a_bytes = decode_repeats(unit_block, 2, scan, vocab_size)
                elif name == "unit8":
                    a_bytes = decode_repeats(unit_block, 8, scan, vocab_size)
                else:
                    a_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                a_us.append(H.us(H.NOW() - started))
                started = H.NOW()
                if name == "null":
                    b_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                elif name in ("unit2", "unit8"):
                    b_bytes = decode_repeats(unit_block, 1, scan, vocab_size)
                else:
                    b_bytes = decode_blocks(blocks, len(blocks) // 2, scan, vocab_size)
                b_us.append(H.us(H.NOW() - started))
            else:
                started = H.NOW()
                if name == "null":
                    b_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                elif name in ("unit2", "unit8"):
                    b_bytes = decode_repeats(unit_block, 1, scan, vocab_size)
                else:
                    b_bytes = decode_blocks(blocks, len(blocks) // 2, scan, vocab_size)
                b_us.append(H.us(H.NOW() - started))
                started = H.NOW()
                if name == "null":
                    a_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                elif name == "unit2":
                    a_bytes = decode_repeats(unit_block, 2, scan, vocab_size)
                elif name == "unit8":
                    a_bytes = decode_repeats(unit_block, 8, scan, vocab_size)
                else:
                    a_bytes = decode_blocks(blocks, len(blocks), scan, vocab_size)
                a_us.append(H.us(H.NOW() - started))
            ratios.append(b_us[-1] / a_us[-1])
        low, high = H.bootstrap_median_ci(ratios, SEED + len(name))
        known = b_bytes / a_bytes
        if name in ACCEPT:
            expected = EXPECTED[name]
            band = list(ACCEPT[name])
            passed = band[0] <= low and high <= band[1]
        else:
            expected = known
            band = [known * (1 - RELATIVE_TOLERANCE), known * (1 + RELATIVE_TOLERANCE)]
            passed = band[0] <= statistics.median(ratios) <= band[1]
        out["arms"][name] = {
            "arm_a_bytes": a_bytes,
            "arm_b_bytes": b_bytes,
            "known_byte_ratio": known,
            "expected_ratio": expected,
            "accept_band": band,
            "pairs": len(ratios),
            "arm_a_us_median": statistics.median(a_us),
            "arm_b_us_median": statistics.median(b_us),
            "ratio_median": statistics.median(ratios),
            "ratio_mean": statistics.fmean(ratios),
            "ratio_ci": [low, high],
            "ci_half_width": (high - low) / 2,
            "accept_band_met": passed,
        }
    out["resolution_floor"] = out["arms"]["null"]["ci_half_width"]
    out["controls_pass"] = all(arm["accept_band_met"] for arm in out["arms"].values())
    out["wall_seconds"] = time.time() - started_wall
    user, system = H.cpu_seconds()
    out["resources"] = {
        "cpu_user_s": user,
        "cpu_system_s": system,
        "vm_hwm_bytes": H.vm_bytes("VmHWM"),
        "rchar_bytes": H.rchar(),
    }
    default.close()
    flagged.close()
    shutil.rmtree(workdir, ignore_errors=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for name, arm in out["arms"].items():
        print(
            f"{name:12s} expected={arm['expected_ratio']:.4f} "
            f"ci={[round(value, 4) for value in arm['ratio_ci']]} "
            f"band={[round(value, 4) for value in arm['accept_band']]} "
            f"{'pass' if arm['accept_band_met'] else 'FAIL'}"
        )
    print(json.dumps({"controls_pass": out["controls_pass"],
                      "resolution_floor": out["resolution_floor"]}, indent=2))
    return 0 if out["controls_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
