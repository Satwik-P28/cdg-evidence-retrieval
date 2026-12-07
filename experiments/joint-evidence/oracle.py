#!/usr/bin/env python3
"""Phase 0.1 joint optimization oracle: exhaustive and integer-programming sides.

The oracle answers one question per workload instance: how much of the declared
objective ``J(G, pi)`` can joint layout + acquisition selection remove relative
to the best acquisition-blind (independent) layout decision?

Two solving paths are implemented and checked against each other:

``exhaustive``
    Round 33's ``selection_lab.exact`` over the per-query candidate subset, using
    ``selection_lab.cost`` and ``selection_lab.covered`` unchanged.
``ilp``
    The same problem as a binary program solved by ``scipy.optimize.milp``
    (HiGHS): select candidates ``x_c`` and activated frames ``y_f``, cover every
    required facet, charge each frame once per query.

Both sides minimise the identical objective, so any disagreement is a defect.

Gold separation
---------------
Functions prefixed ``gold_`` (and the oracle entry points) consume annotated
facet associations and are oracle-side by design.  The ``deployable_*``
policies consume only ``candidate_layouts.DeployableObservation``: predicted
facet sets, predicted required sets, candidate byte costs and physical frame
read costs.  No deployable function accepts a ``Problem`` built from gold
facets, and ``test_oracle.py`` enforces that separation.

Boundaries
----------
Round 33's caveats still hold: coverage labels come from the workload generator
or from official annotations, so this is annotation coverage, not semantic
entailment, and a positive headroom is an upper bound for a deployable
algorithm rather than a deployable gain.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for extra in (ROOT, HERE, HERE.parent / "round-33", HERE.parent / "round-34"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import candidate_layouts as cl  # noqa: E402
import planner_lab  # noqa: E402  (R34 repair, acquire_with_observation)
import selection_lab  # noqa: E402  (R33 cost, covered, greedy, exact)

EXHAUSTIVE_LIMIT = 14
PRIMARY_BUDGET_FACTOR = 2.0
DEFAULT_LABEL_NOISE = 0.15


class SolverDependencyMissing(RuntimeError):
    """The ILP path requires scipy; the exhaustive path requires nothing extra."""


def load_protocol(path: Path | None = None) -> dict:
    return json.loads((path or (HERE / "protocol.json")).read_text())


@dataclass(frozen=True)
class Weights:
    storage: float
    update: float
    token: float
    read: float

    @classmethod
    def from_protocol(cls, protocol: dict) -> "Weights":
        raw = protocol["objective"]["weights"]
        return cls(
            storage=float(raw["lambda_s"]),
            update=float(raw["lambda_u"]),
            token=float(raw["token_weight"]),
            read=float(raw["read_weight"]),
        )


# --------------------------------------------------------------------------- #
# Selection problems (shared by both solvers)
# --------------------------------------------------------------------------- #


def gold_facet_map(instance: cl.Instance) -> dict[str, frozenset[int]]:
    return {candidate.candidate_id: candidate.facets for candidate in instance.candidates}


def selection_problem(
    instance: cl.Instance,
    layout: cl.Layout,
    required: frozenset[int],
    weights: Weights,
    covers: dict[str, frozenset[int]] | None = None,
    restrict_to_relevant: bool = True,
) -> tuple[selection_lab.Problem, tuple[str, ...]]:
    """Build an R33 ``Problem`` with physical frame read costs as frame costs.

    Candidates that cover no required facet are dropped: every row cost is
    non-negative, so a zero-gain candidate can never improve the optimum.
    ``test_oracle.py`` checks that dropping them preserves the optimum.
    """
    covers = covers if covers is not None else gold_facet_map(instance)
    keep = [
        candidate
        for candidate in instance.candidates
        if not restrict_to_relevant or (covers[candidate.candidate_id] & required)
    ]
    rows = tuple(
        selection_lab.Candidate(
            covers=frozenset(covers[candidate.candidate_id]),
            frames=frozenset(layout.candidate_frames[candidate.candidate_id]),
            token_cost=candidate.byte_cost,
        )
        for candidate in keep
    )
    frame_cost = tuple(weights.read * cost for cost in layout.read_costs)
    problem = selection_lab.Problem(
        required=frozenset(required),
        candidates=rows,
        frame_cost=frame_cost,
        token_weight=weights.token,
    )
    return problem, tuple(candidate.candidate_id for candidate in keep)


def _problem_is_feasible(problem: selection_lab.Problem) -> bool:
    seen: set[int] = set()
    for candidate in problem.candidates:
        seen.update(candidate.covers)
    return problem.required <= seen


def solve_exhaustive(problem: selection_lab.Problem) -> tuple[int, ...] | None:
    if len(problem.candidates) > EXHAUSTIVE_LIMIT:
        raise ValueError("exhaustive search is limited to small instances")
    return selection_lab.exact(problem)


def _ilp_backend():
    try:
        import numpy as np
        from scipy.optimize import Bounds, LinearConstraint, milp
    except ImportError as exc:  # pragma: no cover - exercised only without scipy
        raise SolverDependencyMissing(
            "the integer-programming path requires scipy>=1.9 (scipy.optimize.milp)"
        ) from exc
    return np, Bounds, LinearConstraint, milp


def solve_ilp(problem: selection_lab.Problem) -> tuple[int, ...] | None:
    """Exact binary program for one query under one layout."""
    if not _problem_is_feasible(problem):
        return None
    np, Bounds, LinearConstraint, milp = _ilp_backend()
    candidates = problem.candidates
    n = len(candidates)
    frame_count = len(problem.frame_cost)
    variables = n + frame_count
    objective = np.zeros(variables)
    for index, candidate in enumerate(candidates):
        objective[index] = problem.token_weight * candidate.token_cost
    for frame, cost in enumerate(problem.frame_cost):
        objective[n + frame] = cost

    rows: list[list[float]] = []
    lower: list[float] = []
    upper: list[float] = []
    for facet in sorted(problem.required):
        row = [0.0] * variables
        for index, candidate in enumerate(candidates):
            if facet in candidate.covers:
                row[index] = 1.0
        rows.append(row)
        lower.append(1.0)
        upper.append(float("inf"))
    for index, candidate in enumerate(candidates):
        for frame in candidate.frames:
            row = [0.0] * variables
            row[index] = -1.0
            row[n + frame] = 1.0
            rows.append(row)
            lower.append(0.0)
            upper.append(float("inf"))

    result = milp(
        c=objective,
        constraints=[LinearConstraint(np.array(rows), np.array(lower), np.array(upper))],
        integrality=np.ones(variables),
        bounds=Bounds(0, 1),
        options={"presolve": True, "mip_rel_gap": 0.0},
    )
    if not result.success:
        raise AssertionError(f"ILP failed on a feasible problem: {result.message}")
    selected = tuple(index for index in range(n) if result.x[index] > 0.5)
    if not problem.required <= selection_lab.covered(problem, selected):
        raise AssertionError("ILP solution does not cover the required facets")
    return selected


def solve_selection(
    problem: selection_lab.Problem, method: str = "auto"
) -> tuple[int, ...] | None:
    if method == "exhaustive":
        return solve_exhaustive(problem)
    if method == "ilp":
        return solve_ilp(problem)
    if method == "auto":
        if len(problem.candidates) <= EXHAUSTIVE_LIMIT:
            return solve_exhaustive(problem)
        return solve_ilp(problem)
    raise ValueError(f"unknown selection method: {method}")


# --------------------------------------------------------------------------- #
# Objective
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class QueryResult:
    query_id: str
    selected: tuple[str, ...]
    frames: tuple[int, ...]
    read_bytes: float
    cost: float
    complete: bool


def layout_workload(
    instance: cl.Instance,
    layout: cl.Layout,
    weights: Weights,
    method: str = "auto",
) -> tuple[list[QueryResult], float]:
    """Solve every query exactly under one layout; return results and total cost."""
    results: list[QueryResult] = []
    total = 0.0
    for query in instance.queries:
        required = query.required
        if not required:
            results.append(QueryResult(query.query_id, (), (), 0.0, 0.0, True))
            continue
        problem, ids = selection_problem(instance, layout, required, weights)
        if not _problem_is_feasible(problem):
            results.append(QueryResult(query.query_id, (), (), 0.0, float("inf"), False))
            total = float("inf")
            continue
        chosen = solve_selection(problem, method)
        if chosen is None:  # pragma: no cover - feasibility is checked above
            raise AssertionError("solver returned nothing for a feasible problem")
        selected_ids = tuple(sorted(ids[index] for index in chosen))
        frames = sorted(
            {
                frame
                for candidate_id in selected_ids
                for frame in layout.candidate_frames[candidate_id]
            }
        )
        read_bytes = float(sum(layout.frames[f].read_cost for f in frames))
        cost = float(selection_lab.cost(problem, chosen))
        total += cost
        results.append(
            QueryResult(query.query_id, selected_ids, tuple(frames), read_bytes, cost, True)
        )
    return results, total


def objective(
    instance: cl.Instance, layout: cl.Layout, query_cost: float, weights: Weights
) -> float:
    return (
        weights.storage * layout.storage_bytes
        + query_cost
        + weights.update * layout.update_bytes
    )


# --------------------------------------------------------------------------- #
# Independent (acquisition-blind) layout rules
# --------------------------------------------------------------------------- #


def blind_layout_choice(
    layouts: dict[str, cl.Layout], weights: Weights
) -> dict[str, str]:
    """Layout decisions that never look at the acquisition term.

    ``layouts`` must be the *conventional* space.  The co-access family is
    enumerated from annotated co-access counts, so a blind rule choosing from it
    would inherit gold structure through its candidate set even though its
    scoring function only reads storage and update bytes.
    """
    by_storage = min(layouts.values(), key=lambda l: (l.storage_bytes, l.name))
    by_commit = min(
        layouts.values(),
        key=lambda l: (weights.storage * l.storage_bytes + weights.update * l.update_bytes, l.name),
    )
    return {"storage_min": by_storage.name, "storage_plus_update": by_commit.name}


def conventional_layouts(layouts: dict[str, cl.Layout]) -> dict[str, cl.Layout]:
    """Layout families that encode no gold/annotation structure."""
    return {
        name: layout
        for name, layout in layouts.items()
        if layout.family != "evidence_coaccess_group"
    }


def oracle_informed_layouts(layouts: dict[str, cl.Layout]) -> dict[str, cl.Layout]:
    """Layout families whose enumeration consumes annotated co-access structure."""
    return {
        name: layout
        for name, layout in layouts.items()
        if layout.family == "evidence_coaccess_group"
    }


# --------------------------------------------------------------------------- #
# Deployable policies (observable view only)
# --------------------------------------------------------------------------- #


def deployable_observation_problem(
    observation: cl.DeployableObservation, weights: Weights
) -> selection_lab.Problem:
    """R33 ``Problem`` built strictly from the observable view."""
    rows = tuple(
        selection_lab.Candidate(
            covers=candidate.predicted_facets,
            frames=frozenset(candidate.frames),
            token_cost=candidate.byte_cost,
        )
        for candidate in observation.candidates
    )
    return selection_lab.Problem(
        required=frozenset(observation.predicted_required),
        candidates=rows,
        frame_cost=tuple(weights.read * cost for cost in observation.frame_read_costs),
        token_weight=weights.token,
    )


def deployable_greedy(observation: cl.DeployableObservation, weights: Weights) -> tuple[str, ...]:
    problem = deployable_observation_problem(observation, weights)
    if not _problem_is_feasible(problem):
        return ()
    chosen = selection_lab.greedy(problem)
    if chosen is None:
        return ()
    return tuple(sorted(observation.candidates[i].candidate_id for i in chosen))


def deployable_repair(observation: cl.DeployableObservation, weights: Weights) -> tuple[str, ...]:
    """R34 prune + bounded two-out/two-in repair over the greedy result.

    The repair problem keeps only candidates that cover at least one predicted
    required facet: every row cost is non-negative, so this cannot remove a
    strictly better predicted solution, and it keeps R34's exchange search
    tractable at the workload's candidate-pool size.
    """
    problem = deployable_observation_problem(observation, weights)
    if not _problem_is_feasible(problem):
        return ()
    greedy = selection_lab.greedy(problem)
    if greedy is None:
        return ()
    relevant = [
        index
        for index, candidate in enumerate(problem.candidates)
        if candidate.covers & problem.required
    ]
    remap = {index: position for position, index in enumerate(relevant)}
    reduced = selection_lab.Problem(
        required=problem.required,
        candidates=tuple(problem.candidates[index] for index in relevant),
        frame_cost=problem.frame_cost,
        token_weight=problem.token_weight,
    )
    improved, _evaluations = planner_lab.repair(
        reduced, tuple(remap[index] for index in greedy if index in remap)
    )
    return tuple(
        sorted(observation.candidates[relevant[index]].candidate_id for index in improved)
    )


def deployable_observed_acquisition(
    instance: cl.Instance,
    layout: cl.Layout,
    query: cl.Query,
    weights: Weights,
    covers: dict[str, frozenset[int]],
    predicted_required: frozenset[int],
) -> tuple[str, ...]:
    """R34 ``acquire_with_observation`` over the real candidate pool.

    The true problem carries the layout's physical costs and the true facet
    associations; the predicted problem carries the noisy view.  This is the
    deliberately idealized post-read verifier R34 introduced: a reference arm,
    not a deployable method.
    """
    ids = tuple(candidate.candidate_id for candidate in instance.candidates)
    true_rows = tuple(
        selection_lab.Candidate(
            covers=frozenset(candidate.facets),
            frames=frozenset(layout.candidate_frames[candidate.candidate_id]),
            token_cost=candidate.byte_cost,
        )
        for candidate in instance.candidates
    )
    predicted_rows = tuple(
        selection_lab.Candidate(
            covers=frozenset(covers[candidate.candidate_id]),
            frames=frozenset(layout.candidate_frames[candidate.candidate_id]),
            token_cost=candidate.byte_cost,
        )
        for candidate in instance.candidates
    )
    frame_cost = tuple(weights.read * cost for cost in layout.read_costs)
    true_problem = selection_lab.Problem(
        frozenset(query.required), true_rows, frame_cost, weights.token
    )
    predicted_problem = selection_lab.Problem(
        frozenset(predicted_required), predicted_rows, frame_cost, weights.token
    )
    selected, _complete = planner_lab.acquire_with_observation(true_problem, predicted_problem)
    return tuple(sorted(ids[index] for index in selected))


# --------------------------------------------------------------------------- #
# Gold-informed baselines
# --------------------------------------------------------------------------- #


def gold_sequential(
    instance: cl.Instance, layout: cl.Layout, query: cl.Query, weights: Weights
) -> tuple[str, ...]:
    """Strong sequential optimizer with gold facets, then R34 repair on gold.

    Best-first marginal facet gain per marginal frame cost, followed by the
    bounded exchange search.  Gold access is what makes it strong; it remains
    sequential and is not the exact optimum.
    """
    problem, ids = selection_problem(instance, layout, query.required, weights)
    if not _problem_is_feasible(problem):
        return ()
    selected: list[int] = []
    active: set[int] = set()
    remaining = set(problem.required)
    while remaining:
        best = None
        best_ratio = -1.0
        for index, candidate in enumerate(problem.candidates):
            if index in selected:
                continue
            gain = len(remaining & candidate.covers)
            if gain == 0:
                continue
            delta = sum(problem.frame_cost[f] for f in candidate.frames - active)
            delta += problem.token_weight * candidate.token_cost
            ratio = gain / max(delta, 1e-12)
            if ratio > best_ratio + 1e-12 or (
                abs(ratio - best_ratio) <= 1e-12 and (best is None or index < best)
            ):
                best, best_ratio = index, ratio
        if best is None:
            break
        selected.append(best)
        active.update(problem.candidates[best].frames)
        remaining -= problem.candidates[best].covers
    improved, _evaluations = planner_lab.repair(problem, tuple(selected))
    return tuple(sorted(ids[index] for index in improved))


def _arm_costs(
    instance: cl.Instance,
    layout: cl.Layout,
    selected_by_query: dict[str, tuple[str, ...]],
    weights: Weights,
) -> dict:
    total = 0.0
    complete = 0
    for query in instance.queries:
        selected = selected_by_query.get(query.query_id, ())
        frames = sorted({f for cid in selected for f in layout.candidate_frames[cid]})
        total += weights.read * sum(layout.frames[f].read_cost for f in frames)
        # Same per-candidate term the exact selector charges, otherwise the arms
        # would look cheaper than the arm they are compared with.
        total += weights.token * sum(instance.candidate(cid).byte_cost for cid in selected)
        covers: set[int] = set()
        for candidate_id in selected:
            covers.update(instance.candidate(candidate_id).facets)
        complete += int(query.required <= covers)
    return {
        "read_weighted": total,
        "witness_complete": complete,
        "witness_total": len(instance.queries),
        "J": objective(instance, layout, total, weights),
    }


# --------------------------------------------------------------------------- #
# Instance evaluation
# --------------------------------------------------------------------------- #


def evaluate_instance(
    instance: cl.Instance,
    protocol: dict,
    weights: Weights | None = None,
    budget_factors: tuple[float, ...] = (1.0, 1.1, 1.25, 1.5, 2.0),
    method: str = "auto",
    label_noise: float | None = None,
    prediction_seed: int = 0,
    layouts: dict[str, cl.Layout] | None = None,
) -> list[dict]:
    """Evaluate one workload across the budget grid; one row per budget factor.

    Layout workloads and the baseline arms are budget-independent, so they are
    computed once and reused across the grid.
    """
    weights = weights or Weights.from_protocol(protocol)
    if label_noise is None:
        label_noise = float(
            protocol["gold_separation"].get("label_noise", DEFAULT_LABEL_NOISE)
        )
    layouts = layouts or cl.enumerate_layouts(instance)
    # Acquisition-blind decisions and the reference storage budget may only use
    # layouts that carry no gold structure.  The joint arm may use both spaces.
    blind_space = conventional_layouts(layouts)
    if not blind_space:  # pragma: no cover - defensive
        raise AssertionError("no conventional layout to serve as the blind baseline")
    storage_min = min(layout.storage_bytes for layout in blind_space.values())

    totals: dict[str, dict] = {}
    for name, layout in layouts.items():
        results, query_cost = layout_workload(instance, layout, weights, method)
        totals[name] = {
            "J": objective(instance, layout, query_cost, weights),
            "query_cost": query_cost,
            "results": results,
            "storage": layout.storage_bytes,
            "update": layout.update_bytes,
            "family": layout.family,
        }

    blind = blind_layout_choice(blind_space, weights)
    base_name = blind["storage_min"]
    base_layout = layouts[base_name]

    arms: dict[str, dict] = {
        "r33_exact": {
            "read_weighted": totals[base_name]["query_cost"],
            "J": totals[base_name]["J"],
            "witness_complete": sum(1 for r in totals[base_name]["results"] if r.complete),
            "witness_total": len(instance.queries),
        }
    }
    greedy_selected: dict[str, tuple[str, ...]] = {}
    repair_selected: dict[str, tuple[str, ...]] = {}
    observed_selected: dict[str, tuple[str, ...]] = {}
    sequential_selected: dict[str, tuple[str, ...]] = {}
    for position, query in enumerate(instance.queries):
        covers, predicted_required = cl.noisy_prediction(
            instance, query, prediction_seed + 7919 * position, label_noise
        )
        observation = cl.deployable_observation(
            instance, base_layout, query, covers, predicted_required
        )
        greedy_selected[query.query_id] = deployable_greedy(observation, weights)
        repair_selected[query.query_id] = deployable_repair(observation, weights)
        observed_selected[query.query_id] = deployable_observed_acquisition(
            instance, base_layout, query, weights, covers, predicted_required
        )
        sequential_selected[query.query_id] = gold_sequential(
            instance, base_layout, query, weights
        )
    arms["r33_greedy"] = _arm_costs(instance, base_layout, greedy_selected, weights)
    arms["r34_repair"] = _arm_costs(instance, base_layout, repair_selected, weights)
    arms["r34_observed"] = _arm_costs(instance, base_layout, observed_selected, weights)
    arms["strong_sequential"] = _arm_costs(instance, base_layout, sequential_selected, weights)

    rows: list[dict] = []
    for factor in budget_factors:
        cap = factor * storage_min
        feasible = {
            name: value for name, value in totals.items() if value["storage"] <= cap + 1e-9
        }
        if not feasible:  # pragma: no cover - the storage minimum always fits
            raise AssertionError("no layout fits the budget")
        if base_name not in feasible:  # pragma: no cover - storage_min <= cap by definition
            raise AssertionError("the acquisition-blind layout left the feasible set")
        independent_rule = min(
            blind, key=lambda rule: (totals[blind[rule]]["J"], rule) if blind[rule] in feasible else (float("inf"), rule)
        )
        independent = totals[blind[independent_rule]]["J"]
        joint_name = min(feasible, key=lambda name: (feasible[name]["J"], name))
        joint = feasible[joint_name]["J"]
        if joint > independent + 1e-9:
            raise AssertionError("joint optimum exceeds the independent arm")
        headroom = (independent - joint) / independent if independent else 0.0

        conventional = {
            name: value["J"]
            for name, value in feasible.items()
            if value["family"] != "evidence_coaccess_group"
        }
        conventional_name = min(conventional, key=lambda name: (conventional[name], name))
        # Incremental co-access benefit: what the joint arm gains beyond the best
        # conventional layout.  Kept at full precision so a non-zero value is
        # never rounded away to look like exact equality.
        incremental_coaccess = (
            (conventional[conventional_name] - joint) / independent if independent else 0.0
        )

        def arm_headroom(name: str) -> float:
            baseline = arms[name]["J"]
            return (baseline - joint) / baseline if baseline else 0.0

        rows.append(
            {
                "instance_id": instance.instance_id,
                "family": instance.family,
                "sweep": instance.parameters.get("sweep", "main"),
                "documents": len(instance.documents),
                "candidates": len(instance.candidates),
                "queries": len(instance.queries),
                "facets": len(instance.facets),
                "rho": instance.parameters.get("rho"),
                "redundancy": instance.parameters.get("redundancy"),
                "budget_factor": round(factor, 4),
                "layouts_enumerated": len(layouts),
                "layouts_feasible": len(feasible),
                "storage_min_bytes": storage_min,
                "J_independent": round(independent, 6),
                "J_joint": round(joint, 6),
                "headroom": round(headroom, 8),
                "independent_rule": independent_rule,
                "independent_layout": blind[independent_rule],
                "joint_layout": joint_name,
                "storage_independent": totals[blind[independent_rule]]["storage"],
                "storage_joint": feasible[joint_name]["storage"],
                "J_joint_conventional": round(conventional[conventional_name], 6),
                "joint_conventional_layout": conventional_name,
                "headroom_conventional": round(
                    (independent - conventional[conventional_name]) / independent
                    if independent
                    else 0.0,
                    8,
                ),
                "incremental_coaccess": round(incremental_coaccess, 12),
                "J_r33_exact": round(arms["r33_exact"]["J"], 6),
                "J_r33_greedy": round(arms["r33_greedy"]["J"], 6),
                "J_r34_repair": round(arms["r34_repair"]["J"], 6),
                "J_r34_observed": round(arms["r34_observed"]["J"], 6),
                "J_strong_sequential": round(arms["strong_sequential"]["J"], 6),
                "headroom_vs_r33_greedy": round(arm_headroom("r33_greedy"), 8),
                "headroom_vs_r34_repair": round(arm_headroom("r34_repair"), 8),
                "headroom_vs_strong_sequential": round(arm_headroom("strong_sequential"), 8),
                "witness_complete_r33_exact": arms["r33_exact"]["witness_complete"],
                "witness_complete_r33_greedy": arms["r33_greedy"]["witness_complete"],
                "witness_complete_r34_repair": arms["r34_repair"]["witness_complete"],
                "witness_complete_r34_observed": arms["r34_observed"]["witness_complete"],
                "witness_complete_strong_sequential": arms["strong_sequential"]["witness_complete"],
                "witness_total": len(instance.queries),
            }
        )
    return rows
