#!/usr/bin/env python3
"""Block-index bootstrap CIs for the committed CDG-FB-003 artifacts.

Each input stores five block totals per arm.  Resampling matched block indices
(not individual queries) avoids pretending that the roughly 60 within-block
queries in a cohort block are independent replicates.

This does **not** control machine-level drift.  Arms ran sequentially, each in
its own subprocess: the outer loop finished one arm before starting the next,
so all CDG blocks ran before all FTS5 blocks and then all gap blocks.  Matching
indices only align a block's position inside its own arm's run.  Five blocks is
the whole sample.  On PEPS the three policy arms recorded the same aggregate
representation counts, and the selected/all-compact interval still excludes 1.0.
That shows an interval can exclude 1.0 without a representation difference; it
does not isolate configuration effects from measurement variation and does not
establish a calibrated noise floor.  Treat these intervals as descriptive: they
carry no superiority or equivalence claim.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path


def bootstrap_ratio(numerator, denominator, seed=20261203, rounds=20000):
    if len(numerator) != len(denominator):
        raise ValueError("block counts differ")
    ratios = [a / b for a, b in zip(numerator, denominator)]
    rng = random.Random(seed)
    draws = []
    for _ in range(rounds):
        sample = [ratios[rng.randrange(len(ratios))] for _ in ratios]
        draws.append(statistics.fmean(sample))
    draws.sort()
    return {
        "blocks": len(ratios),
        "block_ratios": ratios,
        "mean_ratio": statistics.fmean(ratios),
        "median_ratio": statistics.median(ratios),
        "ci95": [draws[int(0.025 * rounds)], draws[int(0.975 * rounds) - 1]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", type=Path, default=Path("research/campaigns/freebuff-cdg-003"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    root = args.campaign
    report = {"method": "paired block bootstrap, 20,000 resamples", "campaign": "CDG-FB-003"}

    adaptive = json.loads((root / "adaptive-confirm.json").read_text())
    adaptive_out = {}
    for family, payload in adaptive["families"].items():
        evaluations = payload["evaluations"]
        comparisons = {}
        for numerator, denominator in (
            ("selected", "fixed"),
            ("selected", "all_compact"),
            ("all_compact", "fixed"),
        ):
            comparisons[f"{numerator}_vs_{denominator}"] = bootstrap_ratio(
                evaluations[numerator]["block_totals_ms"],
                evaluations[denominator]["block_totals_ms"],
            )
        adaptive_out[family] = comparisons
    report["adaptive_latency_ratio"] = adaptive_out

    equiv = json.loads((root / "equiv-bips-zstd.json").read_text())
    arms = equiv["families"]["bips"]["timings"]
    report["equiv_latency_ratio"] = {
        "fts5_vs_cdg": bootstrap_ratio(
            arms["fts5"]["block_totals_ms"], arms["cdg"]["block_totals_ms"]
        ),
        "gap_vs_cdg": bootstrap_ratio(
            arms["gap"]["block_totals_ms"], arms["cdg"]["block_totals_ms"]
        ),
    }

    output = args.out or root / "paired-ci.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
