#!/usr/bin/env python3
"""CDG-R001 auxiliary validity scan: is the LP value <= the exact cost, per query?

The derivation's falsification condition 2 is checked here at query
granularity, over every co-access layout, on the split named on the command
line.  Writes ``analysis/validity_<split>.json``.

    python3 analysis/validity_scan.py --split dev
    python3 analysis/validity_scan.py --split heldout
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bound_check as bc  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "heldout"), required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    seeds = range(0, 100) if args.split == "dev" else range(100, 200)
    checks = 0
    violations = 0
    worst = 0.0
    ratios = []
    missing_coverage = 0
    for family in bc.benchmark.FAMILIES:
        for seed in seeds:
            instance = bc.benchmark.build_instance(seed, family)
            layouts = bc.matched_layouts(instance)
            for name, layout in layouts.items():
                if layout.family != bc.COACCESS:
                    continue
                for query in instance.queries:
                    problem, _ids = bc.oracle.selection_problem(
                        instance, layout, query.required, bc.WEIGHTS
                    )
                    if not bc.oracle._problem_is_feasible(problem):
                        missing_coverage += 1
                        continue
                    chosen = bc.oracle.solve_selection(problem, "auto")
                    # the committed exact cost, reached through the oracle module
                    exact = bc.oracle.selection_lab.cost(problem, chosen)
                    lp = bc.lp_query_value(problem)
                    checks += 1
                    if lp > exact + 1e-9:
                        violations += 1
                        worst = max(worst, lp - exact)
                    if lp > 1e-9:
                        ratios.append(exact / lp)

    payload = {
        "split": args.split,
        "query_layout_checks": checks,
        "lp_above_exact_violations": violations,
        "worst_lp_minus_exact": worst,
        "infeasible_queries_skipped": missing_coverage,
        "min_exact_over_lp": min(ratios) if ratios else None,
        "median_exact_over_lp": sorted(ratios)[len(ratios) // 2] if ratios else None,
        "max_exact_over_lp": max(ratios) if ratios else None,
    }
    out = args.out or (HERE / f"validity_{args.split}.json")
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
