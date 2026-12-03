#!/usr/bin/env python3
"""Aggregate kernel benchmark runner screens.

Reports per-runner Gate B decisions and the cross-runner summary.  Runner
screens are separate processes on one host; they are not independent machines.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

GATE = {"min_median_ratio": 1.10, "min_wins": 8, "blocks": 9}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    paths = [Path(item) for item in args.reports.split(",") if item]
    runners = []
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        runners.append(
            {
                "report": str(path),
                "seed": report.get("seed"),
                "corpus": report.get("corpus", {}).get("name"),
                "regimes": {
                    regime: {
                        key: report["regimes"][regime][key]
                        for key in (
                            "selected_baseline",
                            "selected_candidate",
                            "paired_median_ratio",
                            "wins",
                            "blocks",
                            "screen_pass",
                            "bootstrap_95",
                        )
                    }
                    for regime in report["regimes"]
                },
            }
        )
    summary = {"runners": len(runners), "gate": GATE, "regimes": {}}
    for regime in ("prepare_and_count", "count_only"):
        medians = [runner["regimes"][regime]["paired_median_ratio"] for runner in runners]
        wins = [runner["regimes"][regime]["wins"] for runner in runners]
        summary["regimes"][regime] = {
            "runner_medians": medians,
            "runner_wins": wins,
            "median_of_medians": statistics.median(medians),
            "all_runners_pass": all(
                runner["regimes"][regime]["screen_pass"] for runner in runners
            ),
            "min_wins": min(wins) if wins else None,
        }
    text = json.dumps({"summary": summary, "runners": runners}, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
