#!/usr/bin/env python3
"""Pareto frontier of adaptive policies from the committed validation artifact."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--selection",
        type=Path,
        default=Path("research/campaigns/freebuff-cdg-003/adaptive-select.json"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("research/campaigns/freebuff-cdg-003/pareto.json"),
    )
    args = parser.parse_args()
    payload = json.loads(args.selection.read_text())
    points = payload["validation_evaluations"]
    names = [
        name
        for name, value in points.items()
        if name != "positional" and value["representations"]["compact"] > 0
    ]
    frontier = []
    for name in names:
        latency = points[name]["latency_ratio_vs_positional"]
        storage = points[name]["storage_reduction_vs_positional"]
        dominated = any(
            other != name
            and points[other]["latency_ratio_vs_positional"] <= latency
            and points[other]["storage_reduction_vs_positional"] >= storage
            and (
                points[other]["latency_ratio_vs_positional"] < latency
                or points[other]["storage_reduction_vs_positional"] > storage
            )
            for other in names
        )
        if not dominated:
            frontier.append(
                {
                    "policy": name,
                    "latency_ratio_vs_positional": latency,
                    "storage_reduction_vs_positional": storage,
                    "compact_revisions": points[name]["representations"]["compact"],
                }
            )
    frontier.sort(key=lambda point: point["latency_ratio_vs_positional"])
    report = {
        "campaign": "CDG-FB-003",
        "source": str(args.selection),
        "objective": "minimize active-scope count p50 ratio, maximize durable-byte reduction",
        "points": {
            name: {
                "latency_ratio_vs_positional": value["latency_ratio_vs_positional"],
                "storage_reduction_vs_positional": value["storage_reduction_vs_positional"],
                "compact_revisions": value["representations"]["compact"],
            }
            for name, value in points.items()
        },
        "frontier": frontier,
    }
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["frontier"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
