#!/usr/bin/env python3
"""CDG-ROUTE-001 pilot: what one routing decision costs, before any side-car read.

The work order allows at most one new bounded local pilot, and this is it.  It
does not time the two read paths — CDG-COST-002 already published those, 540
cells, and this record consumes them.  It times only the three decision variants
`PROTOCOL.md` §3.2 defines:

    cheap     metadata access (one stat, two manifest lookups, one record read),
              token inspection (distinct count, id sum) and cache-state checks
    entries   the same, plus the side-car header and every 44-byte entry, which
              is the cheapest way to learn ``e`` and ``theta`` exactly
    traverse  the merged engine's own side-car path: ``_frame_index`` (read the
              whole side-car, hash it against the manifest entry, parse the
              header) plus ``read_tokens`` (one search per token id, one region
              read and decode per touched block)

It also validates that the `entries` variant computes the *same* decision the
published cells are about: its touched blocks and its byte selectivity must match
CDG-COST-002's measured ``blocks_fetched`` and ``theta_bytes``.

The frozen protocol's digest is checked before anything runs.  A changed
protocol stops the pilot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COST = ROOT / "research" / "cdg-cost-002"
sys.path.insert(0, str(COST))

import corpus  # noqa: E402  (the same generator and seed as CDG-COST-002)
import harness as H  # noqa: E402  (its store build and its I/O counters)

from cdg.partial_frame import ENTRY_BYTES, HEADER_BYTES  # noqa: E402

NOW = time.perf_counter_ns
LEVELS = ("rand1", "rand4", "rand16", "hot1", "hot4", "all")
SEED = 20261215
CLASS_ORDER = ("S1", "S2", "S3", "S4", "S5")

# Header field offsets in the CDGPB3 layout (magic 8 + identity 32 + 10 u32).
_N_DISTINCT_AT = 8 + 32 + 4
_LAST_ID_AT = 8 + 32 + 5 * 4
_N_BLOCKS_AT = 8 + 32 + 7 * 4

FROZEN = HERE / "FROZEN.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_frozen() -> dict:
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    out = {}
    for relative, expected in frozen["frozen_files"].items():
        actual = sha256_file(ROOT / relative)
        out[relative] = {"expected": expected, "actual": actual, "ok": actual == expected}
    if not all(item["ok"] for item in out.values()):
        raise SystemExit("frozen file changed: " + json.dumps(out, indent=2))
    out["_protocol_sha256"] = frozen["frozen_files"][
        "research/cdg-route-001/PROTOCOL.md"
    ]
    out["_prior_art_sha256"] = frozen["frozen_files"][
        "research/cdg-route-001/PRIOR-ART.md"
    ]
    return out


# --------------------------------------------------------------- the features


def metadata_access(engine, record, frame_path: Path):
    """F from one stat, S from the manifest map, n_tokens from the record."""
    frame_bytes = frame_path.stat().st_size
    digest = record["frame_sha256"]
    entry = engine._frame_indexes.get(digest)
    sidecar_bytes = entry["bytes"] if entry is not None else 0
    return frame_bytes, sidecar_bytes, record["n_tokens"]


def token_inspection(token_ids):
    """The query's own cheap summaries: how many distinct ids, and their sum."""
    distinct = len(set(token_ids))
    total = sum(token_ids)
    return distinct, total


def cache_state(engine, record, token_ids):
    """In-process cache residency, by membership test only. No side-car, no I/O."""
    digest = record["frame_sha256"]
    index_resident = digest in engine._frame_index_cache
    posts_resident = bool(token_ids) and (digest, int(token_ids[0])) in engine._partial_cache
    return index_resident, posts_resident


def cheap_decision(engine, record, frame_path: Path, token_ids):
    frame_bytes, sidecar_bytes, n_tokens = metadata_access(engine, record, frame_path)
    distinct, total = token_inspection(token_ids)
    index_resident, posts_resident = cache_state(engine, record, token_ids)
    return (
        frame_bytes,
        sidecar_bytes,
        n_tokens,
        distinct,
        total,
        index_resident,
        posts_resident,
    )


def entries_decision(record, frame_path: Path, index_path: Path, token_ids):
    """The cheapest decision that knows ``e`` and ``theta`` exactly.

    Reads the side-car header and every entry, and nothing else: no region read,
    no digest over a region, no decode.  The touched blocks are a binary search
    over the entries' first token ids.
    """
    frame_bytes = frame_path.stat().st_size
    handle = os.open(os.fspath(index_path), os.O_RDONLY)
    try:
        header = os.pread(handle, HEADER_BYTES, 0)
        if len(header) != HEADER_BYTES:
            raise RuntimeError("side-car header is short")
        n_distinct = struct.unpack_from("<I", header, _N_DISTINCT_AT)[0]
        last_id = struct.unpack_from("<I", header, _LAST_ID_AT)[0]
        n_blocks = struct.unpack_from("<I", header, _N_BLOCKS_AT)[0]
        raw = os.pread(handle, ENTRY_BYTES * n_blocks, HEADER_BYTES)
    finally:
        os.close(handle)
    if len(raw) != ENTRY_BYTES * n_blocks:
        raise RuntimeError("side-car entry table is short")
    first_ids = []
    spans = []
    for block in range(n_blocks):
        offset, span, first_id = struct.unpack_from("<III", raw, block * ENTRY_BYTES)
        first_ids.append(first_id)
        spans.append(span)
    touched = set()
    for token_id in set(int(item) for item in token_ids):
        if token_id < 0 or token_id >= last_id:
            continue
        low, high = 0, n_blocks - 1
        found = None
        while low <= high:
            middle = (low + high) // 2
            if first_ids[middle] <= token_id:
                found = middle
                low = middle + 1
            else:
                high = middle - 1
        if found is not None:
            touched.add(found)
    blocks = len(touched)
    theta = sum(spans[block] for block in touched) / frame_bytes if frame_bytes else 0.0
    return {
        "frame_bytes": frame_bytes,
        "n_blocks": n_blocks,
        "n_distinct": n_distinct,
        "blocks": blocks,
        "theta": theta,
    }


def traverse_decision(engine, record, token_ids):
    """The merged engine's own path: parse the side-car, then search and fetch."""
    index = engine._frame_index(record)
    if index is None:
        raise RuntimeError("side-car absent: the flagged path would fall back")
    fetched = index.read_tokens(
        H._frame_path(engine.root, record["frame_sha256"]),
        token_ids,
        vocab_size=len(engine._vocab_list),
    )
    return index, fetched


# ------------------------------------------------------------------- timing


def timed(function, repetitions: int) -> list[float]:
    out = []
    for _ in range(repetitions):
        started = NOW()
        function()
        out.append(H.us(NOW() - started))
    return out


def token_sets(engine, record: dict, level: str) -> tuple[int, ...]:
    """The published cells' token sets, by the published seeding rule."""
    frame = engine._frame(record)
    ids = sorted(frame.positions)
    if level == "all":
        return tuple(ids)
    if level.startswith("hot"):
        by_frequency = sorted(
            ids, key=lambda token_id: (-len(frame.positions[token_id]), token_id)
        )
        return tuple(by_frequency[: int(level[3:])])
    count = int(level[4:])
    import random
    import zlib

    rng = random.Random(
        zlib.crc32(f"{SEED}/0/selection/{record['document_id']}/{level}".encode())
    )
    return tuple(sorted(rng.sample(ids, min(count, len(ids)))))


# ------------------------------------------------------------------- driver


def load_published(theta_source: str) -> dict:
    """Published theta and block counts per (class, level, document)."""
    path = COST / "results" / f"cost-r1-{theta_source}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    table = {}
    for class_name, block in data["classes"].items():
        for cell in block["cells"]:
            key = (class_name, cell["level"], cell["document_id"])
            table[key] = {
                "theta": cell["theta_bytes"],
                "blocks": cell["blocks_fetched"],
                "k": cell["k"],
                "t_full": cell["t_full_us_median"],
                "t_partial": cell["t_partial_us_median"],
                "resident_full": cell["warm_full_us_median"],
                "resident_partial": cell["warm_partial_us_median"],
            }
    return table


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, default=HERE / ".work")
    parser.add_argument("--outdir", type=Path, default=HERE / "results")
    parser.add_argument("--cheap-reps", type=int, default=200)
    parser.add_argument("--entries-reps", type=int, default=5)
    parser.add_argument("--traverse-reps", type=int, default=5)
    args = parser.parse_args(argv)

    started_wall = time.time()
    frozen = check_frozen()
    protocol_sha256 = frozen["_protocol_sha256"]

    args.workdir.mkdir(parents=True, exist_ok=True)
    classes = corpus.build()["classes"]
    stores = args.workdir / "stores"
    marker = stores / ".built"
    if not marker.exists():
        facts = H.build_store(stores, classes)
        marker.write_text("built\n", encoding="utf-8")
    else:
        facts = {}
        for item in classes:
            store = stores / item["class"]
            frames = sorted((store / "frames").rglob("*.bin"))
            facts[item["class"]] = {
                "frames_on_disk": len(frames),
                "frame_bytes": {path.stem: path.stat().st_size for path in frames},
            }

    published_build = json.loads(
        (COST / "results" / "build-facts.json").read_text(encoding="utf-8")
    )
    build_matches = {}
    for name in CLASS_ORDER:
        mine = facts[name]["frame_bytes"]
        theirs = published_build[name]["frame_bytes"]
        size_match = sorted(mine.values()) == sorted(theirs.values())
        digest_match = sorted(mine) == sorted(theirs)
        build_matches[name] = {
            "sizes_equal_to_published": size_match,
            "frame_digests_equal_to_published": digest_match,
            "frames": len(mine),
        }

    # The timer's own floor: the same wrapper around a call that does nothing.
    empty_floor = timed(lambda: None, 2_000)

    published_warm = load_published("warm")
    published_dropped = load_published("dropped")

    units = []
    for class_name in CLASS_ORDER:
        store = stores / class_name
        default, flagged = H.open_readers(store)
        records = H.active_records(default)
        for profile in ("warm", "dropped"):
            drop = profile == "dropped"
            published = published_warm if profile == "warm" else published_dropped
            for record in records:
                frame_path = H._frame_path(store, record["frame_sha256"])
                index_path = H._frame_index_path(store, record["frame_sha256"])
                for level in LEVELS:
                    token_ids = token_sets(default, record, level)
                    key = (class_name, level, record["document_id"])
                    ref = published[key]
                    unit = {
                        "class": class_name,
                        "document_id": record["document_id"],
                        "level": level,
                        "profile": profile,
                        "k": len(token_ids),
                        "token_id_sum": int(sum(token_ids)),
                        "frame_bytes": frame_path.stat().st_size,
                        "sidecar_bytes": flagged._frame_indexes[record["frame_sha256"]]["bytes"],
                        "published": {
                            "theta": ref["theta"],
                            "blocks": ref["blocks"],
                            "k": ref["k"],
                        },
                    }
                    for state in ("cold", "resident"):
                        if state == "resident":
                            # Populate both engines' caches the way a repeat would
                            # find them: this engine has just answered this query.
                            flagged._count_positional(record, token_ids)
                        else:
                            H.clear_all(default)
                            H.clear_all(flagged)
                            if drop:
                                H.drop_page_cache(frame_path)
                                H.drop_page_cache(index_path)
                        # -- cheap, measured twice back-to-back for the null
                        # control, and twice for the determinism control
                        cheap_runs = timed(
                            lambda: cheap_decision(flagged, record, frame_path, token_ids),
                            args.cheap_reps,
                        )
                        cheap_repeat = timed(
                            lambda: cheap_decision(flagged, record, frame_path, token_ids),
                            args.cheap_reps,
                        )
                        decision_once = cheap_decision(flagged, record, frame_path, token_ids)
                        decision_twice = cheap_decision(flagged, record, frame_path, token_ids)
                        part_meta = timed(
                            lambda: metadata_access(flagged, record, frame_path),
                            args.cheap_reps,
                        )
                        part_tokens = timed(
                            lambda: token_inspection(token_ids), args.cheap_reps
                        )
                        part_cache = timed(
                            lambda: cache_state(flagged, record, token_ids),
                            args.cheap_reps,
                        )
                        # -- entries
                        entries_runs = timed(
                            lambda: entries_decision(
                                record, frame_path, index_path, token_ids
                            ),
                            args.entries_reps,
                        )
                        entries_value = entries_decision(
                            record, frame_path, index_path, token_ids
                        )
                        # -- traverse
                        if state == "cold":
                            def run_traverse():
                                H.clear_all(flagged)
                                if drop:
                                    H.drop_page_cache(frame_path)
                                    H.drop_page_cache(index_path)
                                traverse_decision(flagged, record, token_ids)
                        else:
                            def run_traverse():
                                traverse_decision(flagged, record, token_ids)

                        traverse_runs = timed(run_traverse, args.traverse_reps)
                        unit[state] = {
                            "cheap_us": statistics.median(cheap_runs),
                            "cheap_us_repeat": statistics.median(cheap_repeat),
                            "decision_deterministic": decision_once == decision_twice,
                            "cheap_parts_us": {
                                "metadata": statistics.median(part_meta),
                                "tokens": statistics.median(part_tokens),
                                "cache_state": statistics.median(part_cache),
                            },
                            "entries_us": statistics.median(entries_runs),
                            "traverse_us": statistics.median(traverse_runs),
                            "entries_blocks": entries_value["blocks"],
                            "entries_theta": entries_value["theta"],
                            "n_blocks": entries_value["n_blocks"],
                            "index_resident": bool(
                                state == "resident"
                                and record["frame_sha256"] in flagged._frame_index_cache
                            ),
                        }
                        H.clear_all(flagged)
                        if drop:
                            H.drop_page_cache(frame_path)
                            H.drop_page_cache(index_path)
                    units.append(unit)
        default.close()
        flagged.close()
        print(f"{class_name}: {len(units)} units so far", flush=True)

    # ------------------------------------------------------------- controls
    cheap_all = [unit[state]["cheap_us"] for unit in units for state in ("cold", "resident")]
    traverse_all = [
        unit[state]["traverse_us"] for unit in units for state in ("cold", "resident")
    ]
    ratio_floor = {}
    for unit in units:
        for state in ("cold", "resident"):
            ratio_floor[f"{unit['class']}/{unit['level']}/{state}"] = (
                unit[state]["traverse_us"] / max(unit[state]["cheap_us"], 1e-9)
            )

    identity_failures = []
    for unit in units:
        for state in ("cold", "resident"):
            measured = unit[state]
            if measured["entries_blocks"] != unit["published"]["blocks"]:
                identity_failures.append(
                    {
                        "class": unit["class"],
                        "level": unit["level"],
                        "document_id": unit["document_id"],
                        "profile": unit["profile"],
                        "state": state,
                        "field": "blocks",
                        "computed": measured["entries_blocks"],
                        "published": unit["published"]["blocks"],
                    }
                )
            if abs(measured["entries_theta"] - unit["published"]["theta"]) > 0.02:
                identity_failures.append(
                    {
                        "class": unit["class"],
                        "level": unit["level"],
                        "document_id": unit["document_id"],
                        "profile": unit["profile"],
                        "state": state,
                        "field": "theta",
                        "computed": measured["entries_theta"],
                        "published": unit["published"]["theta"],
                    }
                )

    # Null control: two back-to-back measurements of the same cheap decision,
    # as medians of the first and second half of the runs, per unit.
    null_ratios = []
    for unit in units:
        for state in ("cold", "resident"):
            first = unit[state]["cheap_us"]
            second = unit[state].get("cheap_us_repeat")
            if second is not None:
                null_ratios.append(max(first, second) / max(min(first, second), 1e-9))

    per_class_ratio = {}
    for class_name in CLASS_ORDER:
        values = [
            ratio_floor[f"{class_name}/{level}/{state}"]
            for level in LEVELS
            for state in ("cold", "resident")
            if f"{class_name}/{level}/{state}" in ratio_floor
        ]
        per_class_ratio[class_name] = min(values) if values else None

    deterministic = all(
        unit[state]["decision_deterministic"] for unit in units for state in ("cold", "resident")
    )
    null_within_25pc = all(
        max(unit[state]["cheap_us"], unit[state]["cheap_us_repeat"])
        <= 1.25 * min(unit[state]["cheap_us"], unit[state]["cheap_us_repeat"])
        for unit in units
        for state in ("cold", "resident")
    )

    controls = {
        "cheap_positive_every_unit": all(value > 0 for value in cheap_all),
        "null_within_25pc_every_unit": null_within_25pc,
        "decision_deterministic_every_unit": deterministic,
        "cheap_median_us": statistics.median(cheap_all),
        "traverse_median_us": statistics.median(traverse_all),
        "traverse_over_cheap_min_by_class": per_class_ratio,
        "traverse_at_least_10x_every_class": all(
            value is not None and value >= 10.0 for value in per_class_ratio.values()
        ),
        "decision_identity_failures": identity_failures[:40],
        "decision_identity_units_checked": len(units) * 2,
        "decision_identity_ok": not identity_failures,
    }
    controls["ok"] = bool(
        controls["cheap_positive_every_unit"]
        and controls["null_within_25pc_every_unit"]
        and controls["decision_deterministic_every_unit"]
        and controls["traverse_at_least_10x_every_class"]
        and controls["decision_identity_ok"]
    )

    user, system = H.cpu_seconds()
    result = {
        "experiment": "CDG-ROUTE-001",
        "stage": "pilot: cost of the routing decision",
        "protocol": "research/cdg-route-001/PROTOCOL.md",
        "protocol_sha256": protocol_sha256,
        "prior_art_sha256": frozen["_prior_art_sha256"],
        "frozen_check": {key: value for key, value in frozen.items() if not key.startswith("_")},
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": H.machine(),
        "block_records": H.BLOCK_RECORDS,
        "seed": SEED,
        "repetitions": {
            "cheap": args.cheap_reps,
            "entries": args.entries_reps,
            "traverse": args.traverse_reps,
        },
        "timer_floor_us": statistics.median(empty_floor),
        "store": {"build_facts": facts, "matches_published": build_matches},
        "units": units,
        "controls": controls,
        "unit_count": len(units),
        "wall_seconds": time.time() - started_wall,
        "resources": {
            "cpu_user_s": user,
            "cpu_system_s": system,
            "cpu_total_s": user + system,
            "vm_hwm_bytes": H.vm_bytes("VmHWM"),
            "rchar_bytes": H.rchar(),
        },
    }
    args.outdir.mkdir(parents=True, exist_ok=True)
    target = args.outdir / "decision-cost.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {target}")
    print(json.dumps({k: v for k, v in controls.items() if k != "decision_identity_failures"}, indent=2))
    return 0 if controls["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
