#!/usr/bin/env python3
"""CDG-COST-002 measured run: paired, interleaved, per frame class and selectivity.

One invocation writes one result file per (round, profile).  Both arms read the
same frame for the same token set, one after the other, with a seeded coin
deciding which runs first.  Every pair is checked for exact output equivalence;
a mismatched pair invalidates the cell and the run.

Profiles:
    warm     — the OS page cache is left alone (the merged record's profile).
    dropped  — POSIX_FADV_DONTNEED on the frame and its side-car before each
               read (a storage-latency profile, same machine).

Cache states:
    cold     — every in-process cache cleared before the read (the decision pairs)
    resident — the read repeated with those caches left populated (residency term)
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import corpus  # noqa: E402
import harness as H  # noqa: E402

PAIRS = 8
WARM_REPEATS = 2
LEVELS = ("rand1", "rand4", "rand16", "hot1", "hot4", "all")
SEED = 20261215
PROTOCOL = HERE / "PROTOCOL.md"


def cell_rng(round_id: int, profile: str, name: str, level: str) -> random.Random:
    return random.Random(zlib.crc32(f"{SEED}/{round_id}/{profile}/{name}/{level}".encode()))


def token_sets(engine, record: dict, level: str) -> tuple[int, ...]:
    """The token ids one level names, from the frame's own posting keys."""
    frame = engine._frame(record)
    ids = sorted(frame.positions)
    if level == "all":
        return tuple(ids)
    if level.startswith("hot"):
        by_frequency = sorted(ids, key=lambda token_id: (-len(frame.positions[token_id]), token_id))
        return tuple(by_frequency[: int(level[3:])])
    count = int(level[4:])
    rng = cell_rng(0, "selection", record["document_id"], level)
    return tuple(sorted(rng.sample(ids, min(count, len(ids)))))


def run_cell(default, flagged, record, level, *, drop, round_id, profile) -> dict:
    token_ids = token_sets(default, record, level)
    rng = cell_rng(round_id, profile, record["document_id"], level)
    full_us, partial_us, ratios, bytes_full, bytes_partial = [], [], [], [], []
    equivalent = True
    mismatches = 0
    for _ in range(PAIRS):
        coin = rng.random() < 0.5
        if coin:
            a = H.count(default, flagged, record, token_ids, drop=drop, use_flag=False)
            b = H.count(default, flagged, record, token_ids, drop=drop, use_flag=True)
        else:
            b = H.count(default, flagged, record, token_ids, drop=drop, use_flag=True)
            a = H.count(default, flagged, record, token_ids, drop=drop, use_flag=False)
        if (a["count"], a["starts"]) != (b["count"], b["starts"]):
            equivalent = False
            mismatches += 1
        full_us.append(a["us"])
        partial_us.append(b["us"])
        bytes_full.append(a["rchar"])
        bytes_partial.append(b["rchar"])
        ratios.append(b["us"] / a["us"])
    low, high = H.bootstrap_median_ci(ratios, SEED + round_id)
    # Prime each engine on its own, so the residency term starts from "this
    # engine has just answered this exact query" on both arms and on neither
    # engine is the other arm's clear visible.
    H.clear_one(default)
    H.count_warm(default, flagged, record, token_ids, use_flag=False)
    H.clear_one(flagged)
    H.count_warm(default, flagged, record, token_ids, use_flag=True)
    warm = {"full_us": [], "partial_us": []}
    for _ in range(WARM_REPEATS):
        coin = rng.random() < 0.5
        if coin:
            warm["full_us"].append(H.count_warm(default, flagged, record, token_ids, use_flag=False)["us"])
            warm["partial_us"].append(H.count_warm(default, flagged, record, token_ids, use_flag=True)["us"])
        else:
            warm["partial_us"].append(H.count_warm(default, flagged, record, token_ids, use_flag=True)["us"])
            warm["full_us"].append(H.count_warm(default, flagged, record, token_ids, use_flag=False)["us"])
    parts = H.decompose(
        flagged,
        record,
        token_ids,
        drop=drop,
        blob=H._frame_path(default.root, record["frame_sha256"]).read_bytes(),
    )
    return {
        "round": round_id,
        "profile": profile,
        "document_id": record["document_id"],
        "level": level,
        "k": len(token_ids),
        "token_ids": list(token_ids),
        "pairs": PAIRS,
        "equivalent": equivalent,
        "mismatched_pairs": mismatches,
        "count": None,
        "t_full_us_median": statistics.median(full_us),
        "t_full_us_mean": statistics.fmean(full_us),
        "t_partial_us_median": statistics.median(partial_us),
        "t_partial_us_mean": statistics.fmean(partial_us),
        "ratio_median": statistics.median(ratios),
        "ratio_ci": [low, high],
        "partial_faster_pairs": sum(1 for ratio in ratios if ratio < 1.0),
        "bytes_full_median": statistics.median(bytes_full),
        "bytes_partial_median": statistics.median(bytes_partial),
        "warm_full_us_median": (statistics.median(warm["full_us"]) if warm["full_us"] else None),
        "warm_partial_us_median": (
            statistics.median(warm["partial_us"]) if warm["partial_us"] else None
        ),
        "warm_ratio": (
            statistics.median(warm["partial_us"]) / statistics.median(warm["full_us"])
            if warm["full_us"] and statistics.median(warm["full_us"])
            else None
        ),
        "blocks_fetched": parts["blocks_fetched"],
        "theta_bytes": parts["selectivity_bytes"],
        "theta_blocks": parts["selectivity_blocks"],
        "theta_records": parts["selectivity_records"],
        "decomposition": {
            key: parts[key]
            for key in (
                "frame_bytes",
                "sidecar_bytes",
                "n_blocks",
                "n_tokens",
                "n_distinct",
                "t_index_us",
                "t_body_us",
                "t_query_us",
                "t_full_read_us",
                "t_full_decode_us",
                "b_frame_ranges",
                "b_entries",
                "region_bytes_mean",
                "region_count",
                "t_region_decode_us_mean",
                "t_region_digest_us_mean",
            )
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", default="1,2,3")
    parser.add_argument("--profiles", default="warm,dropped")
    parser.add_argument("--workdir", type=Path, default=HERE / ".work")
    parser.add_argument("--outdir", type=Path, default=HERE / "results")
    parser.add_argument("--only-class", default=None)
    args = parser.parse_args(argv)
    rounds = [int(item) for item in args.rounds.split(",") if item]
    profiles = [item for item in args.profiles.split(",") if item]
    protocol_sha256 = H.sha256_file(PROTOCOL)
    started = time.time()

    args.workdir.mkdir(parents=True, exist_ok=True)
    classes = corpus.build()["classes"]
    stores = args.workdir / "stores"
    marker = stores / ".built"
    if not marker.exists():
        facts = H.build_store(stores, classes)
        args.outdir.mkdir(parents=True, exist_ok=True)
        (args.outdir / "build-facts.json").write_text(
            json.dumps(facts, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        marker.write_text("built\n", encoding="utf-8")

    for round_id in rounds:
        for profile in profiles:
            drop = profile == "dropped"
            snapshot = {
                "experiment": "CDG-COST-002",
                "protocol": "research/cdg-cost-002/PROTOCOL.md",
                "protocol_sha256": protocol_sha256,
                "block_records": H.BLOCK_RECORDS,
                "memory_budget_bytes": H.BUDGET_BYTES,
                "seed": SEED,
                "round": round_id,
                "profile": profile,
                "page_cache_dropped": drop,
                "pairs_per_cell": PAIRS,
                "warm_repeats": WARM_REPEATS,
                "levels": list(LEVELS),
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "machine": H.machine(),
                "classes": {},
            }
            for item in classes:
                name = item["class"]
                if args.only_class and name != args.only_class:
                    continue
                store = stores / name
                default, flagged = H.open_readers(store)
                records = H.active_records(default)
                drop_ok = True
                for record in records:
                    drop_ok = H.drop_page_cache(H._frame_path(store, record["frame_sha256"])) and drop_ok
                cells = []
                reference = None
                for level in LEVELS:
                    for record in records:
                        cell = run_cell(
                            default, flagged, record, level,
                            drop=drop, round_id=round_id, profile=profile,
                        )
                        if reference is None:
                            reference = cell["decomposition"]
                        cells.append(cell)
                default.close()
                flagged.close()
                setup = H.setup_costs(store, records)
                item_meta = cells[0]["decomposition"]
                snapshot["classes"][name] = {
                    "frame_bytes": statistics.fmean(parts["frame_bytes"] for parts in (cell["decomposition"] for cell in cells)),
                    "n_blocks": item_meta["n_blocks"],
                    "n_distinct": item_meta["n_distinct"],
                    "sidecar_bytes": item_meta["sidecar_bytes"],
                    "drop_page_cache_worked": drop_ok,
                    "active_frames": len(records),
                    "setup": {
                        "build_mean_us": setup["build_mean_us"],
                        "write_mean_us": setup["write_mean_us"],
                        "total_mean_us": setup["total_mean_us"],
                    },
                    "reference": reference,
                    "cells": cells,
                }
                print(f"round {round_id} {profile} {name}: {len(cells)} cells", flush=True)
            target = args.outdir / f"cost-r{round_id}-{profile}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            snapshot["file"] = target.name
            snapshot["wall_seconds"] = time.time() - started
            user, system = H.cpu_seconds()
            snapshot["resources"] = {
                "cpu_user_s": user,
                "cpu_system_s": system,
                "vm_hwm_bytes": H.vm_bytes("VmHWM"),
                "rchar_bytes": H.rchar(),
            }
            target.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"wrote {target}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
