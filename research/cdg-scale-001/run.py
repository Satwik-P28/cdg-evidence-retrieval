#!/usr/bin/env python3
"""CDG-SCALE-001: measure one corpus size, exactly once.

The protocol is ``PROTOCOL.md`` in this directory and it is frozen.  This script
implements it and nothing else: it builds one generated corpus, builds a store
with the flag off, publishes the side-cars once, and then measures cold and warm
frame latency, cold query latency, storage overhead, accounted memory, publication
cost and query equivalence, paired and interleaved.

It changes no product code.  ``--frames`` is one of 100, 1000, 10000.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from cdg import Engine, Scope  # noqa: E402
import corpus as corpus_module  # noqa: E402

NOW = time.perf_counter_ns
SEED = 20261214
BLOCK_RECORDS = 32
BUDGET_BYTES = 16 * 1024 * 1024
FRAME_PAIRS = 60
QUERY_PAIRS = 5
EQUIVALENCE_CELLS = 8
POOL_CELLS = 16
BOOTSTRAP_RESAMPLES = 4_000
DISK_CAP = 2 * 1024**3
RSS_CAP = int(1.5 * 1024**3)
WALL_CAP_S = 3_400


def percentile(values: list[float], point: int) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
    return ordered[index]


def bootstrap_median_ci(values: list[float]) -> list[float]:
    rng = random.Random(SEED)
    size = len(values)
    medians = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        medians.append(statistics.median([values[rng.randrange(size)] for _ in range(size)]))
    medians.sort()
    return [
        medians[int(0.025 * (BOOTSTRAP_RESAMPLES - 1))],
        medians[int(0.975 * (BOOTSTRAP_RESAMPLES - 1))],
    ]


def paired_summary(default_us: list[float], survivor_us: list[float], label: str) -> dict:
    ratios = [survivor / default for default, survivor in zip(default_us, survivor_us) if default > 0]
    low, high = bootstrap_median_ci(ratios)
    faster = sum(1 for ratio in ratios if ratio < 1.0)
    return {
        "label": label,
        "pairs": len(ratios),
        "default_us": {
            "mean": statistics.fmean(default_us),
            "p50": percentile(default_us, 50),
        },
        "survivor_us": {
            "mean": statistics.fmean(survivor_us),
            "p50": percentile(survivor_us, 50),
        },
        "paired_ratio_median": statistics.median(ratios),
        "paired_ratio_mean": statistics.fmean(ratios),
        "bootstrap_95_median_ci": [low, high],
        "survivor_faster_pairs": faster,
        "survivor_slower_pairs": len(ratios) - faster,
        "speedup_median": 1.0 / statistics.median(ratios),
        "speedup_ci": [1.0 / high, 1.0 / low],
    }


def vm_bytes(key: str) -> int:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(key + ":"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def tree_bytes(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def engine_count(engine: Engine, record: dict, token_ids: tuple[int, ...]) -> int:
    return engine._count_revision(record, token_ids, "positional", {})


def pair_default(engine: Engine, record: dict) -> tuple[float, object]:
    engine._frame_cache.clear()
    started = NOW()
    value = engine._frame(record)
    return (NOW() - started) / 1000.0, value


def pair_flag(engine: Engine, record: dict, token_ids: tuple[int, ...]) -> tuple[float, object]:
    engine._clear_frame_index_cache()
    engine._clear_partial_cache()
    started = NOW()
    value = engine._partial_postings(record, token_ids)
    return (NOW() - started) / 1000.0, value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    wall_started = time.time()

    data = corpus_module.build(args.frames)
    workdir = Path(tempfile.mkdtemp(prefix=f"cdg-scale-001-{args.frames}-"))
    root = workdir / "store"
    result: dict = {
        "experiment": "CDG-SCALE-001",
        "protocol": "research/cdg-scale-001/PROTOCOL.md",
        "frames_requested": args.frames,
        "block_records": BLOCK_RECORDS,
        "memory_budget_bytes": BUDGET_BYTES,
        "seed": SEED,
        "machine": {
            "platform": platform.platform(),
            "uname": " ".join(os.uname()),
            "cpus": os.cpu_count(),
            "python": platform.python_version(),
            "kernel": platform.release(),
        },
    }

    def write_and_exit(payload: dict, code: int = 0) -> int:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(payload, indent=2, sort_keys=True))
        shutil.rmtree(workdir, ignore_errors=True)
        return code

    # ------------------------------------------------------------- build store
    engine = Engine(root, write=True, source_mode="cdc", source_frame_size=4096)
    started = NOW()
    for revision in data["revisions"]:
        engine.add_revision(revision["document_id"], revision["revision_id"], revision["source"])
    add_ns = NOW() - started
    started = NOW()
    generation = engine.commit_generation()
    commit_ns = NOW() - started
    engine.close()

    frame_files = sorted((root / "frames").rglob("*.bin"))
    store_bytes = tree_bytes(workdir)
    result["corpus"] = {
        "frames_generated": data["frames"],
        "documents": data["documents"],
        "revisions_per_document": corpus_module.REVISIONS_PER_DOCUMENT,
        "queries": len(data["queries"]),
        "vocabulary_size": data["vocabulary_size"],
        "source_bytes_mean": data["source_bytes_mean"],
        "generator_seed": data["seed"],
    }
    result["build"] = {
        "frames_on_disk": len(frame_files),
        "generation": generation,
        "add_revisions_ms": add_ns / 1e6,
        "commit_ms": commit_ns / 1e6,
        "store_bytes": store_bytes,
        "frame_bytes": sum(path.stat().st_size for path in frame_files),
    }
    if len(frame_files) != args.frames:
        result["fit"] = {
            "ok": False,
            "reason": f"store holds {len(frame_files)} frame files, expected {args.frames}",
            "protocol_failure": True,
        }
        return write_and_exit(result, 3)
    if store_bytes > DISK_CAP:
        result["fit"] = {"ok": False, "reason": "store exceeds the 2.0 GiB disk cap"}
        return write_and_exit(result, 3)

    # ------------------------------------ before publication: the flag must fall back
    default_reader = Engine(root, write=False)
    pre_reader = Engine(
        root,
        write=False,
        frame_read="block",
        frame_block_records=BLOCK_RECORDS,
        frame_read_memory_bytes=BUDGET_BYTES,
    )
    probe = data["queries"][0]
    expected = default_reader.count_phrase(probe, Scope.active()).total_count
    fallbacks_before = pre_reader.partial_full_read_fallbacks
    observed = pre_reader.count_phrase(probe, Scope.active()).total_count
    result["prepublication"] = {
        "sidecars_in_manifest": len(pre_reader._frame_indexes),
        "fallbacks_before_query": fallbacks_before,
        "fallbacks_after_query": pre_reader.partial_full_read_fallbacks,
        "answer_equal": observed == expected,
    }
    pre_reader.close()

    # ----------------------------------------------------------- publish once
    writer = Engine(root, write=True, frame_read="block", frame_block_records=BLOCK_RECORDS)
    started = NOW()
    published = writer.publish_sidecars(BLOCK_RECORDS)
    publish_ns = NOW() - started
    writer.close()
    result["publication"] = {
        "frames": published["frames"],
        "published": published["published"],
        "bytes": published["bytes"],
        "pruned": published["pruned"],
        "total_ms": publish_ns / 1e6,
        "ms_per_frame": publish_ns / 1e6 / max(1, published["published"]),
    }

    # -------------------------------------------------------------- read engines
    flag = Engine(
        root,
        write=False,
        frame_read="block",
        frame_block_records=BLOCK_RECORDS,
        frame_read_memory_bytes=BUDGET_BYTES,
    )
    flag.partial_full_read_fallbacks = 0
    full = default_reader
    active = full._select(Scope.active(), full._current_generation)
    rng = random.Random(SEED)
    equivalence_sample = rng.sample(active, min(EQUIVALENCE_CELLS, len(active)))

    # ------------------------------------------------------------ equivalence
    cells = equal = token_equal = 0
    cells_with_hits = 0
    mismatches: list[dict] = []
    memory_peak = 0
    for phrase in data["queries"]:
        _tokens, ids_full = full._phrase(phrase)
        _tokens, ids_flag = flag._phrase(phrase)
        if ids_full == ids_flag:
            token_equal += 1
        for record in equivalence_sample:
            cells += 1
            left = engine_count(full, record, ids_full)
            right = engine_count(flag, record, ids_full)
            memory_peak = max(memory_peak, flag.partial_memory_used)
            if left:
                cells_with_hits += 1
            if left == right:
                equal += 1
            elif len(mismatches) < 5:
                mismatches.append(
                    {
                        "phrase": phrase,
                        "document_id": record["document_id"],
                        "revision_id": record["revision_id"],
                        "default": left,
                        "flag": right,
                    }
                )
    result["equivalence"] = {
        "cells": cells,
        "cells_equal": equal,
        "cells_with_hits": cells_with_hits,
        "token_sequences": len(data["queries"]),
        "token_sequences_equal": token_equal,
        "sampled_revisions": len(equivalence_sample),
        "examples_of_mismatch": mismatches,
    }

    # ------------------------------------------- sample of cells for the timings
    pool_records = random.Random(SEED + 1).sample(active, min(POOL_CELLS, len(active)))
    pool: list[tuple[str, tuple[int, ...], dict]] = []
    for phrase in data["queries"]:
        _tokens, ids = full._phrase(phrase)
        if any(token_id < 0 for token_id in ids):
            continue
        for record in pool_records:
            if engine_count(full, record, ids) > 0:
                pool.append((phrase, ids, record))
    full._frame_cache.clear()
    flag._clear_frame_index_cache()
    flag._clear_partial_cache()
    rng.shuffle(pool)
    cells_for_timing = pool[:FRAME_PAIRS]
    result["timing_cells"] = {
        "pool_cells_with_hits": len(pool),
        "used": len(cells_for_timing),
    }

    # ------------------------------------------------------- cold frame pairs
    cold_default: list[float] = []
    cold_flag: list[float] = []
    for phrase, ids, record in cells_for_timing:
        if rng.random() < 0.5:
            default_us, _ = pair_default(full, record)
            flag_us, value = pair_flag(flag, record, ids)
        else:
            flag_us, value = pair_flag(flag, record, ids)
            default_us, _ = pair_default(full, record)
        memory_peak = max(memory_peak, flag.partial_memory_used)
        cold_default.append(default_us)
        cold_flag.append(flag_us)
    cold_frame = paired_summary(cold_default, cold_flag, "cold frame read")

    # ------------------------------------------------------- warm frame pairs
    warm_default: list[float] = []
    warm_flag: list[float] = []
    for phrase, ids, record in cells_for_timing:
        full._frame_cache.clear()
        flag._clear_frame_index_cache()
        flag._clear_partial_cache()
        full._frame(record)
        flag._partial_postings(record, ids)
        if rng.random() < 0.5:
            started = NOW()
            full._frame(record)
            default_us = (NOW() - started) / 1000.0
            started = NOW()
            flag._partial_postings(record, ids)
            flag_us = (NOW() - started) / 1000.0
        else:
            started = NOW()
            flag._partial_postings(record, ids)
            flag_us = (NOW() - started) / 1000.0
            started = NOW()
            full._frame(record)
            default_us = (NOW() - started) / 1000.0
        memory_peak = max(memory_peak, flag.partial_memory_used)
        warm_default.append(default_us)
        warm_flag.append(flag_us)
    warm_frame = paired_summary(warm_default, warm_flag, "warm frame read")

    # ------------------------------------------------------- cold query pairs
    query_sample = random.Random(SEED + 2).sample(list(data["queries"]), QUERY_PAIRS)
    query_default: list[float] = []
    query_flag: list[float] = []
    query_equal = 0
    for phrase in query_sample:
        if rng.random() < 0.5:
            full._frame_cache.clear()
            started = NOW()
            left = full.count_phrase(phrase, Scope.active())
            default_us = (NOW() - started) / 1000.0
            flag._clear_frame_index_cache()
            flag._clear_partial_cache()
            started = NOW()
            right = flag.count_phrase(phrase, Scope.active())
            flag_us = (NOW() - started) / 1000.0
        else:
            flag._clear_frame_index_cache()
            flag._clear_partial_cache()
            started = NOW()
            right = flag.count_phrase(phrase, Scope.active())
            flag_us = (NOW() - started) / 1000.0
            full._frame_cache.clear()
            started = NOW()
            left = full.count_phrase(phrase, Scope.active())
            default_us = (NOW() - started) / 1000.0
        memory_peak = max(memory_peak, flag.partial_memory_used)
        if (
            left.total_count == right.total_count
            and [(entry.document_id, entry.revision_id, entry.count) for entry in left.entries]
            == [(entry.document_id, entry.revision_id, entry.count) for entry in right.entries]
        ):
            query_equal += 1
        query_default.append(default_us)
        query_flag.append(flag_us)
    cold_query = paired_summary(query_default, query_flag, "cold count query")

    # ---------------------------------------------------------------- storage
    sidecars = flag._frame_indexes
    sidecar_bytes = sum(entry["bytes"] for entry in sidecars.values())
    frame_bytes = sum(path.stat().st_size for path in frame_files)
    durable = full.storage_stats().durable_bytes
    result["storage"] = {
        "sidecars": len(sidecars),
        "sidecar_bytes": sidecar_bytes,
        "frame_bytes": frame_bytes,
        "durable_bytes": durable,
        "sidecar_over_frame_bytes": sidecar_bytes / frame_bytes if frame_bytes else 0.0,
        "sidecar_over_durable_bytes": sidecar_bytes / durable if durable else 0.0,
        "store_bytes_with_sidecars": tree_bytes(root),
    }

    # ---------------------------------------------------------------- memory
    evictions = flag.partial_cache_evictions
    result["memory"] = {
        "accounted_peak_bytes": memory_peak,
        "budget_bytes": BUDGET_BYTES,
        "within_budget": memory_peak <= BUDGET_BYTES,
        "evictions": evictions,
        "accounted_after_workload_bytes": flag.partial_memory_used,
        "parsed_indexes_cached": len(flag._frame_index_cache),
        "posting_lists_cached": len(flag._partial_cache),
        "process_vmhwm_bytes": vm_bytes("VmHWM"),
        "process_vmrss_bytes": vm_bytes("VmRSS"),
    }
    result["fallbacks_during_workload"] = flag.partial_full_read_fallbacks
    result["active_frames"] = len(active)
    result["queries_with_zero_total"] = sum(
        1 for phrase in data["queries"] if full.count_phrase(phrase, Scope.active()).total_count == 0
    )

    # -------------------------------------------------------------- survival
    equivalence_pass = equal == cells and token_equal == len(data["queries"])
    fallback_pass = flag.partial_full_read_fallbacks == 0
    cold_pass = (
        cold_frame["pairs"] == FRAME_PAIRS
        and cold_frame["paired_ratio_median"] < 1.0
        and cold_frame["bootstrap_95_median_ci"][1] < 1.0
        and cold_frame["survivor_faster_pairs"] >= 55
    )
    memory_pass = memory_peak <= BUDGET_BYTES
    query_pass = cold_query["paired_ratio_median"] < 1.0
    result["cold_frame_read"] = cold_frame
    result["warm_frame_read"] = warm_frame
    result["cold_query"] = cold_query
    result["cold_query_full_scope_equal"] = {
        "queries": len(query_sample),
        "equal": query_equal,
    }
    result["survival"] = {
        "S1_equivalence": {"pass": equivalence_pass, "detail": f"{equal}/{cells} cells, {token_equal}/{len(data['queries'])} token sequences"},
        "S2_no_fallback": {"pass": fallback_pass, "detail": f"{flag.partial_full_read_fallbacks} fallbacks"},
        "S3_cold_frame": {
            "pass": cold_pass,
            "detail": (
                f"median ratio {cold_frame['paired_ratio_median']:.4f}, "
                f"95% CI [{cold_frame['bootstrap_95_median_ci'][0]:.4f}, "
                f"{cold_frame['bootstrap_95_median_ci'][1]:.4f}], "
                f"faster in {cold_frame['survivor_faster_pairs']}/{cold_frame['pairs']}"
            ),
        },
        "S4_memory": {"pass": memory_pass, "detail": f"peak {memory_peak} B of {BUDGET_BYTES} B"},
        "S5_cold_query": {"pass": query_pass, "detail": f"median ratio {cold_query['paired_ratio_median']:.4f} over {cold_query['pairs']} pairs"},
    }
    result["survival"]["overall"] = all(
        result["survival"][key]["pass"]
        for key in ("S1_equivalence", "S2_no_fallback", "S3_cold_frame", "S4_memory", "S5_cold_query")
    )

    # ------------------------------------------------------------------- fit
    wall_seconds = time.time() - wall_started
    result["wall_seconds"] = wall_seconds
    if vm_bytes("VmHWM") > RSS_CAP:
        result["fit"] = {"ok": False, "reason": "process peak RSS exceeds the 1.5 GiB cap"}
    elif wall_seconds > WALL_CAP_S:
        result["fit"] = {"ok": False, "reason": "wall clock exceeds the 3,400 s cap"}
    else:
        result["fit"] = {"ok": True}

    full.close()
    flag.close()
    return write_and_exit(result, 0 if result["fit"]["ok"] else 3)


if __name__ == "__main__":
    raise SystemExit(main())
