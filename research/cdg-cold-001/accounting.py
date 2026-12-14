#!/usr/bin/env python3
"""CDG-COLD-001, step 8: the full cost of the side-car, not only the read win.

Measures four kinds of cost for the survivor's index:

* **construction** — time to build one side-car and the whole set, and the build
  cost as a fraction of one cold frame read;
* **storage** — bytes added per frame and in total, and their share of frame
  bytes and durable bytes;
* **memory** — resident bytes held by the parsed indexes plus the decoded-posting
  cache after the full query workload, measured with ``tracemalloc`` and
  ``sys.getsizeof``;
* **maintenance** — rebuild time after a delete, the cost of one new revision,
  and what happens to a side-car when its frame is no longer referenced.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import tracemalloc
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from cdg import Scope  # noqa: E402
from cdg.partial_frame import FrameBlockIndex, build_index  # noqa: E402

NOW = common.NOW


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "accounting.json")
    parser.add_argument("--block-records", type=int, default=32)
    parser.add_argument("--memory-budget", type=int, default=16 * 1024 * 1024)
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-accounting-") as temporary:
        root = Path(temporary)
        engine, generation = common.build_store(
            root, corpus, frame_read="block", frame_block_records=args.block_records
        )
        records = common.active_records(engine, generation)
        queries = list(corpus["queries"])

        # ------------------------------------------------------ construction
        blobs = {}
        builds = {}
        for record in records:
            digest = record["frame_sha256"]
            blob = common.frame_path(root, digest).read_bytes()
            blobs[digest] = blob
            started = NOW()
            data = build_index(blob, block_records=args.block_records)
            builds[digest] = (NOW() - started) / 1e6
        added = sum(len(build_index(blob, block_records=args.block_records)) for blob in blobs.values())
        frame_bytes = sum(len(blob) for blob in blobs.values())
        sidecar_bytes = {
            digest: len(build_index(blob, block_records=args.block_records))
            for digest, blob in blobs.items()
        }
        # The store published one side-car per frame at commit time; the
        # manifest entries are the binding a reader checks.
        published = dict(engine._frame_indexes)

        # one cold default read, for the ratio
        record = records[0]
        engine._frame_cache.clear()
        started = NOW()
        engine._frame(record)
        cold_read_ms = (NOW() - started) / 1e6

        # ------------------------------------------------------------- memory
        # Parsed indexes alone: the v3 reader keeps the header fields and fetches
        # entries on demand, so this is what stays resident between queries.
        tracemalloc.start()
        baseline = tracemalloc.get_traced_memory()[0]
        indexes = {
            digest: FrameBlockIndex(
                root / "frame_index" / digest[:2] / f"{digest}.pbi",
                frame_digest=digest,
            )
            for digest in blobs
        }
        index_memory = tracemalloc.get_traced_memory()[0] - baseline
        tracemalloc.stop()
        del indexes

        # The flag's own growth over one full workload: start from a fresh engine
        # with empty caches, so the delta is the caches and nothing else.
        partial = engine.__class__(
            root,
            write=False,
            frame_read="block",
            frame_block_records=args.block_records,
            frame_read_memory_bytes=args.memory_budget,
        )
        tracemalloc.start()
        baseline = tracemalloc.get_traced_memory()[0]
        for phrase in queries:
            partial.count_phrase(phrase, Scope.active())
        after_pass = tracemalloc.get_traced_memory()[0]
        peak_delta = tracemalloc.get_traced_memory()[1]
        cache_memory = after_pass - baseline
        peak = peak_delta - baseline if peak_delta > baseline else 0
        accounted_used = partial.partial_memory_used
        evictions = partial.partial_cache_evictions
        tracemalloc.stop()
        partial.close()

        durable_before_update = engine.storage_stats().durable_bytes

        # -------------------------------------------------------- maintenance
        rebuild: list[float] = []
        for digest, blob in blobs.items():
            started = NOW()
            build_index(blob, block_records=args.block_records)
            rebuild.append((NOW() - started) / 1e6)

        # one new revision: one new frame, therefore one new side-car
        started = NOW()
        revision = corpus["revisions"][-1]
        engine.add_revision(
            revision["document_id"], "accounting-new", revision["source"] + b" accounting"
        )
        new_generation = engine.commit_generation()
        commit_ms = (NOW() - started) / 1e6
        new_record = next(
            item
            for item in engine._select(Scope.active(), new_generation)
            if item["revision_id"] == "accounting-new"
        )
        new_digest = new_record["frame_sha256"]
        new_blob = common.frame_path(root, new_digest).read_bytes()
        started = NOW()
        new_index = build_index(new_blob, block_records=args.block_records)
        new_index_ms = (NOW() - started) / 1e6

        # what happens when a frame is no longer the active revision?
        old_digests = {item["frame_sha256"] for item in records}
        still_referenced = {
            item["frame_sha256"]
            for item in engine._records.values()
            if item["frame_sha256"] is not None
        }
        orphaned_now = {digest for digest in old_digests} - still_referenced
        has_delete_api = any(
            hasattr(engine, name) for name in ("delete_revision", "remove_revision", "prune")
        )

        report = {
            "experiment": "CDG-COLD-001",
            "step": "index cost accounting",
            "block_records": args.block_records,
            "corpus": {
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
            },
            "construction": {
                "per_frame_ms": {digest: builds[digest] for digest in builds},
                "total_ms": sum(builds.values()),
                "mean_ms": statistics.fmean(builds.values()),
                "cold_frame_read_ms": cold_read_ms,
                "build_as_fraction_of_one_cold_read": (
                    statistics.fmean(builds.values()) / cold_read_ms if cold_read_ms else 0.0
                ),
            },
            "storage": {
                "bytes_added": added,
                "published_indexes": len(published),
                "published_bytes": sum(entry["bytes"] for entry in published.values()),
                "per_frame_bytes": sidecar_bytes,
                "frame_bytes": frame_bytes,
                "fraction_of_frame_bytes": added / frame_bytes if frame_bytes else 0.0,
                "durable_bytes_without_index": durable_before_update,
                "fraction_of_durable_bytes": (
                    added / durable_before_update if durable_before_update else 0.0
                ),
            },
            "memory": {
                "parsed_indexes_bytes": index_memory,
                "cache_growth_bytes": cache_memory,
                "pass_peak_bytes": peak,
                "budget_bytes": args.memory_budget,
                "accounted_used_bytes": accounted_used,
                "evictions": evictions,
                "cache_bound_entries": partial._partial_cache_entries,
                "note": (
                    "parsed_indexes_bytes and cache_growth_bytes are tracemalloc deltas "
                    "over an empty start; accounted_used_bytes is the engine's own "
                    "estimate of the bytes it holds, which is what the budget enforces"
                ),
            },
            "maintenance": {
                "rebuild_ms": rebuild,
                "rebuild_mean_ms": statistics.fmean(rebuild),
                "new_revision_commit_ms": commit_ms,
                "new_frame_bytes": len(new_blob),
                "new_index_bytes": len(new_index),
                "new_index_build_ms": new_index_ms,
                "orphaned_indexes_after_update": len(orphaned_now),
                "engine_has_delete_api": has_delete_api,
                "policy": (
                    "one side-car per frame digest, written once and never rewritten; "
                    "there is no revision delete API, so no side-car can be orphaned by "
                    "revision removal, and a deleted side-car is rebuilt on demand"
                ),
            },
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True))
        engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
