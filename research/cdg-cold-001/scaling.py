#!/usr/bin/env python3
"""CDG-COLD-001, step 10: does the flag stay inside a byte budget as frames grow?

The earlier round held 971 KB peak on a 4-frame, 61-query workload, which says
nothing about scaling.  This script builds stores of 4, 12, 24 and 28 frames from
the committed corpus, runs every query against every revision (``all_history``),
and records:

* the bytes the engine says it holds (``partial_memory_used``), and the
  ``tracemalloc`` peak of the same run, at each frame count;
* whether that stays under the provisional 16 MiB experimental target, and under
  a deliberately tight budget that must evict;
* that every answer still equals the full-read answer for the same store.

A budget that is never reached is a cap; a budget that evicts is a working set.
The script reports both, because only the second proves the eviction path runs.
"""

from __future__ import annotations

import argparse
import json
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

TARGET_BUDGET = 16 * 1024 * 1024
TIGHT_BUDGET = 8 * 1024


def run_store(corpus: dict, root: Path, *, budget: int, block_records: int) -> dict:
    block, generation = common.build_store(
        root,
        corpus,
        frame_read="block",
        frame_block_records=block_records,
        frame_read_memory_bytes=budget,
    )
    full, _full_generation = common.build_store(
        root.with_name(root.name + "-full"), corpus
    )
    queries = list(corpus["queries"])
    scope = Scope.all_history()
    frames = len({record["frame_sha256"] for record in block._records.values()})
    tracemalloc.start()
    try:
        equal = True
        for phrase in queries:
            expected = full.count_phrase(phrase, scope)
            got = block.count_phrase(phrase, scope)
            if got.total_count != expected.total_count:
                equal = False
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    out = {
        "frames": frames,
        "queries": len(queries),
        "budget_bytes": budget,
        "accounted_bytes": block.partial_memory_used,
        "tracemalloc_peak_bytes": peak,
        "evictions": block.partial_cache_evictions,
        "indexes_cached": len(block._frame_index_cache),
        "postings_cached": len(block._partial_cache),
        "within_budget": block.partial_memory_used <= budget,
        "answers_equal": equal,
    }
    block.close()
    full.close()
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "scaling.json")
    parser.add_argument("--block-records", type=int, default=32)
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    rows = []
    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-scaling-") as temporary:
        base = Path(temporary)
        for revisions_per_document in (1, 3, 6, 7):
            subset = common.subset(corpus, 4, revisions_per_document)
            for label, budget in (("target", TARGET_BUDGET), ("tight", TIGHT_BUDGET)):
                row = run_store(
                    subset,
                    base / f"r{revisions_per_document}-{label}",
                    budget=budget,
                    block_records=args.block_records,
                )
                row["budget_label"] = label
                row["revisions_per_document"] = revisions_per_document
                rows.append(row)
                print(json.dumps(row, sort_keys=True), file=sys.stderr)

        report = {
            "experiment": "CDG-COLD-001",
            "step": "memory budget and scaling across frames",
            "block_records": args.block_records,
            "target_budget_bytes": TARGET_BUDGET,
            "tight_budget_bytes": TIGHT_BUDGET,
            "scope": "all_history over every committed revision",
            "rows": rows,
            "status": (
                "provisional experimental target, not a final requirement"
            ),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(rows, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
