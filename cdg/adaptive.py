"""Constrained representation selection for compact shared revisions.

The representation choice is a two-action decision: keep a full positional
frame or keep a reference-aligned compact frame.  Both choices are exact; the
model only decides which one to store.  This module implements the policies
evaluated in CDG-FB-003:

``fixed``       the pre-existing local-token threshold (baseline).
``analytic``    an explicit cost expression derived from alignment features.
``ridge``       a regularised linear predictor for byte and latency ratios.
``gbdt``        small gradient-boosted regression trees on the same features.
``lagrangian``  model predictions plus a shadow price trading bytes against
                latency; the price is selected on validation only.

Training data must come from development families.  No function here reads a
confirmation corpus, and a prediction never changes the exact retrieval
semantics: the selected branch is still verified against the oracle by every
caller.

Features are intentionally cheap: they are available from the alignment and
local postings that the engine already constructs while adding a revision.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

FEATURE_NAMES = (
    "log_tokens",
    "local_fraction",
    "copied_fraction",
    "regions_per_token",
    "log_longest_region",
    "local_runs",
    "log_reference_tokens",
    "short_revision",
)

POLICIES = ("fixed", "analytic", "ridge", "gbdt", "lagrangian")
LATENCY_BUDGET = 2.0


@dataclass(frozen=True, slots=True)
class Features:
    n_tokens: int
    local_tokens: int
    regions: int
    longest_region: int
    local_runs: int
    reference_tokens: int

    def vector(self) -> tuple[float, ...]:
        n = max(1, self.n_tokens)
        return (
            math.log1p(self.n_tokens),
            self.local_tokens / n,
            1.0 - self.local_tokens / n,
            self.regions / n,
            math.log1p(self.longest_region),
            float(self.local_runs),
            math.log1p(self.reference_tokens),
            1.0 if self.n_tokens < 32 else 0.0,
        )

    def as_dict(self) -> dict[str, float]:
        return dict(zip(FEATURE_NAMES, self.vector()))


def features_from_shared(shared, reference_tokens: int) -> Features:
    regions = shared.alignment.regions
    longest = max((region.length for region in regions), default=0)
    local_runs = len(shared.alignment.local_regions(shared.rev_len))
    return Features(
        n_tokens=shared.rev_len,
        local_tokens=len(shared.local_positions),
        regions=len(regions),
        longest_region=longest,
        local_runs=local_runs,
        reference_tokens=reference_tokens,
    )


def analytic_prediction(features: Features) -> tuple[float, float]:
    """Explicit bytes/latency ratios; coefficients are fixed before fitting.

    A full frame stores one posting entry per local token plus one span pair;
    compact stores alignment regions and only local tokens, but its count path
    must translate copied anchor occurrences and verify candidates.  These are
    deliberately simple accounting expressions, not fitted constants.
    """
    n = max(1, features.n_tokens)
    local_fraction = features.local_tokens / n
    region_bytes = features.regions * 5.0
    local_bytes = features.local_tokens * 3.0
    full_bytes = n * 6.0
    bytes_ratio = (region_bytes + local_bytes + 24.0) / max(1.0, full_bytes)
    latency_ratio = 1.0 + 3.0 * local_fraction + features.regions / max(32.0, n)
    return bytes_ratio, latency_ratio


def _solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting for a small dense system."""
    size = len(vector)
    augmented = [row[:] + [vector[index]] for index, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-12:
            augmented[pivot][column] = 1e-12
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        value = augmented[column][column]
        for index in range(column, size + 1):
            augmented[column][index] /= value
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            if factor:
                for index in range(column, size + 1):
                    augmented[row][index] -= factor * augmented[column][index]
    return [augmented[index][size] for index in range(size)]


def fit_ridge(
    rows: Sequence[Features],
    bytes_ratio: Sequence[float],
    latency_ratio: Sequence[float],
    *,
    regularization: float = 0.1,
) -> dict[str, Any]:
    """Fit two ridge regressions, standardising features on training rows."""
    if not rows:
        raise ValueError("ridge needs at least one training row")
    vectors = [row.vector() for row in rows]
    width = len(FEATURE_NAMES)
    means = [sum(vector[column] for vector in vectors) / len(vectors) for column in range(width)]
    scales = []
    for column in range(width):
        variance = sum((vector[column] - means[column]) ** 2 for vector in vectors) / len(vectors)
        scales.append(math.sqrt(variance) or 1.0)
    normalised = [
        [(vector[column] - means[column]) / scales[column] for column in range(width)]
        for vector in vectors
    ]
    design = [[1.0] + vector for vector in normalised]
    matrix = [[0.0] * (width + 1) for _ in range(width + 1)]
    for row in design:
        for left in range(width + 1):
            for right in range(width + 1):
                matrix[left][right] += row[left] * row[right]
    for index in range(1, width + 1):
        matrix[index][index] += regularization * len(design)
    rhs_bytes = [sum(row[index] * value for row, value in zip(design, bytes_ratio)) for index in range(width + 1)]
    rhs_latency = [sum(row[index] * value for row, value in zip(design, latency_ratio)) for index in range(width + 1)]
    return {
        "kind": "ridge",
        "features": list(FEATURE_NAMES),
        "mean": means,
        "scale": scales,
        "bytes": _solve(matrix, rhs_bytes),
        "latency": _solve(matrix, rhs_latency),
        "training_rows": len(rows),
    }


def _ridge_predict(model: Mapping[str, Any], vector: Sequence[float]) -> tuple[float, float]:
    normalised = [
        (vector[index] - model["mean"][index]) / model["scale"][index]
        for index in range(len(FEATURE_NAMES))
    ]
    design = [1.0] + normalised
    return (
        sum(weight * value for weight, value in zip(model["bytes"], design)),
        sum(weight * value for weight, value in zip(model["latency"], design)),
    )


def _tree_predict(tree: Mapping[str, Any], vector: Sequence[float]) -> float:
    node = tree
    while "feature" in node:
        if vector[node["feature"]] <= node["threshold"]:
            node = node["left"]
        else:
            node = node["right"]
    return float(node["value"])


def _grow_tree(
    vectors: Sequence[Sequence[float]],
    residuals: Sequence[float],
    indices: Sequence[int],
    depth: int,
    *,
    min_leaf: int = 4,
) -> dict[str, Any]:
    value = sum(residuals[index] for index in indices) / len(indices)
    if depth == 0 or len(indices) < 2 * min_leaf:
        return {"value": value}
    best = None
    for feature in range(len(FEATURE_NAMES)):
        ordered = sorted(indices, key=lambda index: vectors[index][feature])
        left_sum = 0.0
        for split in range(min_leaf, len(ordered) - min_leaf + 1):
            index = ordered[split - 1]
            left_sum += residuals[index]
            if split > min_leaf and vectors[ordered[split]][feature] == vectors[ordered[split - 1]][feature]:
                continue
            left_count = split
            right_count = len(ordered) - split
            right_sum = sum(residuals[item] for item in ordered) - left_sum
            score = left_sum * left_sum / left_count + right_sum * right_sum / right_count
            if best is None or score > best[0]:
                threshold = (vectors[ordered[split - 1]][feature] + vectors[ordered[split]][feature]) / 2
                best = (score, feature, threshold, ordered[:split], ordered[split:])
    if best is None:
        return {"value": value}
    return {
        "feature": best[1],
        "threshold": best[2],
        "left": _grow_tree(vectors, residuals, best[3], depth - 1, min_leaf=min_leaf),
        "right": _grow_tree(vectors, residuals, best[4], depth - 1, min_leaf=min_leaf),
    }


def fit_gbdt(
    rows: Sequence[Features],
    bytes_ratio: Sequence[float],
    latency_ratio: Sequence[float],
    *,
    trees: int = 12,
    depth: int = 2,
    learning_rate: float = 0.15,
) -> dict[str, Any]:
    """Small deterministic gradient-boosted trees, one ensemble per target."""
    if not rows:
        raise ValueError("gbdt needs at least one training row")
    vectors = [row.vector() for row in rows]
    indices = list(range(len(rows)))
    result: dict[str, Any] = {
        "kind": "gbdt",
        "features": list(FEATURE_NAMES),
        "trees": trees,
        "depth": depth,
        "learning_rate": learning_rate,
        "training_rows": len(rows),
    }
    for target, values in (("bytes", bytes_ratio), ("latency", latency_ratio)):
        base = sum(values) / len(values)
        predictions = [base] * len(values)
        ensemble = []
        for _ in range(trees):
            residuals = [value - prediction for value, prediction in zip(values, predictions)]
            tree = _grow_tree(vectors, residuals, indices, depth)
            ensemble.append(tree)
            predictions = [
                prediction + learning_rate * _tree_predict(tree, vector)
                for prediction, vector in zip(predictions, vectors)
            ]
        result[target] = {"base": base, "trees": ensemble}
    return result


def model_predict(model: Mapping[str, Any], features: Features) -> tuple[float, float]:
    if model.get("kind") == "ridge":
        return _ridge_predict(model, features.vector())
    if model.get("kind") == "gbdt":
        vector = features.vector()
        bytes_value = model["bytes"]["base"]
        latency_value = model["latency"]["base"]
        for tree in model["bytes"]["trees"]:
            bytes_value += model["learning_rate"] * _tree_predict(tree, vector)
        for tree in model["latency"]["trees"]:
            latency_value += model["learning_rate"] * _tree_predict(tree, vector)
        return bytes_value, latency_value
    raise ValueError(f"unknown adaptive model kind {model.get('kind')!r}")


def choose_compact(
    features: Features,
    *,
    policy: str = "fixed",
    threshold: float | None = None,
    model: Mapping[str, Any] | None = None,
    shadow_price: float = 0.0,
) -> bool:
    """Return the representation decision; never affects answer semantics."""
    if policy == "fixed":
        if threshold is None:
            return features.n_tokens >= 0
        return features.n_tokens >= 32 and (features.local_tokens / max(1, features.n_tokens)) <= threshold
    if policy == "analytic":
        bytes_ratio, latency_ratio = analytic_prediction(features)
    elif policy in ("ridge", "gbdt", "lagrangian"):
        if model is None:
            raise ValueError(f"policy {policy} requires a fitted model")
        bytes_ratio, latency_ratio = model_predict(model, features)
    else:
        raise ValueError(f"unknown representation policy {policy!r}")
    saving = 1.0 - bytes_ratio
    if saving <= 0 or latency_ratio > LATENCY_BUDGET:
        return False
    if policy == "lagrangian":
        return saving - shadow_price * max(0.0, latency_ratio - 1.0) > 0
    return True


def model_bytes(model: Mapping[str, Any]) -> int:
    return len(json.dumps(model, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def model_from_json(text: str) -> dict[str, Any]:
    model = json.loads(text)
    if model.get("kind") not in ("ridge", "gbdt"):
        raise ValueError("stored adaptive model has an unknown kind")
    if model.get("features") != list(FEATURE_NAMES):
        raise ValueError("stored adaptive model uses a different feature set")
    return model
