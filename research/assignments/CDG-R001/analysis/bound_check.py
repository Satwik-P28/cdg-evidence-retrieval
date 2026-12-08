#!/usr/bin/env python3
"""CDG-R001: validity, tightness and cost of a cheap bound on co-access benefit.

Read-only over the committed Phase 0.1 code.  The harness rebuilds seeded
synthetic instances from the committed generator, enumerates the committed 15
layouts under matched-format accounting (arm B), solves the exact acquisition
cost, and evaluates the three bounds frozen in ``derivation.md``:

``B0``  headroom envelope, ``H = (J_ind - J_joint) / J_ind``
``B1``  storage/update floor: ``C >= 0``
``B2``  LP-relaxation floor on the per-query covering cost

Pilot rows are **read from the committed CSV only** (no corpus is downloaded):
``S``/``U`` of co-access layouts are not in that artifact, so only ``B0`` is
reported there.

Usage::

    python3 analysis/bound_check.py --split dev
    python3 analysis/bound_check.py --split heldout --append
    python3 analysis/bound_check.py --split pilot --append
    python3 analysis/bound_check.py --split pilot --append --summarize
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

HERE = Path(__file__).resolve().parent
ASSIGN = HERE.parent
ROOT = ASSIGN.parents[2]
JE = ROOT / "experiments" / "joint-evidence"
for _extra in (ROOT, JE, ROOT / "experiments" / "round-33", ROOT / "experiments" / "round-34"):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

import benchmark  # noqa: E402
import candidate_layouts as cl  # noqa: E402
import oracle  # noqa: E402

BETAS = (2.0, 1.25)
COACCESS = "evidence_coaccess_group"
WEIGHTS = oracle.Weights(
    storage=float(oracle.load_protocol()["objective"]["weights"]["lambda_s"]),
    update=float(oracle.load_protocol()["objective"]["weights"]["lambda_u"]),
    token=float(oracle.load_protocol()["objective"]["weights"]["token_weight"]),
    read=float(oracle.load_protocol()["objective"]["weights"]["read_weight"]),
)
TOL = 1e-12

CSV_FIELDS = [
    "dataset",
    "split",
    "instance_id",
    "family",
    "budget_factor",
    "bound_source",
    "storage_min",
    "cap",
    "layouts_enumerated",
    "layouts_feasible",
    "coaccess_feasible",
    "J_independent",
    "J_conventional",
    "J_joint",
    "I_incremental_coaccess",
    "B0_headroom",
    "B1_storage_update",
    "B2_lp",
    "B_star",
    "valid_B1",
    "valid_B2",
    "beats_B0",
    "ratio_B2_over_I",
    "lp_gap_ratio",
    "coaccess_min_S",
    "coaccess_min_U",
    "conventional_layout",
    "joint_layout",
    "coaccess_selected",
    "t_enum_s",
    "t_exact_s",
    "t_B1_s",
    "t_B2_s",
    "repro_dJ_ind",
    "repro_dJ_conv",
    "repro_dJ_joint",
]


# --------------------------------------------------------------------------- #
# Bound machinery
# --------------------------------------------------------------------------- #


def lp_query_value(problem) -> float:
    """LP relaxation of one exact acquisition program (a valid lower bound)."""
    if not problem.required:
        return 0.0
    candidates = problem.candidates
    n = len(candidates)
    nf = len(problem.frame_cost)
    nv = n + nf
    cost = np.zeros(nv)
    for index, candidate in enumerate(candidates):
        cost[index] = problem.token_weight * candidate.token_cost
    for frame, frame_cost in enumerate(problem.frame_cost):
        cost[n + frame] = frame_cost

    ub_rows, ub_rhs = [], []
    for index, candidate in enumerate(candidates):
        for frame in candidate.frames:
            row = np.zeros(nv)
            row[index] = 1.0
            row[n + frame] = -1.0
            ub_rows.append(row)
            ub_rhs.append(0.0)
    # Coverage is an inequality: sum_{c covers j} x_c >= 1, written as
    # -sum x_c <= -1.  Equality would define a different, invalid program.
    for facet in sorted(problem.required):
        row = np.zeros(nv)
        for index, candidate in enumerate(candidates):
            if facet in candidate.covers:
                row[index] = -1.0
        ub_rows.append(row)
        ub_rhs.append(-1.0)

    result = linprog(
        cost,
        A_ub=np.array(ub_rows) if ub_rows else None,
        b_ub=np.array(ub_rhs) if ub_rhs else None,
        bounds=(0.0, 1.0),
        method="highs",
    )
    if not result.success:
        raise RuntimeError(f"LP failed: {result.message}")
    return float(result.fun)


def lp_acquisition_cost(instance, layout) -> float:
    total = 0.0
    for query in instance.queries:
        problem, _ids = oracle.selection_problem(instance, layout, query.required, WEIGHTS)
        if not oracle._problem_is_feasible(problem):
            return float("inf")
        total += lp_query_value(problem)
    return total


def matched_layouts(instance) -> dict[str, cl.Layout]:
    """Arm B: every layout charged its CDGLK1 serialised length."""
    return {
        name: dataclasses.replace(layout, storage_bytes=layout.storage_serialized_bytes)
        for name, layout in cl.enumerate_layouts(instance).items()
    }


def exact_totals(instance, layouts) -> dict[str, dict]:
    totals: dict[str, dict] = {}
    for name, layout in layouts.items():
        results, query_cost = oracle.layout_workload(instance, layout, WEIGHTS)
        totals[name] = {
            "J": oracle.objective(instance, layout, query_cost, WEIGHTS),
            "C": query_cost,
            "S": layout.storage_bytes,
            "U": layout.update_bytes,
            "family": layout.family,
        }
    return totals


# --------------------------------------------------------------------------- #
# One instance
# --------------------------------------------------------------------------- #


def evaluate_instance(instance, committed_index: dict) -> list[dict]:
    t_enum = time.perf_counter()
    layouts = matched_layouts(instance)
    t_enum = time.perf_counter() - t_enum

    t_exact = time.perf_counter()
    totals = exact_totals(instance, layouts)
    t_exact = time.perf_counter() - t_exact

    conventional = {name: value for name, value in totals.items() if value["family"] != COACCESS}
    coaccess = {name: value for name, value in totals.items() if value["family"] == COACCESS}
    storage_min = min(value["S"] for value in conventional.values())
    blind = oracle.blind_layout_choice({name: layouts[name] for name in conventional}, WEIGHTS)

    t_lp = time.perf_counter()
    lp_cost = {name: lp_acquisition_cost(instance, layouts[name]) for name in coaccess}
    t_lp_total = time.perf_counter() - t_lp

    rows: list[dict] = []
    for beta in BETAS:
        cap = beta * storage_min
        feasible = {name for name, value in totals.items() if value["S"] <= cap + 1e-9}
        blind_feasible = [blind[rule] for rule in ("storage_min", "storage_plus_update") if blind[rule] in feasible]
        blind_name = min(blind_feasible, key=lambda name: (totals[name]["J"], name))
        conv_feasible = [name for name in feasible if totals[name]["family"] != COACCESS]
        conv_name = min(conv_feasible, key=lambda name: (totals[name]["J"], name))
        joint_name = min(feasible, key=lambda name: (totals[name]["J"], name))
        co_feasible = [name for name in feasible if totals[name]["family"] == COACCESS]

        j_ind = totals[blind_name]["J"]
        j_conv = totals[conv_name]["J"]
        j_joint = totals[joint_name]["J"]
        if j_ind <= 0:
            continue
        incremental = (j_conv - j_joint) / j_ind
        headroom = (j_ind - j_joint) / j_ind

        t_b1 = time.perf_counter()
        b1 = max(
            [0.0]
            + [
                (j_conv - WEIGHTS.storage * totals[name]["S"] - WEIGHTS.update * totals[name]["U"]) / j_ind
                for name in co_feasible
            ]
        )
        t_b1 = time.perf_counter() - t_b1

        t_b2 = time.perf_counter()
        b2 = max(
            [0.0]
            + [
                (
                    j_conv
                    - WEIGHTS.storage * totals[name]["S"]
                    - WEIGHTS.update * totals[name]["U"]
                    - lp_cost[name]
                )
                / j_ind
                for name in co_feasible
            ]
        )
        t_b2 = time.perf_counter() - t_b2

        b2_name = min(co_feasible, key=lambda name: (totals[name]["J"] - lp_cost[name], name)) if co_feasible else None
        gap = float("nan")
        if b2_name is not None and lp_cost[b2_name] > 1e-9:
            gap = totals[b2_name]["C"] / lp_cost[b2_name]

        repro = committed_index.get((instance.instance_id, round(beta, 4)))
        repro_d = {"repro_dJ_ind": "", "repro_dJ_conv": "", "repro_dJ_joint": ""}
        if repro is not None:
            repro_d = {
                "repro_dJ_ind": f"{j_ind - float(repro['J_blind']):.9f}",
                "repro_dJ_conv": f"{j_conv - float(repro['J_conventional']):.9f}",
                "repro_dJ_joint": f"{j_joint - float(repro['J_joint']):.9f}",
            }

        rows.append(
            {
                "dataset": "synthetic",
                "split": "",
                "instance_id": instance.instance_id,
                "family": instance.family,
                "budget_factor": f"{beta:g}",
                "bound_source": "recomputed",
                "storage_min": storage_min,
                "cap": f"{cap:.3f}",
                "layouts_enumerated": len(totals),
                "layouts_feasible": len(feasible),
                "coaccess_feasible": len(co_feasible),
                "J_independent": f"{j_ind:.6f}",
                "J_conventional": f"{j_conv:.6f}",
                "J_joint": f"{j_joint:.6f}",
                "I_incremental_coaccess": f"{incremental:.12f}",
                "B0_headroom": f"{headroom:.12f}",
                "B1_storage_update": f"{b1:.12f}",
                "B2_lp": f"{b2:.12f}",
                "B_star": f"{min(headroom, b2):.12f}",
                "valid_B1": int(b1 >= incremental - TOL),
                "valid_B2": int(b2 >= incremental - TOL),
                "beats_B0": int(min(headroom, b2) < headroom - 1e-15),
                "ratio_B2_over_I": f"{b2 / incremental:.6f}" if incremental > TOL else "",
                "lp_gap_ratio": f"{gap:.9f}" if gap == gap else "",
                "coaccess_min_S": min((totals[name]["S"] for name in co_feasible), default=""),
                "coaccess_min_U": f"{min((totals[name]['U'] for name in co_feasible), default=float('nan')):.3f}",
                "conventional_layout": conv_name,
                "joint_layout": joint_name,
                "coaccess_selected": int(totals[joint_name]["family"] == COACCESS),
                "t_enum_s": f"{t_enum:.6f}",
                "t_exact_s": f"{t_exact:.6f}",
                "t_B1_s": f"{t_b1:.6f}",
                "t_B2_s": f"{t_b2 + t_lp_total:.6f}",
                **repro_d,
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #


def committed_rows() -> dict[tuple[str, float], dict]:
    """Committed arm B, relative cap, keyed by (instance_id, budget factor)."""
    path = JE / "matched_format_rows.csv"
    index: dict[tuple[str, float], dict] = {}
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["arm"] != "B" or row["cap_mode"] != "relative" or row["dataset"] != "synthetic":
                continue
            index[(row["instance_id"], round(float(row["budget_factor"]), 4))] = row
    return index


def pilot_rows() -> list[dict]:
    """Committed pilot rows, restated.  No new computation, no corpus download."""
    out: list[dict] = []
    path = JE / "matched_format_rows.csv"
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["arm"] != "B" or row["cap_mode"] != "relative":
                continue
            if row["dataset"] not in ("qasper", "hotpotqa"):
                continue
            if abs(float(row["budget_factor"]) - 2.0) > 1e-9:
                continue
            incremental = float(row["incremental_coaccess"])
            headroom = float(row["H"])
            out.append(
                {
                    "dataset": row["dataset"],
                    "split": "heldout_pilot",
                    "instance_id": row["instance_id"],
                    "family": row["family"],
                    "budget_factor": "2",
                    "bound_source": "committed_csv",
                    "storage_min": row["storage_min"],
                    "cap": row["cap"],
                    "layouts_enumerated": row["layouts_enumerated"],
                    "layouts_feasible": row["layouts_feasible"],
                    "coaccess_feasible": "",
                    "J_independent": row["J_blind"],
                    "J_conventional": row["J_conventional"],
                    "J_joint": row["J_joint"],
                    "I_incremental_coaccess": f"{incremental:.12f}",
                    "B0_headroom": f"{headroom:.12f}",
                    "B1_storage_update": "",
                    "B2_lp": "",
                    "B_star": f"{headroom:.12f}",
                    "valid_B1": "",
                    "valid_B2": "",
                    "beats_B0": 0,
                    "ratio_B2_over_I": "",
                    "lp_gap_ratio": "",
                    "coaccess_min_S": "",
                    "coaccess_min_U": "",
                    "conventional_layout": row["conventional_layout"],
                    "joint_layout": row["joint_layout"],
                    "coaccess_selected": int(row["joint_layout"].startswith("coaccess")),
                    "t_enum_s": "",
                    "t_exact_s": "",
                    "t_B1_s": "",
                    "t_B2_s": "",
                    "repro_dJ_ind": "",
                    "repro_dJ_conv": "",
                    "repro_dJ_joint": "",
                }
            )
    return out


def write_rows(path: Path, rows: list[dict], append: bool) -> None:
    mode = "a" if append and path.exists() else "w"
    with path.open(mode, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="raise")
        if mode == "w":
            writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


# --------------------------------------------------------------------------- #
# Summary
# --------------------------------------------------------------------------- #


def _stats(values):
    values = [v for v in values if v == v]
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


def summarize(rows: list[dict]) -> dict:
    out: dict = {"splits": {}, "estimator": "mean-of-instance-ratios (per protocol.md)"}
    keys = {}
    for row in rows:
        if row.get("split") == "heldout_pilot":
            keys.setdefault((row["dataset"], "heldout_pilot"), []).append(row)
        elif row.get("bound_source") == "recomputed":
            keys.setdefault(("synthetic", "unset"), []).append(row)
    # split membership is assigned by the caller via the ``--split`` label
    grouped: dict[tuple[str, str, str], list[dict]] = {}
    for row in rows:
        label = row.get("split") or "dev"
        grouped.setdefault((row["dataset"], label, row["budget_factor"]), []).append(row)

    for (dataset, split, beta), subset in sorted(grouped.items()):
        numeric = {
            field: _stats([float(r[field]) for r in subset if r[field] not in ("", None)])
            for field in (
                "I_incremental_coaccess",
                "B0_headroom",
                "B1_storage_update",
                "B2_lp",
                "B_star",
                "ratio_B2_over_I",
                "lp_gap_ratio",
                "t_enum_s",
                "t_exact_s",
                "t_B1_s",
                "t_B2_s",
            )
        }
        recomputed = [r for r in subset if r["bound_source"] == "recomputed"]
        entry = {
            "rows": len(subset),
            "recomputed_rows": len(recomputed),
            "metrics": numeric,
            "validity_violations_B1": sum(1 for r in recomputed if r["valid_B1"] == "0"),
            "validity_violations_B2": sum(1 for r in recomputed if r["valid_B2"] == "0"),
            "share_B_star_beats_B0": (
                sum(int(r["beats_B0"]) for r in recomputed) / len(recomputed) if recomputed else None
            ),
            "instances_with_nonzero_I": sum(1 for r in subset if float(r["I_incremental_coaccess"]) > TOL),
            "instances_with_nonzero_I_and_LP": [
                r["instance_id"] for r in recomputed if float(r["I_incremental_coaccess"]) > TOL
            ],
            "coaccess_selected": sum(int(r["coaccess_selected"]) for r in subset),
            "rows_with_B0_zero": sum(1 for r in subset if float(r["B0_headroom"]) <= 1e-12),
            "rows_with_B_star_zero": sum(1 for r in subset if float(r["B_star"]) <= 1e-12),
            "share_beats_B0_where_B0_positive": (
                sum(int(r["beats_B0"]) for r in recomputed if float(r["B0_headroom"]) > 1e-12)
                / max(1, sum(1 for r in recomputed if float(r["B0_headroom"]) > 1e-12))
            ),
            "nonzero_I_ratio_B2_over_I": [
                float(r["ratio_B2_over_I"])
                for r in recomputed
                if r["ratio_B2_over_I"] not in ("", None)
            ],
            "max_abs_repro_diff": max(
                [
                    abs(float(r[f]))
                    for r in recomputed
                    for f in ("repro_dJ_ind", "repro_dJ_conv", "repro_dJ_joint")
                    if r[f] != ""
                ],
                default=None,
            ),
            "expensive_side_share": None,
        }
        if recomputed:
            # Timings are per instance, not per budget row: use one row per
            # instance so the enumeration and exact solve are not double counted.
            timing_rows = [r for r in recomputed if r["budget_factor"] == "2"] or recomputed
            t_bound = [float(r["t_B2_s"]) + float(r["t_enum_s"]) for r in timing_rows]
            t_exact = [float(r["t_exact_s"]) + float(r["t_enum_s"]) for r in timing_rows]
            entry["cost_sums_s"] = {
                "bound_B2_with_enumeration": sum(t_bound),
                "exact_with_enumeration": sum(t_exact),
                "bound_over_exact": sum(t_bound) / sum(t_exact) if sum(t_exact) else None,
                "enumeration_only": sum(float(r["t_enum_s"]) for r in timing_rows),
                "exact_only": sum(float(r["t_exact_s"]) for r in timing_rows),
                "timing_rows": len(timing_rows),
            }
        out["splits"][f"{dataset}|{split}|{beta}"] = entry
    return out


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "heldout", "pilot"), required=True)
    parser.add_argument("--out", type=Path, default=ASSIGN / "results.csv")
    parser.add_argument("--append", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--summarize", action="store_true")
    parser.add_argument("--summary-out", type=Path, default=HERE / "summary.json")
    args = parser.parse_args()

    if args.summarize:
        summary = summarize(read_rows(args.out))
        args.summary_out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
        print(json.dumps({k: v["rows"] for k, v in summary["splits"].items()}, indent=2))
        return

    if args.split == "pilot":
        rows = pilot_rows()
        write_rows(args.out, rows, args.append)
        print(json.dumps({"split": "pilot", "rows_written": len(rows)}, indent=2))
        return

    committed = committed_rows()
    seeds = range(0, 100) if args.split == "dev" else range(100, 200)
    windows = list(seeds)
    if args.limit:
        windows = windows[: args.limit]

    started = time.perf_counter()
    written = 0
    for family in benchmark.FAMILIES:
        for seed in windows:
            instance = benchmark.build_instance(seed, family)
            batch = evaluate_instance(instance, committed)
            for row in batch:
                row["split"] = args.split
            write_rows(args.out, batch, args.append or written > 0)
            written += len(batch)
    elapsed = time.perf_counter() - started
    print(
        json.dumps(
            {"split": args.split, "rows_written": written, "cpu_seconds": round(elapsed, 2)},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
