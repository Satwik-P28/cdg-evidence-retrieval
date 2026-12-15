#!/usr/bin/env python3
"""CDG-ROUTE-001 analysis: the regret of each route on the published cells.

No timing happens here.  The two inputs are:

* ``research/cdg-cost-002/results/cost-r*.json`` — 540 published cells, each with
  its measured cold and resident medians, its byte selectivity, its fetched-block
  count and its token ids.  Read, never regenerated.
* ``research/cdg-route-001/results/decision-cost.json`` — the pilot's measured
  cost of deciding, per (class, document, level, profile, cache state).

Every comparator is scored on every decision unit (540 cells x 2 cache states)
with the regret whose definition is frozen in ``PROTOCOL.md`` §3.1, with the
charging rules of §4.3 and the amendment's correction to one charge.  Fits are
leave-one-class-out, so every unit is decided by a model that never saw its
frame size.  That makes the evaluation exploratory: it is scored against the same
published measurements its coefficients were fitted on.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COST = ROOT / "research" / "cdg-cost-002"
STATES = ("cold", "resident")
PROFILES = ("warm", "dropped")
CLASS_ORDER = ("S1", "S2", "S3", "S4", "S5")
PUBLISHED_FILES = tuple(
    COST / "results" / f"cost-r{round_id}-{profile}.json"
    for round_id in (1, 2, 3)
    for profile in PROFILES
)
EXPECTED_CELLS = 540


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_frozen() -> dict:
    frozen = json.loads((HERE / "FROZEN.json").read_text(encoding="utf-8"))
    out = {}
    for relative, expected in frozen["frozen_files"].items():
        actual = sha256_file(ROOT / relative)
        out[relative] = {"expected": expected, "actual": actual, "ok": actual == expected}
    if not all(item["ok"] for item in out.values()):
        raise SystemExit("frozen file changed: " + json.dumps(out, indent=2))
    return out


# ------------------------------------------------------------------ loading


def load_published() -> list[dict]:
    cells = []
    for path in PUBLISHED_FILES:
        data = json.loads(path.read_text(encoding="utf-8"))
        for class_name in CLASS_ORDER:
            block = data["classes"][class_name]
            for cell in block["cells"]:
                token_ids = [int(item) for item in cell["token_ids"]]
                decomposition = cell["decomposition"]
                cells.append(
                    {
                        "class": class_name,
                        "level": cell["level"],
                        "document_id": cell["document_id"],
                        "round": cell["round"],
                        "profile": data["profile"],
                        "frame_bytes": decomposition["frame_bytes"],
                        "sidecar_bytes": decomposition["sidecar_bytes"],
                        "k": len(token_ids),
                        "mean_id": (sum(token_ids) / len(token_ids)) if token_ids else 0.0,
                        "theta": cell["theta_bytes"],
                        "blocks": cell["blocks_fetched"],
                        "equivalent": cell["equivalent"],
                        "cost": {
                            "cold": [cell["t_full_us_median"], cell["t_partial_us_median"]],
                            "resident": [
                                cell["warm_full_us_median"],
                                cell["warm_partial_us_median"],
                            ],
                        },
                    }
                )
    if len(cells) != EXPECTED_CELLS:
        raise SystemExit(f"expected {EXPECTED_CELLS} published cells, found {len(cells)}")
    missing = [cell for cell in cells if not cell["equivalent"]]
    if missing:
        raise SystemExit(f"{len(missing)} published cells are not equivalent")
    for cell in cells:
        for state in STATES:
            if any(value is None for value in cell["cost"][state]):
                raise SystemExit(f"cell without a {state} median: {cell}")
    return cells


def load_decisions() -> dict:
    pilot = json.loads((HERE / "results" / "decision-cost.json").read_text(encoding="utf-8"))
    if not pilot["controls"]["ok"]:
        raise SystemExit("pilot controls failed: routing numbers are blocked")
    table = {}
    for unit in pilot["units"]:
        for state in STATES:
            measured = unit[state]
            table[
                (unit["class"], unit["document_id"], unit["level"], unit["profile"], state)
            ] = {
                "index_resident": bool(measured["index_resident"]),
                "cheap": measured["cheap_us"],
                "tokens": measured["cheap_parts_us"]["tokens"],
                "metadata": measured["cheap_parts_us"]["metadata"],
                "cache_state": measured["cheap_parts_us"]["cache_state"],
                "entries": measured["entries_us"],
                "traverse": measured["traverse_us"],
            }
    return table


def build_units(cells: list[dict], decisions: dict) -> list[dict]:
    units = []
    for cell in cells:
        for state in STATES:
            key = (cell["class"], cell["document_id"], cell["level"], cell["profile"], state)
            if key not in decisions:
                raise SystemExit(f"no measured decision cost for {key}")
            cost_full, cost_partial = cell["cost"][state]
            units.append(
                {
                    "class": cell["class"],
                    "level": cell["level"],
                    "document_id": cell["document_id"],
                    "round": cell["round"],
                    "profile": cell["profile"],
                    "state": state,
                    "F": cell["frame_bytes"],
                    "S": cell["sidecar_bytes"],
                    "k": cell["k"],
                    "mean_id": cell["mean_id"],
                    "theta": cell["theta"],
                    "e": cell["blocks"],
                    "cost_full": cost_full,
                    "cost_partial": cost_partial,
                    "ideal": min(cost_full, cost_partial),
                    "cheap": decisions[key]["cheap"],
                    "d_tokens": decisions[key]["tokens"],
                    "d_entries": decisions[key]["entries"],
                    "d_cache_state": decisions[key]["cache_state"],
                    "index_resident": decisions[key]["index_resident"],
                }
            )
    return units


# -------------------------------------------------------------- least squares


def ols(rows: list[list[float]], target: list[float]) -> list[float]:
    """Ordinary least squares by normal equations with a tiny ridge term."""
    width = len(rows[0])
    matrix = [[0.0] * (width + 1) for _ in range(width)]
    for row, value in zip(rows, target):
        for i in range(width):
            for j in range(width):
                matrix[i][j] += row[i] * row[j]
        for i in range(width):
            matrix[i][width] += row[i] * value
    for i in range(width):
        matrix[i][i] += 1e-9
    for column in range(width):
        pivot = max(range(column, width), key=lambda r: abs(matrix[r][column]))
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        if abs(matrix[column][column]) < 1e-12:
            continue
        scale = matrix[column][column]
        for j in range(column, width + 1):
            matrix[column][j] /= scale
        for row in range(width):
            if row == column:
                continue
            factor = matrix[row][column]
            if factor == 0.0:
                continue
            for j in range(column, width + 1):
                matrix[row][j] -= factor * matrix[column][j]
    return [matrix[i][width] for i in range(width)]


def dot(coefs: list[float], row: list[float]) -> float:
    return sum(c * value for c, value in zip(coefs, row))


# ------------------------------------------------------------------- scoring


def charge_for(unit: dict, kind: str, choice_partial: bool) -> tuple[float, float]:
    """Decision charge under rule A (primary) and rule B (always charged)."""
    if kind == "none":
        return 0.0, 0.0
    if kind == "tokens":
        return unit["d_tokens"], unit["d_tokens"]
    if kind == "cheap":
        return unit["cheap"], unit["cheap"]
    if kind == "entries":
        return (0.0 if choice_partial else unit["d_entries"]), unit["d_entries"]
    raise ValueError(kind)


# --------------------------------------------------------------------- fits


def fit_threshold(units: list[dict], feature: str, charge: str) -> float:
    values = sorted({unit[feature] for unit in units})
    candidates = [values[0] - 1e-9]
    candidates += [(a + b) / 2 for a, b in zip(values, values[1:])]
    candidates.append(values[-1] + 1e-9)
    best_value = None
    best_total = None
    for threshold in candidates:
        total = 0.0
        for unit in units:
            choice = unit[feature] <= threshold
            chosen = unit["cost_partial"] if choice else unit["cost_full"]
            total += charge_for(unit, charge, choice)[0] + chosen - unit["ideal"]
        if best_total is None or total < best_total:
            best_total = total
            best_value = threshold
    return best_value


def fit_conventional(train: list[dict]) -> dict:
    rows_full = [[1.0, unit["F"]] for unit in train]
    rows_partial = [[1.0, unit["F"], float(unit["k"]), float(unit["e"])] for unit in train]
    return {
        "coef_full": ols(rows_full, [unit["cost_full"] for unit in train]),
        "coef_partial": ols(rows_partial, [unit["cost_partial"] for unit in train]),
    }


def fit_cheap(train: list[dict]) -> dict:
    rows_full = [[1.0, math.log(unit["F"])] for unit in train]
    rows_partial = [
        [1.0, math.log(unit["F"]), math.log(1 + unit["k"]), unit["mean_id"] / 1000.0]
        for unit in train
    ]
    return {
        "coef_full": ols(rows_full, [math.log(unit["cost_full"]) for unit in train]),
        "coef_partial": ols(
            rows_partial, [math.log(unit["cost_partial"]) for unit in train]
        ),
    }


def decide_conventional(model: dict, unit: dict) -> bool:
    full = dot(model["coef_full"], [1.0, unit["F"]])
    partial = dot(
        model["coef_partial"], [1.0, unit["F"], float(unit["k"]), float(unit["e"])]
    )
    return partial < full


def decide_cheap(model: dict, unit: dict) -> bool:
    full = dot(model["coef_full"], [1.0, math.log(unit["F"])])
    partial = dot(
        model["coef_partial"],
        [1.0, math.log(unit["F"]), math.log(1 + unit["k"]), unit["mean_id"] / 1000.0],
    )
    return partial < full


def make_chooser(kind: str, fitted: dict):
    def chooser(unit: dict):
        if kind == "always_full":
            return False, 0.0, 0.0
        if kind == "always_partial":
            return True, 0.0, 0.0
        if kind == "oracle":
            return unit["cost_partial"] <= unit["cost_full"], 0.0, 0.0
        if kind == "selectivity_only":
            choice = unit["theta"] <= fitted["theta_star"]
            return (choice,) + charge_for(unit, "entries", choice)
        if kind == "token_count_only":
            choice = unit["k"] <= fitted["k_star"]
            return (choice,) + charge_for(unit, "tokens", choice)
        if kind == "conventional_cost_model":
            choice = decide_conventional(fitted["conventional"], unit)
            return (choice,) + charge_for(unit, "entries", choice)
        if kind == "cdg_cheap_route":
            choice = decide_cheap(fitted["cheap"], unit)
            return (choice,) + charge_for(unit, "cheap", choice)
        raise ValueError(kind)

    return chooser


COMPARATORS = (
    "always_full",
    "always_partial",
    "selectivity_only",
    "token_count_only",
    "conventional_cost_model",
    "cdg_cheap_route",
    "oracle",
)
ROUTERS = (
    "selectivity_only",
    "token_count_only",
    "conventional_cost_model",
    "cdg_cheap_route",
)
SIMPLE = ("always_full", "always_partial", "token_count_only")


def evaluate(units: list[dict], fold_classes=CLASS_ORDER) -> dict:
    """Leave-one-class-out over the given classes; every unit decided once."""
    decisions = {name: [] for name in COMPARATORS}
    folds = []
    for held_out in fold_classes:
        train = [unit for unit in units if unit["class"] != held_out]
        test = [unit for unit in units if unit["class"] == held_out]
        for profile in PROFILES:
            for state in STATES:
                train_bucket = [
                    unit for unit in train if unit["profile"] == profile and unit["state"] == state
                ]
                test_bucket = [
                    unit for unit in test if unit["profile"] == profile and unit["state"] == state
                ]
                fitted = {
                    "theta_star": fit_threshold(train_bucket, "theta", "entries"),
                    "k_star": fit_threshold(train_bucket, "k", "tokens"),
                    "conventional": fit_conventional(train_bucket),
                    "cheap": fit_cheap(train_bucket),
                }
                folds.append(
                    {
                        "held_out": held_out,
                        "profile": profile,
                        "state": state,
                        "theta_star": round(fitted["theta_star"], 4),
                        "k_star": round(fitted["k_star"], 2),
                        "conventional_coef_full": fitted["conventional"]["coef_full"],
                        "conventional_coef_partial": fitted["conventional"]["coef_partial"],
                        "cheap_coef_full": fitted["cheap"]["coef_full"],
                        "cheap_coef_partial": fitted["cheap"]["coef_partial"],
                    }
                )
                for name in COMPARATORS:
                    chooser = make_chooser(name, fitted)
                    for unit in test_bucket:
                        decisions[name].append((unit, chooser(unit)))

    results = {}
    for profile in PROFILES:
        block = {}
        for name in COMPARATORS:
            selected = [
                (unit, outcome)
                for unit, outcome in decisions[name]
                if unit["profile"] == profile
            ]
            block[name] = score_selected(selected)
        results[profile] = block
    return {"by_profile": results, "folds": folds, "decisions": decisions}


def score_selected(selected: list[tuple[dict, tuple]]) -> dict:
    total_a = 0.0
    total_b = 0.0
    regrets = []
    wrong = 0
    charge_total = 0.0
    for unit, (choice_partial, charge_a, charge_b) in selected:
        chosen = unit["cost_partial"] if choice_partial else unit["cost_full"]
        gross = chosen - unit["ideal"]
        total_a += charge_a + gross
        total_b += charge_b + gross
        regrets.append(charge_a + gross)
        charge_total += charge_a
        if choice_partial != (unit["cost_partial"] <= unit["cost_full"]):
            wrong += 1
    return {
        "units": len(selected),
        "regret_total_us_ruleA": round(total_a, 3),
        "regret_total_us_ruleB": round(total_b, 3),
        "regret_mean_us_ruleA": round(total_a / len(selected), 3),
        "regret_median_us_ruleA": round(statistics.median(regrets), 3),
        "regret_max_us_ruleA": round(max(regrets), 3),
        "decision_cost_total_us_ruleA": round(charge_total, 3),
        "wrong_choices": wrong,
        "accuracy": round(1 - wrong / len(selected), 4),
    }


def per_class(results: dict, decisions: dict, name: str) -> dict:
    out = {}
    for class_name in CLASS_ORDER:
        selected = [
            (unit, outcome)
            for unit, outcome in decisions[name]
            if unit["class"] == class_name
        ]
        out[class_name] = score_selected(selected)
    return out


def main() -> int:
    started = time.time()
    frozen = check_frozen()
    cells = load_published()
    decisions_table = load_decisions()
    units = build_units(cells, decisions_table)
    evaluation = evaluate(units)
    decisions = evaluation["decisions"]
    by_profile = evaluation["by_profile"]

    primary = {}
    for profile in PROFILES:
        block = by_profile[profile]
        gap_full = block["always_full"]["regret_total_us_ruleA"]
        # The oracle's own total regret is 0; the gap above it is what routing
        # can recover at best. always_full leaves the whole negative side.
        recovery = {}
        for name in COMPARATORS:
            regret = block[name]["regret_total_us_ruleA"]
            recovery[name] = {
                "regret_total_us_ruleA": regret,
                "regret_vs_oracle_us": regret,
                "share_of_always_full_gap_recovered": (
                    round(1 - regret / gap_full, 4) if gap_full > 0 else 0.0
                ),
            }
        best_router = min(ROUTERS, key=lambda name: block[name]["regret_total_us_ruleA"])
        baseline_name = min(SIMPLE, key=lambda name: block[name]["regret_total_us_ruleA"])
        router = block["cdg_cheap_route"]
        baseline = block[baseline_name]

        e1 = block[best_router]["regret_total_us_ruleA"] >= gap_full
        relative = baseline["regret_total_us_ruleA"] <= 1.10 * router["regret_total_us_ruleA"]
        # The gap is the baseline's regret minus the route's: how much better the
        # route is than the baseline.  Corrected at review rv182; this line was
        # written the other way round, which inverted the sign of the test.
        absolute_gap = baseline["regret_total_us_ruleA"] - router["regret_total_us_ruleA"]
        not_earned = absolute_gap < router["decision_cost_total_us_ruleA"]
        primary[profile] = {
            "always_full_regret_us": gap_full,
            "best_router": best_router,
            "best_router_regret_us": block[best_router]["regret_total_us_ruleA"],
            "best_simple_baseline": baseline_name,
            "best_simple_baseline_regret_us": baseline["regret_total_us_ruleA"],
            "cheap_route_regret_us": router["regret_total_us_ruleA"],
            "cheap_route_decision_cost_us": router["decision_cost_total_us_ruleA"],
            "cheap_route_advantage_over_baseline_us": round(absolute_gap, 3),
            "E1_decision_overhead_eats_benefit": e1,
            "E2_baseline_matches_within_10pc": relative,
            "E2_baseline_advantage_smaller_than_router_cost": not_earned,
            "E2_baseline_matches": bool(relative or not_earned),
            "components": recovery,
        }

    # The route's regression inputs are F, k and mean_id, but it fits 20 models
    # (5 folds x 2 profiles x 2 cache states) and selects one of them from the
    # cache state.  So the whole cheap decision, state read included, is its
    # charge: the charged accounting is primary (Amendment 4) and the label comes
    # from it.  The state read is measured per cache state: 0.29 us cold and
    # 0.31 us resident.  Those two medians belong to the cold and resident states,
    # not to the warm and dropped page-cache profiles; the profile figures are
    # sums over 540 units (170.52 us warm, 172.74 us dropped).  The block below
    # computes the minimal charge of Amendment 3, which leaves the state read out;
    # it is kept beside the charged accounting as a counterfactual only and is not
    # the verdict.
    def grid_for(total: float, gross: float, baseline_total: float) -> dict:
        rows = []
        for factor in (0.90, 0.95, 1.00, 1.05, 1.10, 1.25, 1.50, 1.75):
            scaled = total * factor
            router_total = scaled + gross
            relative_clause = baseline_total <= 1.10 * router_total
            absolute_clause = (baseline_total - router_total) < scaled
            rows.append(
                {
                    "factor": factor,
                    "router_regret_us": round(router_total, 3),
                    "E2_relative": relative_clause,
                    "E2_absolute": absolute_clause,
                    "E2_fires": bool(relative_clause or absolute_clause),
                }
            )
        return {
            "break_even_factor_absolute_clause": round(
                (baseline_total - gross) / (2 * total), 4
            ),
            "break_even_factor_relative_clause": round(
                (baseline_total / 1.10 - gross) / total, 4
            ),
            "grid": rows,
        }

    # The best trivial choice in each cache state, for the comparison the review
    # asked to keep: cold is won by always_partial, resident by always_full.
    state_trivial = {}
    for state in STATES:
        best_name = "always_partial" if state == "cold" else "always_full"
        state_trivial[state] = {
            "comparator": best_name,
            "regret_total_us_ruleA": score_selected(
                [item for item in decisions[best_name] if item[0]["state"] == state]
            )["regret_total_us_ruleA"],
        }

    minimal = {}
    reconciliation = {}
    sensitivity = {}
    for profile in PROFILES:
        selected = [
            (unit, outcome)
            for unit, outcome in decisions["cdg_cheap_route"]
            if unit["profile"] == profile
        ]
        charges = [outcome[1] for _, outcome in selected]
        total = sum(charges)
        cache_total = sum(unit["d_cache_state"] for unit, _ in selected)
        minimal_total = total - cache_total
        gross = sum(
            (unit["cost_partial"] if outcome[0] else unit["cost_full"]) - unit["ideal"]
            for unit, outcome in selected
        )
        large = sum(
            charge for (unit, _), charge in zip(selected, charges) if unit["k"] >= 100
        )
        baseline_total = primary[profile]["best_simple_baseline_regret_us"]
        savings = baseline_total - gross

        router_min = minimal_total + gross
        advantage_min = baseline_total - router_min
        relative_min = baseline_total <= 1.10 * router_min
        absolute_min = advantage_min < minimal_total
        minimal[profile] = {
            "units": len(charges),
            "gross_regret_us": round(gross, 3),
            "decision_cost_at_charged_charge_us": round(total, 3),
            "cache_membership_charge_us": round(cache_total, 3),
            "decision_cost_minimal_us": round(minimal_total, 3),
            "route_regret_at_minimal_charge_us": round(router_min, 3),
            "advantage_over_baseline_at_minimal_charge_us": round(advantage_min, 3),
            "E2_relative_at_minimal_charge": relative_min,
            "E2_absolute_at_minimal_charge": absolute_min,
            "E2_baseline_matches_at_minimal_charge": bool(relative_min or absolute_min),
        }
        min_charges = [charge - unit["d_cache_state"] for (unit, _), charge in zip(selected, charges)]
        large_min = sum(
            charge
            for (unit, _), charge in zip(selected, min_charges)
            if unit["k"] >= 100
        )
        reconciliation[profile] = {
            "units": len(charges),
            "total_us": round(total, 3),
            "mean_us": round(total / len(charges), 3),
            "median_us": round(statistics.median(charges), 3),
            "minimal_total_us": round(minimal_total, 3),
            "minimal_mean_us": round(minimal_total / len(charges), 3),
            "minimal_median_us": round(statistics.median(min_charges), 3),
            "minimal_min_us": round(min(min_charges), 3),
            "minimal_max_us": round(max(min_charges), 3),
            "minimal_share_of_total_from_units_with_k_ge_100": round(
                large_min / minimal_total, 4
            ),
            "minimal_decision_share_of_gross_savings": round(minimal_total / savings, 4),
            "minimal_decision_share_of_final_regret": round(
                minimal_total / (minimal_total + gross), 4
            ),
            "min_us": round(min(charges), 3),
            "max_us": round(max(charges), 3),
            "total_if_every_unit_cost_the_median_us": round(
                statistics.median(charges) * len(charges), 3
            ),
            "share_of_total_from_units_with_k_ge_100": round(large / total, 4),
            "gross_regret_us": round(gross, 3),
            "gross_savings_against_baseline_us": round(savings, 3),
            "decision_share_of_gross_savings": round(total / savings, 4),
            "decision_share_of_final_regret": round(total / (total + gross), 4),
        }
        sensitivity[profile] = {
            "at_minimal_charge": grid_for(minimal_total, gross, baseline_total),
            "at_charged_charge": grid_for(total, gross, baseline_total),
        }

    # Per cache state, pooled over both profiles, as the review asked to keep:
    # cold is won by always_partial and resident by always_full.
    by_state_at_minimal_charge = {}
    for state in STATES:
        state_rows = [
            (u, o) for u, o in decisions["cdg_cheap_route"] if u["state"] == state
        ]
        state_charged = sum(o[1] for _, o in state_rows)
        state_cache = sum(u["d_cache_state"] for u, _ in state_rows)
        state_gross = sum(
            (u["cost_partial"] if o[0] else u["cost_full"]) - u["ideal"]
            for u, o in state_rows
        )
        state_min = state_charged - state_cache + state_gross
        trivial = state_trivial[state]["regret_total_us_ruleA"]
        by_state_at_minimal_charge[state] = {
            "units": len(state_rows),
            "route_charge_at_minimal_charge_us": round(state_charged - state_cache, 3),
            "route_gross_regret_us": round(state_gross, 3),
            "route_regret_at_minimal_charge_us": round(state_min, 3),
            "cache_membership_charge_us": round(state_cache, 3),
            "best_trivial_choice": state_trivial[state]["comparator"],
            "best_trivial_regret_us": trivial,
            "loses_to_best_trivial_choice": state_min > trivial,
        }

    # Per frame-size class, the route at its own charge (Amendment 3); every other
    # comparator's charge is unchanged, so only the route's column is restated.
    by_class_at_minimal_charge = {}
    for name in CLASS_ORDER:
        class_rows = [
            (u, o) for u, o in decisions["cdg_cheap_route"] if u["class"] == name
        ]
        class_charged = sum(o[1] for _, o in class_rows)
        class_cache = sum(u["d_cache_state"] for u, _ in class_rows)
        class_gross = sum(
            (u["cost_partial"] if o[0] else u["cost_full"]) - u["ideal"]
            for u, o in class_rows
        )
        by_class_at_minimal_charge[name] = {
            "units": len(class_rows),
            "route_regret_at_charged_us": round(class_charged + class_gross, 3),
            "route_regret_at_minimal_charge_us": round(
                class_charged - class_cache + class_gross, 3
            ),
        }

    # Amendment 4.  The route picks which fitted model to use from the cache
    # state, so the state read is part of the decision and is charged.  The
    # charged accounting is primary again; the minimal charge is kept as a
    # counterfactual only, and its label is reported beside the primary one.
    e1_any = any(primary[profile]["E1_decision_overhead_eats_benefit"] for profile in PROFILES)
    e2_charged_any = any(primary[profile]["E2_baseline_matches"] for profile in PROFILES)
    e2_minimal_any = any(minimal[profile]["E2_baseline_matches_at_minimal_charge"] for profile in PROFILES)
    if e1_any:
        label = "NEGATIVE-OVERHEAD"
    elif e2_charged_any:
        label = "NEGATIVE-BASELINE"
    else:
        label = "CANDIDATE_FOR_INDEPENDENT_REVIEW"
    if e1_any:
        label_minimal = "NEGATIVE-OVERHEAD"
    elif e2_minimal_any:
        label_minimal = "NEGATIVE-BASELINE"
    else:
        label_minimal = "CANDIDATE_FOR_INDEPENDENT_REVIEW"

    # Round 1 only, as a secondary check that nothing rests on round drift.
    round_one = evaluate([unit for unit in units if unit["round"] == 1])
    round_one_totals = {
        profile: {
            name: round_one["by_profile"][profile][name]["regret_total_us_ruleA"]
            for name in COMPARATORS
        }
        for profile in PROFILES
    }

    # The per-frame term, as a separate view: A/rho added to the partial cost.
    setup = json.loads((COST / "results" / "setup.json").read_text(encoding="utf-8"))
    per_frame = {name: setup["classes"][name]["total_us"]["median"] for name in CLASS_ORDER}
    reuse_view = {}
    for rho in (1, 10):
        view = {}
        for profile in PROFILES:
            totals = {"always_full": 0.0, "always_partial": 0.0, "oracle": 0.0}
            for unit in units:
                if unit["profile"] != profile:
                    continue
                partial = unit["cost_partial"] + per_frame[unit["class"]] / rho
                totals["always_full"] += unit["cost_full"] - min(unit["cost_full"], partial)
                totals["always_partial"] += partial - min(unit["cost_full"], partial)
                totals["oracle"] += 0.0
            view[profile] = {key: round(value, 3) for key, value in totals.items()}
        reuse_view[f"rho_{rho}"] = view
    reuse_view["note"] = (
        "A view, not R. A/rho is added to the partial cost at this reuse rate, "
        "with A from CDG-COST-002 results/setup.json. The routed comparators are "
        "not evaluated in this view: their models were fitted on per-query costs "
        "and carry no A term, so a number here would score a model on a quantity "
        "it cannot see."
    )

    # Post-hoc diagnostic, and explicitly NOT one of the frozen comparators: a
    # two-line rule that reads only the in-process cache flag.  It exists
    # because the two trivial baselines each win one cache state and lose the
    # other, so the honest question is what the cheapest possible cache-aware
    # rule scores.  It enters no stop condition and was written after the frozen
    # comparison was scored; the label above does not depend on it.
    post_hoc = {}
    for profile in PROFILES:
        selected = []
        for unit in units:
            if unit["profile"] != profile:
                continue
            choice = not unit["index_resident"]
            selected.append(
                (unit, (choice, unit["d_cache_state"], unit["d_cache_state"]))
            )
        post_hoc[profile] = score_selected(selected)

    # The state read is a model-selection input (Amendment 4).  This block holds
    # the two counterfactuals the ruling asks for: the price at which a
    # state read moved off the in-process cache would fire E2, and the
    # comparisons when the route and the two-line rule pay the same state price.
    state_read = {
        "note": (
            "Amendment 4. The route selects one of its 20 fitted models from the "
            "cache state, so the state read is charged. The page-cache profile "
            "(warm, dropped) is supplied by the harness; its acquisition cost in "
            "production is not measured anywhere in this record."
        ),
        "break_even_price_per_unit_us": {},
        "equal_state_pricing": {},
        "equal_state_pricing_by_state": {},
    }
    for profile in PROFILES:
        m = minimal[profile]
        state_read["break_even_price_per_unit_us"][profile] = {
            "units": m["units"],
            "minimal_decision_cost_us": m["decision_cost_minimal_us"],
            "advantage_at_minimal_charge_us": m["advantage_over_baseline_at_minimal_charge_us"],
            "price_above_which_E2_absolute_fires_us": round(
                (
                    m["advantage_over_baseline_at_minimal_charge_us"]
                    - m["decision_cost_minimal_us"]
                )
                / (2 * m["units"]),
                4,
            ),
        }
        state_read["equal_state_pricing"][profile] = {
            "route_regret_at_charged_us": primary[profile]["cheap_route_regret_us"],
            "two_line_rule_regret_us": post_hoc[profile]["regret_total_us_ruleA"],
            "two_line_rule_gain_us": round(
                primary[profile]["cheap_route_regret_us"]
                - post_hoc[profile]["regret_total_us_ruleA"],
                3,
            ),
        }
    for state in STATES:
        block = by_state_at_minimal_charge[state]
        state_charge = block["cache_membership_charge_us"]
        route_charged = block["route_regret_at_minimal_charge_us"] + state_charge
        trivial = state_trivial[state]["regret_total_us_ruleA"]
        state_read["equal_state_pricing_by_state"][state] = {
            "route_regret_at_charged_us": round(route_charged, 3),
            "state_read_us": state_charge,
            "best_trivial_choice": state_trivial[state]["comparator"],
            "best_trivial_regret_us": trivial,
            "gap_after_both_pay_the_state_read_us": round(
                route_charged - (trivial + state_charge), 3
            ),
        }

    output = {
        "experiment": "CDG-ROUTE-001",
        "post_hoc_diagnostic_not_a_frozen_comparator": {
            "rule": "read fully when the frame's parsed index is in the in-process cache, otherwise read partially",
            "charge": "measured cache-state membership part only",
            "enters_stop_conditions": False,
            "by_profile": post_hoc,
        },
        "stage": "routing regret on the published cells",
        "protocol_sha256": frozen["research/cdg-route-001/PROTOCOL.md"]["actual"],
        "prior_art_sha256": frozen["research/cdg-route-001/PRIOR-ART.md"]["actual"],
        "amendment": "research/cdg-route-001/PROTOCOL-AMENDMENT-1.md",
        "decision_cost_sha256": sha256_file(HERE / "results" / "decision-cost.json"),
        # No timestamp and no wall time: this file is an analysis of committed
        # measurements, so it is byte-reproducible and its digest means something.
        # The commit that adds it carries the date.
        "units": len(units),
        "cells": len(cells),
        "folds": evaluation["folds"],
        "by_profile": by_profile,
        "per_class": {
            name: per_class(by_profile, decisions, name) for name in COMPARATORS
        },
        "per_state": {
            name: {
                state: score_selected(
                    [item for item in decisions[name] if item[0]["state"] == state]
                )
                for state in STATES
            }
            for name in COMPARATORS
        },
        "fitted_features": {
            "cdg_cheap_route": {
                "regression_inputs_full_arm": ["F"],
                "regression_inputs_partial_arm": ["F", "k", "mean_id"],
                "model_selection_inputs": [
                    "cache state (cold or resident, in-process)",
                    "page-cache profile (warm or dropped, supplied by the harness)",
                ],
                "unmeasured_costs": [
                    "production acquisition of the page-cache profile",
                ],
                "uses_S": False,
                "models_fitted": 20,
                "note": (
                    "Amendment 4. fit_cheap regresses on F, k and mean_id only; "
                    "the route selects one of 20 fitted models (5 folds x 2 "
                    "profiles x 2 states) from the cache state and the profile, "
                    "so the state read is charged. Amendment 3's wording that the "
                    "route reads F, k and mean_id and nothing else is withdrawn."
                ),
            }
        },
        "state_read_sensitivity": state_read,
        "primary": primary,
        "minimal_charge": minimal,
        "by_state_at_minimal_charge": by_state_at_minimal_charge,
        "by_class_at_minimal_charge": by_class_at_minimal_charge,
        "decision_cost_reconciliation": reconciliation,
        "sensitivity_to_decision_cost": sensitivity,
        "round_one_only": round_one_totals,
        "reuse_view_per_frame_cost": reuse_view,
        "per_frame_cost_us": per_frame,
        "stop_conditions": {
            "E1_fired": e1_any,
            "E2_fired_at_charged_charge": e2_charged_any,
            "E2_fired_at_minimal_charge": e2_minimal_any,
            "E3_novelty_unavailable": True,
            "E4_blocked": False,
            "label": label,
            "label_at_minimal_charge_counterfactual": label_minimal,
        },
    }
    target = HERE / "results" / "routing.json"
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"packed {len(cells)} cells into {len(units)} decision units over {len(CLASS_ORDER)} folds")
    for profile in PROFILES:
        block = by_profile[profile]
        print(f"\n--- {profile}: total regret against the oracle, us (rule A) ---")
        for name in COMPARATORS:
            row = block[name]
            print(
                f"{name:26s} total {row['regret_total_us_ruleA']:12.1f}  "
                f"mean {row['regret_mean_us_ruleA']:9.2f}  "
                f"wrong {row['wrong_choices']:4d}/{row['units']:4d}  "
                f"cost {row['decision_cost_total_us_ruleA']:10.1f}"
            )
        print(
            f"E1 {primary[profile]['E1_decision_overhead_eats_benefit']}  "
            f"E2 {primary[profile]['E2_baseline_matches']}  "
            f"best router {primary[profile]['best_router']}  "
            f"best simple {primary[profile]['best_simple_baseline']}"
        )
    print(f"\nlabel: {label}")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
