#!/usr/bin/env python3
"""CDG-COLD-001, step 11: does the flag stay inside 16 MiB when it needs more?

The scaling run in §10 never reached the provisional target, so eviction was only
observed under a tight budget.  This script builds a workload whose decoded
posting lists are larger than 16 MiB and runs it three ways:

* ``unbounded`` (2 GiB): records what the workload actually needs, so the budget
  is demonstrably exceeded;
* ``target`` (16 MiB): must stay at or below the budget and evict;
* ``tiny`` (8 KiB): the limit case, to check that forced eviction never changes
  an answer.

It also reports RSS before and after the pass, because the budget bounds the
engine's own estimate rather than RSS, and that gap should be measured, not
assumed.
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from cdg import Engine, Scope  # noqa: E402

TARGET = 16 * 1024 * 1024
TINY = 8 * 1024
UNBOUNDED = 1 << 31
REPEATS = 3000
TOKENS = 6
FRAMES = 40


def rss_bytes() -> int:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except OSError:  # pragma: no cover - not Linux
        pass
    return 0


def build(root: Path, block_records: int) -> None:
    unit = " ".join(f"rep{token}" for token in range(TOKENS))
    body = " ".join([unit] * REPEATS)
    engine = Engine(root, write=True, frame_read="block", frame_block_records=block_records)
    for revision in range(FRAMES):
        engine.add_revision(
            "big", f"r{revision:03d}", (body + f" unique{revision}").encode("utf-8")
        )
    engine.commit_generation()
    engine.close()


def run(root: Path, label: str, budget: int, block_records: int) -> dict:
    queries = [f"rep{token}" for token in range(TOKENS)] + [
        "unique0",
        "absenttoken9347",
    ]
    scope = Scope.all_history()
    engine = Engine(
        root,
        write=False,
        frame_read="block",
        frame_block_records=block_records,
        frame_read_memory_bytes=budget,
    )
    # Check the answers on a separate engine first, so the RSS measurement below
    # sees this engine's caches and nothing else.
    reference = Engine(root, write=False)
    equal = True
    try:
        for phrase in queries:
            expected = reference.count_phrase(phrase, scope).total_count
            if engine.count_phrase(phrase, scope).total_count != expected:
                equal = False
    finally:
        reference.close()
        engine.close()

    engine = Engine(
        root,
        write=False,
        frame_read="block",
        frame_block_records=block_records,
        frame_read_memory_bytes=budget,
    )
    gc.collect()
    rss_before = rss_bytes()
    peak = 0
    try:
        for phrase in queries:
            engine.count_phrase(phrase, scope)
            peak = max(peak, engine.partial_memory_used)
        rss_after = rss_bytes()
        out = {
            "label": label,
            "budget_bytes": budget,
            "accounted_bytes": engine.partial_memory_used,
            "accounted_peak_bytes": peak,
            "evictions": engine.partial_cache_evictions,
            "indexes_cached": len(engine._frame_index_cache),
            "postings_cached": len(engine._partial_cache),
            "within_budget": peak <= budget,
            "answers_equal": equal,
            "rss_before_bytes": rss_before,
            "rss_after_bytes": rss_after,
            "rss_delta_bytes": rss_after - rss_before,
        }
    finally:
        engine.close()
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "budget.json")
    parser.add_argument("--block-records", type=int, default=32)
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-budget-") as temporary:
        root = Path(temporary) / "store"
        build(root, args.block_records)
        rows = [
            run(root, "unbounded", UNBOUNDED, args.block_records),
            run(root, "target", TARGET, args.block_records),
            run(root, "tiny", TINY, args.block_records),
        ]
        for row in rows:
            print(json.dumps(row, sort_keys=True), file=sys.stderr)
        report = {
            "experiment": "CDG-COLD-001",
            "step": "budget exceeded: 16 MiB target under pressure",
            "workload": {
                "frames": FRAMES,
                "tokens": TOKENS,
                "repeats_per_token": REPEATS,
                "block_records": args.block_records,
                "scope": "all_history over every committed revision",
            },
            "target_budget_bytes": TARGET,
            "rows": rows,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
