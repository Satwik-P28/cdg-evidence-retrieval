#!/usr/bin/env python3
"""Independent reconstruction of every reported Phase 0.1 number from raw artifacts.

This script deliberately shares no code with ``oracle.py``/``benchmark.py``: it
reads only the committed CSV/JSON artifacts and recomputes the reported
statistics, so a reporting bug cannot hide behind the code that produced it.

Usage::

    python3 experiments/joint-evidence/audit_results.py
    python3 experiments/joint-evidence/audit_results.py --json-out /tmp/audit.json

Checks
------
* row counts, unique instances, duplicate (instance, budget) keys;
* whether rows are repeated arms of the same instances rather than independent
  observations (they are: 1,240 instances x 5 budget factors);
* presence of every reported arm, and complete-witness accounting per arm;
* exhaustive-versus-ILP agreement and materialised-store verification outcomes;
* mean/median headroom, positive frequency, per-family headroom;
* full-oracle versus conventional-only headroom;
* selected-layout frequencies and joint/independent storage multipliers;
* objective-weight sensitivity recalled from the committed results file;
* cluster-level (article) bootstrap intervals for QASPER and instance-level
  bootstrap intervals for the synthetic families.

All intervals are retrospective descriptive analyses of already-collected
development data.  Nothing here is prospective confirmation, and nothing here
turns 6,200 rows into 6,200 independent observations.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIMARY_ROUND = 156

# Columns every synthetic row must carry for the reported claims to be checkable.
ARM_COLUMNS = (
    "J_r33_exact",
    "J_r33_greedy",
    "J_r34_repair",
    "J_r34_observed",
    "J_strong_sequential",
)
WITNESS_COLUMNS = tuple(f"witness_complete_{name[2:]}" for name in ARM_COLUMNS)


def load_csv(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def f(row: dict, key: str) -> float:
    return float(row[key])


def mean(values) -> float:
    values = list(values)
    return statistics.mean(values) if values else float("nan")


def median(values) -> float:
    values = list(values)
    return statistics.median(values) if values else float("nan")


def bootstrap_mean_ci(values, *, resamples: int, seed: int, confidence: float = 0.95):
    """Cluster-level percentile bootstrap of a mean over independent units."""
    values = list(values)
    if not values:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    n = len(values)
    draws = []
    for _ in range(resamples):
        draws.append(statistics.mean(values[rng.randrange(n)] for _ in range(n)))
    draws.sort()
    alpha = (1.0 - confidence) / 2.0
    lower = draws[int(alpha * (len(draws) - 1))]
    upper = draws[int((1.0 - alpha) * (len(draws) - 1))]
    return (round(lower, 6), round(upper, 6))


def cluster_rows(rows: list[dict]) -> dict[str, list[dict]]:
    """Group rows by instance (article for QASPER), preserving all budgets."""
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["instance_id"], []).append(row)
    return grouped


def primary_rows(rows: list[dict], budget: float) -> list[dict]:
    return [row for row in rows if abs(f(row, "budget_factor") - budget) < 1e-9]


def check_rows(rows: list[dict], label: str, budget: float) -> dict:
    keys = [(row["instance_id"], row["budget_factor"]) for row in rows]
    instances = {row["instance_id"] for row in rows}
    budgets = sorted({f(row, "budget_factor") for row in rows})
    repeats = {}
    for row in rows:
        repeats[row["instance_id"]] = repeats.get(row["instance_id"], 0) + 1
    missing_arms = [
        column
        for column in ARM_COLUMNS + WITNESS_COLUMNS
        if not all(row.get(column) not in (None, "") for row in rows)
    ]
    primary = primary_rows(rows, budget)
    complete = {
        column[17:]: (
            sum(int(row[column]) for row in primary) / sum(int(row["witness_total"]) for row in primary)
            if primary
            else float("nan")
        )
        for column in WITNESS_COLUMNS
    }
    return {
        "label": label,
        "rows": len(rows),
        "unique_instances": len(instances),
        "budget_factors": budgets,
        "duplicate_instance_budget_keys": len(keys) - len(set(keys)),
        "rows_per_instance": sorted(set(repeats.values())),
        "rows_are_repeated_arms_not_independent_observations": len(repeats) * len(budgets) == len(rows),
        "effective_independent_units": len(instances),
        "missing_arm_columns": missing_arms,
        "primary_budget": budget,
        "primary_rows": len(primary),
        "complete_witness_rate_by_arm": {name: round(value, 4) for name, value in complete.items()},
    }


def family_statistics(rows: list[dict], budget: float) -> dict:
    primary = primary_rows(rows, budget)
    families = sorted({row["family"] for row in primary})
    out: dict[str, dict] = {}
    for family in families:
        items = [row for row in primary if row["family"] == family]
        headroom = [f(row, "headroom") for row in items]
        out[family] = {
            "n_instances": len(items),
            "mean_headroom": round(mean(headroom), 6),
            "median_headroom": round(median(headroom), 6),
            "max_headroom": round(max(headroom), 6),
            "min_headroom": round(min(headroom), 6),
            "positive_fraction": round(sum(value > 1e-9 for value in headroom) / len(headroom), 4),
            "mean_headroom_conventional_only": round(
                mean(f(row, "headroom_conventional") for row in items), 6
            ),
            "joint_layout_frequencies": layout_frequencies(items, "joint_layout"),
            "independent_layout_frequencies": layout_frequencies(items, "independent_layout"),
            "mean_storage_multiplier": round(
                mean(f(row, "storage_joint") / f(row, "storage_independent") for row in items), 4
            ),
        }
    all_headroom = [f(row, "headroom") for row in primary]
    out["_overall"] = {
        "n_instances": len(primary),
        "mean_headroom": round(mean(all_headroom), 6),
        "median_headroom": round(median(all_headroom), 6),
        "positive_fraction": round(sum(value > 1e-9 for value in all_headroom) / len(all_headroom), 4),
        "mean_headroom_conventional_only": round(
            mean(f(row, "headroom_conventional") for row in primary), 6
        ),
        "instance_bootstrap_95ci_mean_headroom": bootstrap_mean_ci(
            all_headroom, resamples=2000, seed=20261207
        ),
        "coaccess_layout_selected": sum(
            row["joint_layout"].startswith("coaccess") for row in primary
        ),
    }
    return out


def layout_frequencies(rows: list[dict], column: str) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[column]] = counts.get(row[column], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def budget_curve(rows: list[dict]) -> dict:
    out = {}
    for factor in sorted({f(row, "budget_factor") for row in rows}):
        items = primary_rows(rows, factor)
        out[str(factor)] = {
            "n": len(items),
            "mean_headroom": round(mean(f(row, "headroom") for row in items), 6),
            "median_headroom": round(median(f(row, "headroom") for row in items), 6),
        }
    return out


def clustered_interval(rows: list[dict], budget: float, *, seed: int, resamples: int = 2000) -> dict:
    """Article-clustered bootstrap: resample clusters, not individual queries."""
    grouped = cluster_rows(primary_rows(rows, budget))
    clusters = sorted(grouped)
    per_cluster = [mean(f(row, "headroom") for row in grouped[key]) for key in clusters]
    # Weight clusters by their row count (articles have 1..k questions).
    weights = [len(grouped[key]) for key in clusters]
    point = sum(value * weight for value, weight in zip(per_cluster, weights)) / sum(weights)
    rng = random.Random(seed)
    draws = []
    n = len(clusters)
    for _ in range(resamples):
        picks = [rng.randrange(n) for _ in range(n)]
        numerator = sum(per_cluster[index] * weights[index] for index in picks)
        denominator = sum(weights[index] for index in picks)
        draws.append(numerator / denominator)
    draws.sort()
    lower = draws[int(0.025 * (len(draws) - 1))]
    upper = draws[int(0.975 * (len(draws) - 1))]
    return {
        "clusters": n,
        "queries": sum(weights),
        "mean_headroom_cluster_weighted": round(point, 6),
        "article_cluster_bootstrap_95ci": (round(lower, 6), round(upper, 6)),
        "note": "retrospective descriptive interval over articles; questions are nested in articles",
    }


def audit(experiment_dir: Path) -> dict:
    protocol = json.loads((experiment_dir / "protocol.json").read_text())
    protocol_sha = hashlib.sha256((experiment_dir / "protocol.json").read_bytes()).hexdigest()
    results = json.loads((experiment_dir / "results.json").read_text())
    budget = float(protocol["budget"]["primary_operating_point"])

    synthetic = load_csv(experiment_dir / "oracle_headroom.csv")
    main_rows = [row for row in synthetic if row["sweep"] == "main"]
    report: dict = {
        "round": PRIMARY_ROUND,
        "protocol_sha256": protocol_sha,
        "protocol_sha256_matches_results": protocol_sha == results.get("protocol_sha256"),
        "primary_budget_factor": budget,
        "synthetic_all_rows": check_rows(synthetic, "synthetic_all", budget),
        "synthetic_main_rows": check_rows(main_rows, "synthetic_main", budget),
    }

    report["synthetic_families"] = family_statistics(main_rows, budget)
    report["synthetic_budget_curve"] = budget_curve(main_rows)
    report["synthetic_arms"] = {
        "mean_J": {
            name: round(mean(f(row, name) for row in primary_rows(main_rows, budget)), 4)
            for name in ARM_COLUMNS
        },
        "mean_headroom_against_arm": {
            name.replace("J_", ""): round(
                mean(f(row, f"headroom_vs_{name.replace('J_', '')}") for row in primary_rows(main_rows, budget)),
                6,
            )
            for name in ("J_r33_greedy", "J_r34_repair", "J_strong_sequential")
        },
    }

    report["validation"] = {
        "exhaustive_vs_ilp": results["validation"]["exhaustive_vs_ilp"],
        "scale": results["validation"]["scale"],
        "layouts": {
            key: value
            for key, value in results["validation"]["layouts"].items()
            if key != "store_modes"
        },
        "store_checks": len(results["validation"]["layouts"].get("store_modes", [])),
        "store_byte_mismatches": sum(
            1
            for row in results["validation"]["layouts"].get("store_modes", [])
            if row["store_bytes"] != row["modelled_bytes"]
        ),
    }
    report["weight_sensitivity"] = results.get("weight_sensitivity", {})

    # Cross-check the committed summary against the recomputed one.
    committed = results["summary"]["families"]
    mismatches = []
    for family, values in committed.items():
        recomputed = report["synthetic_families"][family]["mean_headroom"]
        if abs(values["mean_headroom"] - recomputed) > 1e-6:
            mismatches.append(
                {"family": family, "committed": values["mean_headroom"], "recomputed": recomputed}
            )
    report["committed_vs_recomputed_family_mean_headroom_mismatches"] = mismatches
    report["committed_overall_mean_headroom"] = (
        results["summary"]["budget_curve"].get(str(budget), {}).get("mean_headroom")
    )

    for name in ("qasper", "hotpotqa"):
        path = experiment_dir / f"pilot_{name}.csv"
        rows = load_csv(path)
        report[f"pilot_{name}"] = check_rows(rows, f"pilot_{name}", budget)
        report[f"pilot_{name}"]["families"] = family_statistics(rows, budget)
        report[f"pilot_{name}"]["budget_curve"] = budget_curve(rows)
        report[f"pilot_{name}"]["clustered_uncertainty"] = clustered_interval(
            rows, budget, seed=20261208
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-dir", type=Path, default=HERE)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    report = audit(args.experiment_dir)
    out = args.json_out or (args.experiment_dir / "audit_recomputed.json")
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k not in ("weight_sensitivity",)}, indent=2)[:6000])
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
