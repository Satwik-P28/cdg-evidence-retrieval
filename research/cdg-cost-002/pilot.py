#!/usr/bin/env python3
"""Exploratory calibration for CDG-COST-002 — not a measured run.

It builds one store per size class, prints the frame bytes and block counts each
class really produces, and times one full read and one one-token partial read so
the protocol's sample size can be set from measured cost rather than a guess.

Every number this prints is exploratory and is reported as such.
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


def main() -> int:
    started = time.time()
    workdir = Path(tempfile.mkdtemp(prefix="cdg-cost-002-pilot-"))
    facts = H.build_store(workdir, corpus.build()["classes"])
    out = {"classes": []}
    for item in corpus.build()["classes"]:
        name = item["class"]
        store = workdir / name
        default, flagged = H.open_readers(store)
        records = H.active_records(default)
        rows = []
        for record in records[:2]:
            digest = record["frame_sha256"]
            frame_bytes = H._frame_path(store, digest).stat().st_size
            token_ids = tuple(record_tokens(default, record)[:1])
            parts = H.decompose(flagged, record, token_ids, drop=False,
                                blob=H._frame_path(store, digest).read_bytes())
            rows.append(
                {
                    "frame_bytes": frame_bytes,
                    "n_tokens": parts["n_tokens"],
                    "n_distinct": parts["n_distinct"],
                    "n_blocks": parts["n_blocks"],
                    "sidecar_bytes": parts["sidecar_bytes"],
                    "sidecar_share": parts["sidecar_bytes"] / frame_bytes,
                    "t_full_read_us": parts["t_full_read_us"],
                    "t_full_decode_us": parts["t_full_decode_us"],
                    "t_index_us": parts["t_index_us"],
                    "t_body_us": parts["t_body_us"],
                    "t_query_us": parts["t_query_us"],
                    "t_region_decode_us_mean": parts["t_region_decode_us_mean"],
                    "region_bytes_mean": parts["region_bytes_mean"],
                }
            )
        default.close()
        flagged.close()
        out["classes"].append({"class": name, "rows": rows})
    out["build"] = {key: {"frames_on_disk": value["frames_on_disk"]} for key, value in facts.items()}
    out["wall_seconds"] = time.time() - started
    user, system = H.cpu_seconds()
    out["resources"] = {
        "cpu_user_s": user,
        "cpu_system_s": system,
        "vm_hwm_bytes": H.vm_bytes("VmHWM"),
        "rchar_bytes": H.rchar(),
    }
    out["machine"] = H.machine()
    shutil.rmtree(workdir, ignore_errors=True)
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results" / "pilot.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"classes": [(c["class"], [r["frame_bytes"] for r in c["rows"]]) for c in out["classes"]], "wall_seconds": out["wall_seconds"], "resources": out["resources"]}, indent=2))
    return 0


def record_tokens(engine, record):
    """Distinct token ids present in the record's frame, ascending."""
    frame = engine._frame(record)
    return sorted(frame.positions)


if __name__ == "__main__":
    raise SystemExit(main())
