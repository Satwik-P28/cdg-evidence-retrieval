#!/usr/bin/env python3
"""Per-frame preprocessing cost: build the side-car, then write it durably.

The measured run sampled three frames per class, and one `fsync` stall in one
round moved a class mean from 31 ms to 2,246 ms. This script replaces that
three-sample mean with 15 samples per class (3 frames x 5 repeats) and reports
median, minimum and maximum. It measures a per-frame quantity only; it does not
re-run any paired comparison.

Build and write are timed separately, because they are different costs: the build
is CPU work proportional to frame bytes, the write is an `fsync` whose latency
belongs to the filesystem and not to the index.
"""

from __future__ import annotations

import json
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

REPEATS = 5


def main() -> int:
    started_wall = time.time()
    workdir = Path(tempfile.mkdtemp(prefix="cdg-cost-002-setup-"))
    H.build_store(workdir, corpus.build()["classes"])
    out = {
        "experiment": "CDG-COST-002",
        "stage": "per-frame preprocessing cost",
        "protocol": "research/cdg-cost-002/PROTOCOL.md",
        "protocol_sha256": H.sha256_file(HERE / "PROTOCOL.md"),
        "repeats_per_frame": REPEATS,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": H.machine(),
        "block_records": H.BLOCK_RECORDS,
        "classes": {},
    }
    for item in corpus.build()["classes"]:
        name = item["class"]
        store = workdir / name
        default, _flagged = H.open_readers(store)
        records = H.active_records(default)
        scratch = store / "setup-scratch"
        scratch.mkdir(exist_ok=True)
        build_us, write_us, sizes = [], [], []
        for record in records:
            digest = record["frame_sha256"]
            blob = H._frame_path(store, digest).read_bytes()
            for repeat in range(REPEATS):
                started = H.NOW()
                data = partial_frame.build_index(blob, block_records=H.BLOCK_RECORDS)
                build_us.append(H.us(H.NOW() - started))
                target = scratch / f"{digest}-{repeat}.pbi"
                started = H.NOW()
                partial_frame.write_index(target, data)
                write_us.append(H.us(H.NOW() - started))
                target.unlink()
            sizes.append(len(data))
        default.close()
        shutil.rmtree(scratch, ignore_errors=True)
        out["classes"][name] = {
            "sample": len(build_us),
            "frames": len(records),
            "frame_bytes": statistics.median(
                H._frame_path(store, record["frame_sha256"]).stat().st_size
                for record in records
            ),
            "sidecar_bytes": statistics.median(sizes),
            "build_us": {"median": statistics.median(build_us), "min": min(build_us), "max": max(build_us)},
            "write_us": {"median": statistics.median(write_us), "min": min(write_us), "max": max(write_us)},
            "total_us": {
                "median": statistics.median(build_us) + statistics.median(write_us),
                "min": min(build_us) + min(write_us),
                "max": max(build_us) + max(write_us),
            },
        }
        print(name, {key: round(out["classes"][name]["total_us"][key]) for key in ("median", "min", "max")}, flush=True)
    out["wall_seconds"] = time.time() - started_wall
    user, system = H.cpu_seconds()
    out["resources"] = {
        "cpu_user_s": user,
        "cpu_system_s": system,
        "vm_hwm_bytes": H.vm_bytes("VmHWM"),
        "rchar_bytes": H.rchar(),
    }
    target = HERE / "results" / "setup.json"
    target.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.rmtree(workdir, ignore_errors=True)
    print("wrote", target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
