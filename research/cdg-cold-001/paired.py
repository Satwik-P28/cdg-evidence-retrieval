#!/usr/bin/env python3
"""CDG-COLD-001, step 7: paired, interleaved timing on one machine.

The earlier comparison ran every default read and then every survivor read, so a
machine that slows down in the middle of a run would bias both numbers. This
script pairs them instead:

* for each sample, a seeded coin decides which path runs first;
* both caches are cleared before each read, so each read is cold;
* the survivor and the default read the **same** query and the **same** frame in
  one pair, one after the other.

It reports the per-pair ratio (survivor / default), a seeded bootstrap interval
for the median ratio, and a sign count. It also reports the machine offset: how
far this machine's own control sits from the figures CDG-EXP-001 recorded
(14.273914 ms per cold frame, 23.740 µs warm count p50).
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from cdg import Scope  # noqa: E402
from cdg.partial_frame import build_index  # noqa: E402

NOW = common.NOW
RECORDED_COLD_FRAME_US = 14273.9144875
RECORDED_WARM_P50_US = 23.740
SEED = 20261214


def percentile(values, point: int) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
    return ordered[index]


def bootstrap_median_ci(values: list[float], *, resamples: int = 4000) -> tuple[float, float]:
    rng = random.Random(SEED)
    medians = []
    size = len(values)
    for _ in range(resamples):
        sample = [values[rng.randrange(size)] for _ in range(size)]
        medians.append(statistics.median(sample))
    medians.sort()
    low = medians[int(0.025 * (resamples - 1))]
    high = medians[int(0.975 * (resamples - 1))]
    return low, high


def paired_summary(pairs: list[tuple[float, float]], *, label: str) -> dict:
    """``pairs`` are (default, survivor) in microseconds."""
    ratios = [survivor / default for default, survivor in pairs if default > 0]
    default_times = [default for default, _ in pairs]
    survivor_times = [survivor for _, survivor in pairs]
    low, high = bootstrap_median_ci(ratios)
    faster = sum(1 for ratio in ratios if ratio < 1.0)
    return {
        "label": label,
        "pairs": len(pairs),
        "default_us": {
            "p50": percentile(default_times, 50) / 1.0,
            "mean": statistics.fmean(default_times),
        },
        "survivor_us": {
            "p50": percentile(survivor_times, 50) / 1.0,
            "mean": statistics.fmean(survivor_times),
        },
        "paired_ratio": {
            "median": statistics.median(ratios),
            "mean": statistics.fmean(ratios),
            "bootstrap_95_median_ci": [low, high],
            "survivor_faster_in_pairs": faster,
            "survivor_slower_in_pairs": len(ratios) - faster,
        },
        "speedup_median": 1.0 / statistics.median(ratios),
        "speedup_ci": [1.0 / high, 1.0 / low],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "paired.json")
    parser.add_argument("--block-records", type=int, default=32)
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    queries = list(corpus["queries"])
    print(f"corpus: {len(corpus['revisions'])} revisions, {len(queries)} queries", file=sys.stderr)

    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-paired-") as temporary:
        root = Path(temporary)
        full, generation = common.build_store(root / "full", corpus)
        block, _ = common.build_store(
            root / "block",
            corpus,
            frame_read="block",
            frame_block_records=args.block_records,
        )
        records = common.active_records(full, generation)
        # The block store publishes its side-cars at commit and binds them in the
        # manifest, so there is nothing to build here.
        assert block._frame_indexes, "the block store published no side-car"

        # ------------------------------------------------- warm count p50, this machine
        for phrase in queries:  # one warm pass, so the frame cache is populated
            full.count_phrase(phrase, Scope.active())
        warm: list[int] = []
        for phrase in queries:
            started = NOW()
            full.count_phrase(phrase, Scope.active())
            warm.append((NOW() - started) / 1000.0)

        # ---------------------------------------------------- paired samples
        rng = random.Random(SEED)
        frame_pairs: list[tuple[float, float]] = []
        for phrase in queries:
            _tokens, token_ids = full._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                if rng.random() < 0.5:
                    full._frame_cache.clear()
                    started = NOW()
                    full._frame(record)
                    default_ns = NOW() - started
                    block._clear_frame_index_cache()
                    block._clear_partial_cache()
                    started = NOW()
                    block._partial_postings(record, token_ids)
                    survivor_ns = NOW() - started
                else:
                    block._clear_frame_index_cache()
                    block._clear_partial_cache()
                    started = NOW()
                    block._partial_postings(record, token_ids)
                    survivor_ns = NOW() - started
                    full._frame_cache.clear()
                    started = NOW()
                    full._frame(record)
                    default_ns = NOW() - started
                frame_pairs.append((default_ns / 1000.0, survivor_ns / 1000.0))

        query_pairs: list[tuple[float, float]] = []
        for phrase in queries:
            if rng.random() < 0.5:
                full._frame_cache.clear()
                started = NOW()
                full.count_phrase(phrase, Scope.active())
                default_ns = NOW() - started
                block._clear_frame_index_cache()
                block._clear_partial_cache()
                started = NOW()
                block.count_phrase(phrase, Scope.active())
                survivor_ns = NOW() - started
            else:
                block._clear_frame_index_cache()
                block._clear_partial_cache()
                started = NOW()
                block.count_phrase(phrase, Scope.active())
                survivor_ns = NOW() - started
                full._frame_cache.clear()
                started = NOW()
                full.count_phrase(phrase, Scope.active())
                default_ns = NOW() - started
            query_pairs.append((default_ns / 1000.0, survivor_ns / 1000.0))

        # ------------------------------------------- authentication I/O
        # `_frame_index` reads the whole side-car and hashes it before use, and
        # every survivor read above cleared the index cache, so that cost is
        # inside the timed block.  Measure it, and confirm it is inside.
        import hashlib as _hashlib

        sidecars = [
            block.root / "frame_index" / digest[:2] / f"{digest}.pbi"
            for digest in sorted(block._frame_indexes)
        ]
        auth_samples: list[float] = []
        for _round in range(30):
            for path in sidecars:
                started = NOW()
                data = path.read_bytes()
                _hashlib.sha256(data).digest()
                auth_samples.append((NOW() - started) / 1000.0)
        auth_mean_us = statistics.fmean(auth_samples)

        auth_pairs: list[tuple[float, float]] = []
        for phrase in queries:
            _tokens, token_ids = full._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            record = records[0]
            block._clear_frame_index_cache()
            block._clear_partial_cache()
            started = NOW()
            block._partial_postings(record, token_ids)
            paid_us = (NOW() - started) / 1000.0
            # The index stays cached, so the digest check does not run again.
            block._clear_partial_cache()
            started = NOW()
            block._partial_postings(record, token_ids)
            skipped_us = (NOW() - started) / 1000.0
            auth_pairs.append((skipped_us, paid_us))
        auth_stats = paired_summary(auth_pairs, label="read with the digest check over the same read without it")

        frame_stats = paired_summary(frame_pairs, label="cold frame read")
        query_stats = paired_summary(query_pairs, label="cold count query")
        warm_p50 = percentile(warm, 50)
        report = {
            "experiment": "CDG-COLD-001",
            "step": "paired interleaved timing",
            "method": {
                "order": "seeded coin per pair (seed %d)" % SEED,
                "caches": "both paths cleared before each read",
                "paired": "same query, same frame, one after the other",
                "bootstrap_resamples": 4000,
            },
            "corpus": {
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
            },
            "cold_frame_read": frame_stats,
            "cold_query": query_stats,
            "authentication_io": {
                "sidecars": len(sidecars),
                "sidecar_bytes": sum(path.stat().st_size for path in sidecars),
                "read_and_hash_us_per_sidecar": auth_mean_us,
                "reps": len(auth_samples),
                "share_of_survivor_frame_mean": (
                    auth_mean_us / frame_stats["survivor_us"]["mean"]
                ),
                "inside_the_timed_read": {
                    "with_check_us": auth_stats["survivor_us"]["mean"],
                    "without_check_us": auth_stats["default_us"]["mean"],
                    "paired_ratio_median": auth_stats["paired_ratio"]["median"],
                    "bootstrap_95_median_ci": auth_stats["paired_ratio"][
                        "bootstrap_95_median_ci"
                    ],
                    "pairs": auth_stats["pairs"],
                    "note": (
                        "ratio > 1 means the arm with an empty index cache costs more "
                        "than the arm with the index cached; the uncached arm also "
                        "reopens, parses and re-caches the side-car, so this pair is "
                        "not the digest check alone (see read_and_hash_us_per_sidecar)"
                    ),
                },
            },
            "machine_offset": {
                "recorded_cold_frame_us": RECORDED_COLD_FRAME_US,
                "measured_default_cold_frame_mean_us": frame_stats["default_us"]["mean"],
                "cold_frame_offset_fraction": (
                    frame_stats["default_us"]["mean"] / RECORDED_COLD_FRAME_US - 1.0
                ),
                "recorded_warm_p50_us": RECORDED_WARM_P50_US,
                "measured_warm_p50_us": warm_p50,
                "warm_p50_offset_fraction": warm_p50 / RECORDED_WARM_P50_US - 1.0,
            },
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True))
        full.close()
        block.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
