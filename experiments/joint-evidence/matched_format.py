#!/usr/bin/env python3
"""Matched-format storage ablation (review C1).

The reported Phase 0.1 result charges two representations to the same objective:
whole/fixed/CDC layouts by the real ``FrameSourceStore`` formula, and
grouped/shared layouts by the experimental ``CDGLK1`` linked pack.  That
confounds *physical layout* with *metadata encoding*: the linked pack stores one
digest per frame and uvarint refs per segment, while the store record repeats a
64-hex digest and a 32-byte checksum per segment.

This diagnostic holds the encoding fixed and asks whether the layout conclusion
survives:

``A``
    Current heterogeneous accounting (store formula for expressible layouts,
    ``CDGLK1`` bytes for hypothetical ones).  The reported experiment.
``B``
    Matched accounting: **every** layout charged its ``CDGLK1`` serialised
    length (``dataclasses.replace(layout, storage_bytes=storage_serialized_bytes)``).
``C``
    Deployed-format reference: the six layouts the shipped store can express,
    charged the real store formula.  A restricted representation-space
    reference, not a matched test of the hypothetical families.

A fourth view is reported for A and B: the *same absolute byte cap* applied to
both, so a change in feasible-layout admission can be separated from a change in
accounting.

Nothing here replaces the reported artifacts; it is a diagnostic, run on the same
instances, sweeps, weights, prediction seed, layout definitions and budget
factors as the reported experiment.

Usage::

    python3 experiments/joint-evidence/matched_format.py --stage synthetic --families uniform,clustered
    python3 experiments/joint-evidence/matched_format.py --stage synthetic --families redundant,mixed,paper_like
    python3 experiments/joint-evidence/matched_format.py --stage pilot
    python3 experiments/joint-evidence/matched_format.py --stage summarize
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for extra in (ROOT, HERE, HERE.parent / "round-33", HERE.parent / "round-34"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import benchmark  # noqa: E402
import candidate_layouts as cl  # noqa: E402
import oracle  # noqa: E402

BUDGETS = (1.0, 1.1, 1.25, 1.5, 2.0)
PRIMARY = 2.0
SECONDARY = 1.25
CAP_MODES = ("relative", "common_absolute")
ARMS = ("A", "B", "C")
CSV_FIELDS = [
    "arm",
    "cap_mode",
    "dataset",
    "instance_id",
    "family",
    "sweep",
    "budget_factor",
    "storage_min",
    "cap",
    "layouts_enumerated",
    "layouts_feasible",
    "blind_rule",
    "blind_layout",
    "conventional_layout",
    "joint_layout",
    "J_blind",
    "J_conventional",
    "J_joint",
    "H",
    "incremental_coaccess",
    "storage_term",
    "acquisition_term",
    "update_term",
    "storage_bytes",
    "witness_complete",
    "witness_total",
]


# --------------------------------------------------------------------------- #
# Accounting regimes
# --------------------------------------------------------------------------- #


def regime_layouts(instance: cl.Instance) -> dict[str, dict[str, cl.Layout]]:
    """The three representation spaces, all from one enumeration."""
    layouts = cl.enumerate_layouts(instance)
    return {
        # A: what the reported experiment charges.
        "A": dict(layouts),
        # B: one encoding for every layout.
        "B": {
            name: dataclasses.replace(layout, storage_bytes=layout.storage_serialized_bytes)
            for name, layout in layouts.items()
        },
        # C: only what the shipped store can express, on the store formula.
        "C": {name: layout for name, layout in layouts.items() if layout.store_expressible},
    }


def regime_totals(instance: cl.Instance, layouts: dict[str, cl.Layout], weights):
    """Exact-acquisition J for every layout, plus the conventional reference."""
    totals: dict[str, dict] = {}
    for name, layout in layouts.items():
        results, query_cost = oracle.layout_workload(instance, layout, weights)
        totals[name] = {
            "J": oracle.objective(instance, layout, query_cost, weights),
            "query_cost": query_cost,
            "storage": layout.storage_bytes,
            "update": layout.update_bytes,
            "family": layout.family,
            "witness_complete": sum(1 for result in results if result.complete),
        }
    blind_space = oracle.conventional_layouts(layouts)
    storage_min = min(layout.storage_bytes for layout in blind_space.values())
    blind = oracle.blind_layout_choice(blind_space, weights)
    return totals, storage_min, blind


def rows_for_regime(
    instance: cl.Instance,
    totals: dict[str, dict],
    storage_min: int,
    blind: dict[str, str],
    weights,
    *,
    arm: str,
    cap_mode: str,
    cap_min: int,
    dataset: str,
) -> list[dict]:
    """One row per budget factor for one arm and one cap mode."""
    rows: list[dict] = []
    for factor in BUDGETS:
        cap = factor * cap_min
        feasible = {
            name: value for name, value in totals.items() if value["storage"] <= cap + 1e-9
        }
        if not feasible:
            continue
        blind_feasible = [
            blind[rule] for rule in ("storage_min", "storage_plus_update") if blind[rule] in feasible
        ]
        blind_name = min(blind_feasible, key=lambda name: (totals[name]["J"], name))
        conventional_names = [
            name for name in feasible if totals[name]["family"] != "evidence_coaccess_group"
        ]
        conventional_name = min(
            conventional_names, key=lambda name: (totals[name]["J"], name)
        )
        joint_name = min(feasible, key=lambda name: (totals[name]["J"], name))
        independent = totals[blind_name]["J"]
        joint = totals[joint_name]["J"]
        conventional = totals[conventional_name]["J"]
        rows.append(
            {
                "arm": arm,
                "cap_mode": cap_mode,
                "dataset": dataset,
                "instance_id": instance.instance_id,
                "family": instance.family,
                "sweep": instance.parameters.get("sweep", "main"),
                "budget_factor": factor,
                "storage_min": storage_min,
                "cap": round(cap, 3),
                "layouts_enumerated": len(totals),
                "layouts_feasible": len(feasible),
                "blind_rule": "min_J_over_blind_rules",
                "blind_layout": blind_name,
                "conventional_layout": conventional_name,
                "joint_layout": joint_name,
                "J_blind": round(independent, 6),
                "J_conventional": round(conventional, 6),
                "J_joint": round(joint, 6),
                "H": round((independent - joint) / independent if independent else 0.0, 10),
                "incremental_coaccess": round(
                    (conventional - joint) / independent if independent else 0.0, 12
                ),
                "storage_term": round(weights.storage * totals[joint_name]["storage"], 4),
                "acquisition_term": round(totals[joint_name]["query_cost"], 4),
                "update_term": round(weights.update * totals[joint_name]["update"], 4),
                "storage_bytes": totals[joint_name]["storage"],
                "witness_complete": totals[joint_name]["witness_complete"],
                "witness_total": len(instance.queries),
            }
        )
    return rows


def evaluate_instance_rows(instance: cl.Instance, weights, dataset: str) -> list[dict]:
    """All arms and cap modes for one instance."""
    spaces = regime_layouts(instance)
    computed = {arm: regime_totals(instance, layouts, weights) for arm, layouts in spaces.items()}
    rows: list[dict] = []
    for arm in ARMS:
        totals, storage_min, blind = computed[arm]
        rows.extend(
            rows_for_regime(
                instance,
                totals,
                storage_min,
                blind,
                weights,
                arm=arm,
                cap_mode="relative",
                cap_min=storage_min,
                dataset=dataset,
            )
        )
    # Common absolute cap: both A and B are evaluated against A's storage minimum,
    # so the pair differs only in accounting, never in the bytes admitted.
    cap_min = computed["A"][1]
    for arm in ("A", "B"):
        totals, storage_min, blind = computed[arm]
        rows.extend(
            rows_for_regime(
                instance,
                totals,
                storage_min,
                blind,
                weights,
                arm=arm,
                cap_mode="common_absolute",
                cap_min=cap_min,
                dataset=dataset,
            )
        )
    return rows


# --------------------------------------------------------------------------- #
# I/O and aggregation
# --------------------------------------------------------------------------- #


def append_rows(path: Path, rows: list[dict]) -> None:
    mode = "a" if path.exists() else "w"
    with path.open(mode, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="raise")
        if mode == "w":
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in CSV_FIELDS})


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def mean(values) -> float:
    values = list(values)
    return statistics.mean(values) if values else float("nan")


def block(rows: list[dict]) -> dict:
    headroom = [float(row["H"]) for row in rows]
    incremental = [float(row["incremental_coaccess"]) for row in rows]
    return {
        "n_instances": len(rows),
        "mean_H": round(mean(headroom), 8),
        "median_H": round(statistics.median(headroom), 8) if headroom else float("nan"),
        "positive_instances": sum(value > 1e-12 for value in headroom),
        "mean_incremental_coaccess": round(mean(incremental), 12),
        "max_incremental_coaccess": round(max(incremental), 12) if incremental else float("nan"),
        "nonzero_incremental_instances": sum(abs(value) > 1e-12 for value in incremental),
        "coaccess_layout_selected": sum(
            row["joint_layout"].startswith("coaccess") for row in rows
        ),
        "mean_storage_min": round(mean(float(row["storage_min"]) for row in rows), 1),
        "mean_cap": round(mean(float(row["cap"]) for row in rows), 1),
        "mean_storage_term": round(mean(float(row["storage_term"]) for row in rows), 2),
        "mean_acquisition_term": round(mean(float(row["acquisition_term"]) for row in rows), 2),
        "mean_update_term": round(mean(float(row["update_term"]) for row in rows), 2),
    }


def layout_frequencies(rows: list[dict], field: str) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[field]] = counts.get(row[field], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def summarize(rows: list[dict]) -> dict:
    out: dict = {"budgets": list(BUDGETS), "arms": {}, "datasets": sorted({r["dataset"] for r in rows})}
    for dataset in out["datasets"]:
        ds_rows = [row for row in rows if row["dataset"] == dataset]
        out["arms"][dataset] = {}
        for arm in ARMS:
            for cap_mode in CAP_MODES:
                for factor in (PRIMARY, SECONDARY):
                    for suffix, sweep_ok in (
                        ("", lambda row: row["sweep"] == "main"),
                        ("/sweep", lambda row: row["sweep"] != "main"),
                    ):
                        subset = [
                            row
                            for row in ds_rows
                            if row["arm"] == arm
                            and row["cap_mode"] == cap_mode
                            and abs(float(row["budget_factor"]) - factor) < 1e-9
                            and sweep_ok(row)
                        ]
                        if not subset:
                            continue
                        key = f"{arm}/{cap_mode}/{factor:g}{suffix}"
                        entry = block(subset)
                        entry["joint_layout_frequencies"] = layout_frequencies(subset, "joint_layout")
                        entry["blind_layout_frequencies"] = layout_frequencies(subset, "blind_layout")
                        out["arms"][dataset][key] = entry
                        if dataset == "synthetic":
                            entry["by_family"] = {
                                family: block([r for r in subset if r["family"] == family])
                                for family in sorted({r["family"] for r in subset})
                            }
    return out


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("synthetic", "pilot", "summarize"), required=True)
    parser.add_argument("--families", default=",".join(benchmark.FAMILIES))
    parser.add_argument("--out-dir", type=Path, default=HERE)
    parser.add_argument("--pilot-sample", type=int, default=60)
    args = parser.parse_args()

    rows_path = args.out_dir / "matched_format_rows.csv"
    results_path = args.out_dir / "matched_format_results.json"
    protocol = oracle.load_protocol()
    weights = oracle.Weights.from_protocol(protocol)

    if args.stage == "summarize":
        rows = read_rows(rows_path)
        report = summarize(rows)
        report["rows"] = len(rows)
        report["source_csv_sha256_note"] = "see matched_format_results.json hashes in the report"
        existing = {}
        if results_path.exists():
            existing = json.loads(results_path.read_text())
        existing.update(report)
        results_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"rows": len(rows), "datasets": report["datasets"]}, indent=2))
        return

    written = 0
    if args.stage == "synthetic":
        families = tuple(item for item in args.families.split(",") if item)
        instances = [
            benchmark.build_instance(seed, family)
            for family in families
            for seed in range(200)
        ]
        sweep_instances = [
            instance
            for instance in benchmark.synthetic_workload(sweep=True, seeds_per_family=0)
            if instance.family in families
        ]
        for instance in instances + sweep_instances:
            batch = evaluate_instance_rows(instance, weights, "synthetic")
            append_rows(rows_path, batch)
            written += len(batch)
    else:
        qasper, qasper_audit = benchmark.qasper_instances(args.pilot_sample)
        hotpot, hotpot_audit = benchmark.hotpotqa_instances(args.pilot_sample)
        for instance, dataset in [(item, "qasper") for item in qasper] + [
            (item, "hotpotqa") for item in hotpot
        ]:
            batch = evaluate_instance_rows(instance, weights, dataset)
            append_rows(rows_path, batch)
            written += len(batch)
        payload = {"pilot_audit": {"qasper": qasper_audit, "hotpotqa": hotpot_audit}}
        existing = json.loads(results_path.read_text()) if results_path.exists() else {}
        existing.update(payload)
        results_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")

    print(json.dumps({"stage": args.stage, "rows_written": written}, indent=2))


if __name__ == "__main__":
    main()
