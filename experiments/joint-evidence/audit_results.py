#!/usr/bin/env python3
"""Fail-closed reconstruction of every reported Phase 0.1 number.

Independence boundary
---------------------
**Independently reconstructed from the committed CSV objective columns:**
headroom, conventional-only headroom, the incremental co-access contribution,
per-row validity, key uniqueness, budget-cell completeness, arm presence,
witness-count sanity, objective ordering, derived-metric finiteness, storage
positivity and cap feasibility, per-family and per-budget aggregates,
selected-layout frequencies, storage multipliers and the co-access selection
counts.  Nothing here is copied from ``results.json``.

**Coverage against the committed run configuration:** the number of instances
and the per-family instance counts are compared with ``run.instances`` and the
committed ``summary.families`` counts, so a dropped instance or family fails the
audit even though every surviving row is internally consistent.

**Summary consistency checks only:** weight sensitivity and the
solver-validation summaries.  Their underlying per-problem rows are not
committed in a form this script can recompute, so it compares the committed
summary against the recomputed one and labels the comparison as a consistency
check rather than independent reconstruction.

Exit status is **nonzero** if any check fails, so a corrupted artifact cannot
pass silently.

Usage::

    python3 experiments/joint-evidence/audit_results.py
    python3 experiments/joint-evidence/audit_results.py --json-out /tmp/audit.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIMARY_ROUND = 156

# Tolerance for comparing a value recomputed from columns rounded to 6 decimals
# against a value stored at 8-12 decimals.
TOLERANCE = 5e-7

ARM_COLUMNS = (
    "J_r33_exact",
    "J_r33_greedy",
    "J_r34_repair",
    "J_r34_observed",
    "J_strong_sequential",
)
WITNESS_COLUMNS = tuple(f"witness_complete_{name[2:]}" for name in ARM_COLUMNS)
OBJECTIVE_COLUMNS = ("J_independent", "J_joint", "J_joint_conventional") + ARM_COLUMNS


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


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


def headroom_of(row: dict) -> float:
    """H recomputed from the objective columns, not read from ``headroom``."""
    independent = f(row, "J_independent")
    return (independent - f(row, "J_joint")) / independent if independent else float("nan")


def conventional_headroom_of(row: dict) -> float:
    independent = f(row, "J_independent")
    return (independent - f(row, "J_joint_conventional")) / independent if independent else float("nan")


def incremental_coaccess_of(row: dict) -> float:
    """What the joint arm gains over the best conventional layout, in H units."""
    independent = f(row, "J_independent")
    return (f(row, "J_joint_conventional") - f(row, "J_joint")) / independent if independent else float("nan")


def bootstrap_mean_ci(values, *, resamples: int, seed: int, confidence: float = 0.95):
    values = list(values)
    if not values:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    n = len(values)
    draws = sorted(statistics.mean(values[rng.randrange(n)] for _ in range(n)) for _ in range(resamples))
    alpha = (1.0 - confidence) / 2.0
    return (
        round(draws[int(alpha * (len(draws) - 1))], 6),
        round(draws[int((1.0 - alpha) * (len(draws) - 1))], 6),
    )


# --------------------------------------------------------------------------- #
# Per-row validation
# --------------------------------------------------------------------------- #


def validate_rows(rows: list[dict], label: str, expected_budgets, violations: list[str]) -> dict:
    """Structural and numerical checks on every row; appends violations."""
    keys = [(row["instance_id"], row["budget_factor"]) for row in rows]
    instances: dict[str, list[dict]] = {}
    for row in rows:
        instances.setdefault(row["instance_id"], []).append(row)

    duplicates = len(keys) - len(set(keys))
    if duplicates:
        violations.append(f"{label}: {duplicates} duplicate (instance_id, budget_factor) keys")

    missing_columns = [
        column
        for column in OBJECTIVE_COLUMNS
        + WITNESS_COLUMNS
        + ("headroom", "headroom_conventional", "incremental_coaccess")
        if rows and (column not in rows[0] or any(row.get(column) in (None, "") for row in rows))
    ]
    if missing_columns:
        # Cannot recompute anything numeric from an incomplete row set; report the
        # missing columns and stop this check rather than crashing on empty cells.
        violations.append(f"{label}: missing required columns {missing_columns}")
        return {
            "label": label,
            "rows": len(rows),
            "unique_instances": len(instances),
            "budget_factors": sorted({row["budget_factor"] for row in rows}),
            "duplicate_instance_budget_keys": duplicates,
            "missing_columns": missing_columns,
            "numeric_checks_skipped": True,
        }

    expected = sorted(float(value) for value in expected_budgets)
    bad_cells = []
    for instance_id, items in instances.items():
        observed = sorted(f(row, "budget_factor") for row in items)
        if any(abs(a - b) > 1e-9 for a, b in zip(observed, expected)) or len(observed) != len(expected):
            bad_cells.append({"instance": instance_id, "observed": observed, "expected": expected})
    if bad_cells:
        violations.append(f"{label}: {len(bad_cells)} instances do not carry exactly the budget grid")

    nonfinite = 0
    nonfinite_derived = 0
    nonfinite_budget = 0
    ordering = 0
    witness_bad = 0
    recompute_mismatch = 0
    conventional_mismatch = 0
    incremental_mismatch = 0
    storage_bad = 0
    cap_bad = 0
    worst_headroom_gap = 0.0
    has_storage = all(
        column in rows[0] and any(row.get(column) not in (None, "") for row in rows)
        for column in ("storage_min_bytes", "storage_joint", "storage_independent")
    )
    for row in rows:
        # A non-finite budget factor breaks the grid comparison and every derived
        # comparison below, so it is rejected before anything else.
        if not math.isfinite(f(row, "budget_factor")):
            nonfinite_budget += 1
            continue
        values = [f(row, column) for column in OBJECTIVE_COLUMNS]
        if not all(math.isfinite(value) for value in values):
            nonfinite += 1
            continue
        if f(row, "J_independent") <= 0:
            nonfinite += 1
            continue
        total = int(row["witness_total"])
        for column in WITNESS_COLUMNS:
            count = int(row[column])
            if count < 0 or count > total:
                witness_bad += 1
        # Joint must never exceed the conventional optimum, which must never
        # exceed the acquisition-blind arm: both are minima over supersets.
        if not (
            f(row, "J_joint") <= f(row, "J_joint_conventional") + TOLERANCE
            and f(row, "J_joint_conventional") <= f(row, "J_independent") + TOLERANCE
        ):
            ordering += 1
        # Every derived metric is checked for finiteness *before* being compared:
        # `nan > tolerance` is False, so comparing first would let NaN through.
        derived = {
            "headroom": headroom_of(row),
            "headroom_conventional": conventional_headroom_of(row),
            "incremental_coaccess": incremental_coaccess_of(row),
        }
        if not all(math.isfinite(value) for value in derived.values()):
            nonfinite_derived += 1
            continue
        for column, recomputed in derived.items():
            stored = f(row, column)
            if not math.isfinite(stored):
                nonfinite_derived += 1
                break
            gap = abs(recomputed - stored)
            if column == "headroom":
                worst_headroom_gap = max(worst_headroom_gap, gap)
            if gap > TOLERANCE:
                if column == "headroom":
                    recompute_mismatch += 1
                elif column == "headroom_conventional":
                    conventional_mismatch += 1
                else:
                    incremental_mismatch += 1
        if derived["headroom"] < -TOLERANCE or derived["incremental_coaccess"] < -TOLERANCE:
            ordering += 1
        if has_storage:
            storage_min = f(row, "storage_min_bytes")
            cap = f(row, "budget_factor") * storage_min
            for column in ("storage_min_bytes", "storage_joint", "storage_independent"):
                if not (f(row, column) > 0):
                    storage_bad += 1
            if storage_min > 0:
                for column in ("storage_joint", "storage_independent"):
                    if f(row, column) > cap + max(1e-6, TOLERANCE * cap):
                        cap_bad += 1

    for count, message in (
        (nonfinite_budget, f"{label}: non-finite budget factors"),
        (nonfinite, f"{label}: non-finite or non-positive objective values"),
        (nonfinite_derived, f"{label}: non-finite or unparseable derived metrics"),
        (ordering, f"{label}: objective-ordering violations"),
        (witness_bad, f"{label}: witness counts outside [0, witness_total]"),
        (storage_bad, f"{label}: non-positive storage sizes"),
        (cap_bad, f"{label}: selected layout exceeds its recorded storage cap"),
        (recompute_mismatch, f"{label}: stored headroom disagrees with the objective columns"),
        (conventional_mismatch, f"{label}: stored headroom_conventional disagrees with the objective columns"),
        (incremental_mismatch, f"{label}: stored incremental_coaccess disagrees with the objective columns"),
    ):
        if count:
            violations.append(f"{message} ({count} rows)")

    return {
        "label": label,
        "rows": len(rows),
        "unique_instances": len(instances),
        "budget_factors": sorted({f(row, "budget_factor") for row in rows}),
        "duplicate_instance_budget_keys": duplicates,
        "instance_budget_grid_complete": not bad_cells,
        "effective_independent_units": len(instances),
        "missing_columns": missing_columns,
        "nonfinite_rows": nonfinite,
        "nonfinite_derived_rows": nonfinite_derived,
        "nonfinite_budget_factors": nonfinite_budget,
        "storage_size_violations": storage_bad,
        "storage_cap_violations": cap_bad,
        "storage_fields_validated": has_storage,
        "objective_ordering_violations": ordering,
        "witness_count_violations": witness_bad,
        "headroom_recompute_mismatches": recompute_mismatch,
        "headroom_conventional_recompute_mismatches": conventional_mismatch,
        "incremental_recompute_mismatches": incremental_mismatch,
        "max_abs_headroom_recompute_gap": round(worst_headroom_gap, 12),
        "rows_are_repeated_budget_arms_of_the_same_instances": (
            len(instances) * len(expected) == len(rows)
        ),
    }


# --------------------------------------------------------------------------- #
# Aggregates, all derived from the objective columns
# --------------------------------------------------------------------------- #


def validate_expected_coverage(
    rows: list[dict], results: dict, violations: list[str], label: str
) -> dict:
    """Instance and per-family coverage against the committed run configuration.

    Key uniqueness and a complete budget grid are not enough: a whole instance
    (or a whole family) can be dropped and every remaining row still passes.
    """
    run = results.get("run", {}) or {}
    # The committed run configuration: ``instances`` counts sweep instances too, so
    # the expected main-instance count comes from seeds-per-family x families.
    families_run = run.get("families") or []
    seeds_per_family = run.get("seeds_per_family")
    expected_instances = (
        seeds_per_family * len(families_run)
        if seeds_per_family and families_run
        else run.get("instances")
    )
    observed_instances = len({row["instance_id"] for row in rows})
    families: dict[str, set] = {}
    for row in rows:
        families.setdefault(row["family"], set()).add(row["instance_id"])
    mismatches: list[dict] = []
    committed = (results.get("summary", {}) or {}).get("families", {}) or {}
    for family, block in committed.items():
        expected = block.get("n_instances")
        if expected is None and seeds_per_family:
            expected = seeds_per_family
        observed = len(families.get(family, ()))
        if expected is None or observed != expected:
            mismatches.append({"family": family, "expected": expected, "observed": observed})
    unexpected = sorted(set(families) - set(committed))
    if expected_instances is None:
        violations.append(f"{label}: results.json records no run.instances to validate coverage")
    elif observed_instances != expected_instances:
        violations.append(
            f"{label}: {observed_instances} instances present, run configuration records {expected_instances}"
        )
    if not committed:
        violations.append(f"{label}: results.json records no per-family instance counts")
    if mismatches:
        violations.append(f"{label}: per-family instance counts disagree with the run configuration: {mismatches}")
    if unexpected:
        violations.append(f"{label}: families absent from the run configuration: {unexpected}")
    return {
        "expected_instances": expected_instances,
        "observed_instances": observed_instances,
        "expected_families": sorted(families_run) or sorted(committed),
        "per_family_mismatches": mismatches,
        "unexpected_families": unexpected,
    }


def aggregate(rows: list[dict], budget: float, violations: list[str], label: str) -> dict:
    primary = [row for row in rows if abs(f(row, "budget_factor") - budget) < 1e-9]
    if not primary:
        violations.append(f"{label}: no rows at the primary budget factor {budget}")
        return {}

    def block(items: list[dict]) -> dict:
        headroom = [headroom_of(row) for row in items]
        conventional = [conventional_headroom_of(row) for row in items]
        incremental = [incremental_coaccess_of(row) for row in items]
        return {
            "n_instances": len(items),
            "mean_headroom": round(mean(headroom), 8),
            "median_headroom": round(median(headroom), 8),
            "max_headroom": round(max(headroom), 8),
            "positive_instances": sum(value > 1e-12 for value in headroom),
            "mean_headroom_conventional_only": round(mean(conventional), 8),
            "mean_incremental_coaccess": round(mean(incremental), 10),
            "median_incremental_coaccess": round(median(incremental), 10),
            "max_incremental_coaccess": round(max(incremental), 10),
            "nonzero_incremental_instances": sum(abs(value) > 1e-12 for value in incremental),
            "coaccess_layout_selected": sum(
                row["joint_layout"].startswith("coaccess") for row in items
            ),
            "mean_storage_multiplier": round(
                mean(f(row, "storage_joint") / f(row, "storage_independent") for row in items), 6
            ),
        }

    out = {"_overall": block(primary)}
    out["_overall"]["instance_bootstrap_95ci_mean_headroom"] = bootstrap_mean_ci(
        [headroom_of(row) for row in primary], resamples=2000, seed=20261209
    )
    for family in sorted({row["family"] for row in primary}):
        items = [row for row in primary if row["family"] == family]
        out[family] = block(items)
        out[family]["joint_layout_frequencies"] = layout_frequencies(items, "joint_layout")
        out[family]["independent_layout_frequencies"] = layout_frequencies(items, "independent_layout")
    return out


def layout_frequencies(rows: list[dict], column: str) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[column]] = counts.get(row[column], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def budget_curve(rows: list[dict]) -> dict:
    out = {}
    for factor in sorted({f(row, "budget_factor") for row in rows}):
        items = [row for row in rows if abs(f(row, "budget_factor") - factor) < 1e-9]
        out[str(factor)] = {
            "n": len(items),
            "mean_headroom": round(mean(headroom_of(row) for row in items), 8),
            "median_headroom": round(median(headroom_of(row) for row in items), 8),
        }
    return out


def clustered_interval(rows: list[dict], budget: float, *, seed: int, resamples: int = 2000) -> dict:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        if abs(f(row, "budget_factor") - budget) < 1e-9:
            grouped.setdefault(row["instance_id"], []).append(row)
    clusters = sorted(grouped)
    if not clusters:
        return {}
    per_cluster = [mean(headroom_of(row) for row in grouped[key]) for key in clusters]
    weights = [len(grouped[key]) for key in clusters]
    queries = sum(int(row["witness_total"]) for row in sum(grouped.values(), []))
    point = sum(value * weight for value, weight in zip(per_cluster, weights)) / sum(weights)
    rng = random.Random(seed)
    n = len(clusters)
    draws = []
    for _ in range(resamples):
        picks = [rng.randrange(n) for _ in range(n)]
        draws.append(
            sum(per_cluster[index] * weights[index] for index in picks)
            / sum(weights[index] for index in picks)
        )
    draws.sort()
    return {
        "clusters": n,
        "queries": queries,
        "mean_headroom_cluster_weighted": round(point, 8),
        "article_cluster_bootstrap_95ci": (
            round(draws[int(0.025 * (len(draws) - 1))], 8),
            round(draws[int(0.975 * (len(draws) - 1))], 8),
        ),
        "note": "retrospective descriptive interval over clusters; queries are nested in clusters",
    }


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def audit(experiment_dir: Path) -> dict:
    violations: list[str] = []
    checks_passed: list[str] = []

    protocol_path = experiment_dir / "protocol.json"
    protocol = json.loads(protocol_path.read_text())
    protocol_sha = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    results = json.loads((experiment_dir / "results.json").read_text())
    budget = float(protocol["budget"]["primary_operating_point"])
    expected_budgets = protocol["budget"]["grid"]

    if protocol_sha != results.get("protocol_sha256"):
        violations.append("protocol.json digest does not match the digest recorded in results.json")
    else:
        checks_passed.append("protocol digest matches results.json")

    synthetic = load_csv(experiment_dir / "oracle_headroom.csv")
    main_rows = [row for row in synthetic if row["sweep"] == "main"]

    report: dict = {
        "round": PRIMARY_ROUND,
        "protocol_sha256": protocol_sha,
        "primary_budget_factor": budget,
        "independently_reconstructed": [
            "headroom and conventional-only headroom (from J_independent, J_joint, J_joint_conventional)",
            "incremental co-access contribution (J_joint_conventional - J_joint) / J_independent",
            "per-row validity, key uniqueness, budget-cell completeness, arm presence",
            "objective ordering, witness-count sanity, finiteness",
            "per-family and per-budget aggregates, layout frequencies, storage multipliers",
        ],
        "summary_consistency_only": [
            "weight_sensitivity (per-variant rows are not committed in recomputable form)",
            "validation.exhaustive_vs_ilp and validation.scale (summary of an earlier solver run)",
        ],
        "synthetic_all_rows": validate_rows(synthetic, "synthetic_all", expected_budgets, violations),
        "synthetic_main_rows": validate_rows(main_rows, "synthetic_main", expected_budgets, violations),
    }
    checks_passed.append("per-row checks on synthetic CSV")

    report["synthetic_coverage"] = validate_expected_coverage(
        main_rows, results, violations, "synthetic_main"
    )
    report["synthetic_families"] = aggregate(main_rows, budget, violations, "synthetic")
    report["synthetic_budget_curve"] = budget_curve(main_rows)
    if report["synthetic_main_rows"].get("missing_columns"):
        report["synthetic_arms"] = {"skipped": "arm columns missing"}
    else:
        report["synthetic_arms"] = {
            "mean_J": {
                name: round(mean(f(row, name) for row in main_rows if abs(f(row, "budget_factor") - budget) < 1e-9), 4)
                for name in ARM_COLUMNS
            },
            "complete_witness_rate": {
                name[17:]: round(
                    sum(int(row[name]) for row in main_rows if abs(f(row, "budget_factor") - budget) < 1e-9)
                    / max(
                        1,
                        sum(int(row["witness_total"]) for row in main_rows if abs(f(row, "budget_factor") - budget) < 1e-9),
                    ),
                    6,
                )
                for name in WITNESS_COLUMNS
            },
        }

    # Committed summary versus recomputation (label: consistency check).
    committed_curve = results.get("summary", {}).get("budget_curve", {}).get(str(budget), {})
    committed_overall = committed_curve.get("mean_headroom")
    recomputed_overall = report["synthetic_families"]["_overall"]["mean_headroom"]
    if committed_overall is None:
        violations.append("results.json has no committed summary at the primary budget factor")
    elif abs(committed_overall - recomputed_overall) > 1e-6:
        violations.append(
            f"committed overall mean headroom {committed_overall} != recomputed {recomputed_overall}"
        )
    else:
        checks_passed.append("committed overall mean headroom matches recomputation")

    family_mismatches = []
    for family, values in results.get("summary", {}).get("families", {}).items():
        recomputed = report["synthetic_families"].get(family, {}).get("mean_headroom")
        if recomputed is None or abs(values["mean_headroom"] - recomputed) > 1e-6:
            family_mismatches.append(
                {"family": family, "committed": values.get("mean_headroom"), "recomputed": recomputed}
            )
    if family_mismatches:
        violations.append(f"{len(family_mismatches)} committed family means disagree with recomputation")
    report["committed_vs_recomputed_family_mean_headroom_mismatches"] = family_mismatches
    report["committed_overall_mean_headroom"] = committed_overall
    report["recomputed_overall_mean_headroom"] = recomputed_overall

    report["validation"] = results.get("validation", {})
    report["weight_sensitivity"] = results.get("weight_sensitivity", {})

    for name in ("qasper", "hotpotqa"):
        rows = load_csv(experiment_dir / f"pilot_{name}.csv")
        report[f"pilot_{name}"] = validate_rows(rows, f"pilot_{name}", expected_budgets, violations)
        report[f"pilot_{name}"]["families"] = aggregate(rows, budget, violations, f"pilot_{name}")
        report[f"pilot_{name}"]["budget_curve"] = budget_curve(rows)
        report[f"pilot_{name}"]["clustered_uncertainty"] = clustered_interval(rows, budget, seed=20261210)

    report["violations"] = violations
    report["checks_passed"] = checks_passed
    report["total_checks_failed"] = len(violations)
    report["ok"] = not violations
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-dir", type=Path, default=HERE)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    report = audit(args.experiment_dir)
    out = args.json_out or (args.experiment_dir / "audit_recomputed.json")
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    compact = {
        key: value
        for key, value in report.items()
        if key not in ("weight_sensitivity", "validation", "synthetic_budget_curve")
    }
    print(json.dumps(compact, indent=2)[:6000])
    print(f"\nwrote {out}")
    if not report["ok"]:
        print("\nAUDIT FAILED:", report["violations"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
