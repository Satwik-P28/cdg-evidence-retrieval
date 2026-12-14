#!/usr/bin/env python3
"""CDG-COLD-001, step 6: the survivor on the real path, against 14.27 ms.

The survivor is C1 (block index) in ``cdg/partial_frame.py``, used through
``Engine(..., frame_read="block")``.  This script builds the full CDG-EXP-001
corpus twice — once with the default path and once with the flag — and measures,
on the same generated queries:

* a **cold frame read**: both engine caches cleared, then the read of one frame
  for one query's token ids (``_frame`` versus ``_partial_postings``);
* a **cold query**: both caches cleared, then ``count_phrase`` over all four
  active revisions, which is four cold frame reads;
* equality: counts, spans and token ids identical to the default path;
* the read set against the byte oracle: superset, plus the over-read;
* the index: bytes added, one-off build time, and bytes fetched per read.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from byte_oracle import covered, oracle_ranges  # noqa: E402
from cdg import Engine, Scope  # noqa: E402
from cdg.partial_frame import build_index  # noqa: E402

NOW = common.NOW
RECORDED_COLD_FRAME_US = 14273.9144875


def percentile(values: list[int], point: int) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
    return ordered[index] / 1000.0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "survivor.json")
    parser.add_argument("--block-records", type=int, default=32)
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    queries = list(corpus["queries"])
    print(f"corpus: {len(corpus['revisions'])} revisions, {len(queries)} queries", file=sys.stderr)

    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-survivor-") as temporary:
        root = Path(temporary)
        full_root, block_root = root / "full", root / "block"
        full, generation = common.build_store(full_root, corpus)
        block_engine, block_generation = common.build_store(
            block_root,
            corpus,
            frame_read="block",
            frame_block_records=args.block_records,
        )
        records = common.active_records(full, generation)
        vocab_size = len(full._vocab_list)

        # ------------------------------------------ the published side-cars
        # The block store built and published one side-car per frame at commit,
        # and the manifest names each one.  Measure what that cost.
        published = dict(block_engine._frame_indexes)
        added = sum(entry["bytes"] for entry in published.values())
        started = NOW()
        for record in records:
            digest = record["frame_sha256"]
            blob = common.frame_path(block_root, digest).read_bytes()
            build_index(blob, block_records=args.block_records)
        build_ms = (NOW() - started) / 1e6
        frame_bytes = sum(
            common.frame_path(block_root, record["frame_sha256"]).stat().st_size
            for record in records
        )
        # Every side-car the store published, and the frame bytes of the whole
        # store, so the two numbers cover the same frames.
        all_frame_bytes = sum(
            path.stat().st_size
            for path in (block_root / "frames").rglob("*.bin")
        )

        # ------------------------------------------------------- equality
        equality = {"counts": 0, "spans": 0, "token_ids": 0, "mismatches": []}
        for phrase in queries:
            left = full.count_phrase(phrase, Scope.active())
            right = block_engine.count_phrase(phrase, Scope.active())
            if (
                left.total_count != right.total_count
                or [(e.document_id, e.revision_id, e.count) for e in left.entries]
                != [(e.document_id, e.revision_id, e.count) for e in right.entries]
            ):
                equality["mismatches"].append({"phrase": phrase, "kind": "count"})
            else:
                equality["counts"] += 1
            left_matches = full.find_matches(phrase, Scope.active())
            right_matches = block_engine.find_matches(phrase, Scope.active())
            if (
                [(m.document_id, m.revision_id, m.count, m.byte_spans) for m in left_matches]
                != [(m.document_id, m.revision_id, m.count, m.byte_spans) for m in right_matches]
            ):
                equality["mismatches"].append({"phrase": phrase, "kind": "spans"})
            else:
                equality["spans"] += 1
            if full._phrase(phrase) != block_engine._phrase(phrase):
                equality["mismatches"].append({"phrase": phrase, "kind": "token_ids"})
            else:
                equality["token_ids"] += 1
        if equality["mismatches"]:
            raise SystemExit(f"survivor is not exact: {equality['mismatches'][:3]}")

        # --------------------------------------- cold frame read, both paths
        full_cold: list[int] = []
        block_cold: list[int] = []
        over_read = 0
        oracle_bytes = 0
        frame_bytes_read = 0
        index_bytes_read = 0
        superset = True
        uncovered = 0
        for phrase in queries:
            _tokens, token_ids = full._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                digest = record["frame_sha256"]
                blob = common.frame_path(full_root, digest).read_bytes()
                oracle = oracle_ranges(blob, token_ids)

                full._frame_cache.clear()
                started = NOW()
                full._frame(record)
                full_cold.append(NOW() - started)

                block_engine._frame_index_cache.clear()
                block_engine._partial_cache.clear()
                started = NOW()
                block_engine._partial_postings(record, token_ids)
                block_cold.append(NOW() - started)
                ranges = list(block_engine.last_frame_read_ranges)
                ok, missed = covered(ranges, oracle["ranges"])
                superset = superset and ok
                uncovered += missed
                read = sum(end - start for start, end in ranges)
                frame_bytes_read += read
                index_bytes_read += block_engine.last_frame_index_bytes
                over_read += read - oracle["needed_bytes"]
                oracle_bytes += oracle["needed_bytes"]

        # -------------------------------------------------- cold query time
        full_query: list[int] = []
        block_query: list[int] = []
        for phrase in queries:
            full._frame_cache.clear()
            started = NOW()
            full.count_phrase(phrase, Scope.active())
            full_query.append(NOW() - started)

            block_engine._frame_index_cache.clear()
            block_engine._partial_cache.clear()
            started = NOW()
            block_engine.count_phrase(phrase, Scope.active())
            block_query.append(NOW() - started)

        # Warm query time: every cache is dropped, then the workload runs twice;
        # only the second pass is reported.
        full._frame_cache.clear()
        block_engine._frame_cache.clear()
        block_engine._frame_index_cache.clear()
        block_engine._partial_cache.clear()
        full_warm: list[int] = []
        block_warm: list[int] = []
        for pass_index in range(2):
            for phrase in queries:
                started = NOW()
                full.count_phrase(phrase, Scope.active())
                if pass_index:
                    full_warm.append(NOW() - started)
                started = NOW()
                block_engine.count_phrase(phrase, Scope.active())
                if pass_index:
                    block_warm.append(NOW() - started)

        durable = full.storage_stats().durable_bytes
        report = {
            "experiment": "CDG-COLD-001",
            "step": "survivor on the real path",
            "survivor": {
                "name": "block index over posting records",
                "module": "cdg/partial_frame.py",
                "flag": "Engine(frame_read='block')",
                "block_records": args.block_records,
                "default_unchanged": full._frame_read == "full",
            },
            "corpus": {
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
                "frame_bytes_total": frame_bytes,
            },
            "index": {
                "bytes_added": added,
                "published_indexes": len(published),
                "all_frame_bytes": all_frame_bytes,
                "fraction_of_frame_bytes": (
                    added / all_frame_bytes if all_frame_bytes else 0.0
                ),
                "active_frame_bytes": frame_bytes,
                "active_fraction_of_frame_bytes": (
                    added / frame_bytes if frame_bytes else 0.0
                ),
                "build_ms_one_off": build_ms,
                "bytes_fetched_per_read": index_bytes_read / max(1, len(block_cold)),
            },
            "cold_frame_read_us": {
                "recorded_exp001": RECORDED_COLD_FRAME_US,
                "default_p50": percentile(full_cold, 50),
                "default_mean": statistics.fmean(full_cold) / 1000.0,
                "survivor_p50": percentile(block_cold, 50),
                "survivor_mean": statistics.fmean(block_cold) / 1000.0,
                "survivor_max": max(block_cold) / 1000.0,
                "speedup_vs_default_mean": (
                    statistics.fmean(full_cold) / statistics.fmean(block_cold)
                ),
                "speedup_vs_recorded_mean": (
                    RECORDED_COLD_FRAME_US / (statistics.fmean(block_cold) / 1000.0)
                ),
                "reads": len(block_cold),
            },
            "cold_query_us": {
                "default_p50": percentile(full_query, 50),
                "default_mean": statistics.fmean(full_query) / 1000.0,
                "survivor_p50": percentile(block_query, 50),
                "survivor_mean": statistics.fmean(block_query) / 1000.0,
                "speedup_vs_default_mean": (
                    statistics.fmean(full_query) / statistics.fmean(block_query)
                ),
            },
            "warm_query_us": {
                "default_p50": percentile(full_warm, 50),
                "survivor_p50": percentile(block_warm, 50),
                "note": "both warm paths decode no frame; the survivor reads its index only",
            },
            "bytes": {
                "frame_per_read": frame_bytes_read / max(1, len(block_cold)),
                "oracle_per_read": oracle_bytes / max(1, len(block_cold)),
                "over_read_per_read": over_read / max(1, len(block_cold)),
                "over_read_fraction_of_frame_read": (
                    over_read / frame_bytes_read if frame_bytes_read else 0.0
                ),
            },
            "equality": {
                "counts_equal": equality["counts"],
                "spans_equal": equality["spans"],
                "token_ids_equal": equality["token_ids"],
                "mismatches": len(equality["mismatches"]),
                "read_set_superset_of_oracle": superset,
                "uncovered_oracle_bytes": uncovered,
            },
            "durable_bytes": {
                "default": durable,
                "with_index": durable + added,
                "index_fraction": (added / durable if durable else 0.0),
            },
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "cold_frame_us": report["cold_frame_read_us"],
                    "cold_query_us": report["cold_query_us"],
                    "index": report["index"],
                    "bytes": report["bytes"],
                    "equality": report["equality"],
                },
                indent=2,
            )
        )
        full.close()
        block_engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
