"""Lightweight query-to-path navigators.

The navigator predicts *knowledge locations* (semantic paths), not documents
and not answers.  Five cheap families are implemented so capacity, cost and
optimisation headroom can be compared before any larger transformer is
considered:

``logistic``      multinomial logistic regression (SGD).
``mlp``           one tanh hidden layer (SGD).
``gbdt``          histogram gradient-boosted depth-2 trees, one-vs-rest.
``hierarchical``  root classifier followed by a per-root child classifier.
``contrastive``   learned linear query projection trained with InfoNCE against
                  leaf-centroid keys.

All training is deterministic for a fixed seed, uses only the training split,
and records wall time, token counts, an explicit FLOPs estimate and peak
tracemalloc memory.  The FLOPs number is an *estimate* from the implemented
arithmetic, not a hardware counter; the artifact says so.
"""

from __future__ import annotations

import math
import random
import time
import tracemalloc
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from .ids import _dense, _dot, _norm


def _softmax(scores: Sequence[float]) -> list[float]:
    if not scores:
        return []
    peak = max(scores)
    exps = [math.exp(value - peak) for value in scores]
    total = sum(exps) or 1.0
    return [value / total for value in exps]


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp = math.exp(value)
    return exp / (1.0 + exp)


def _entropy(probabilities: Sequence[float]) -> float:
    if not probabilities:
        return 0.0
    total = -sum(p * math.log(p) for p in probabilities if p > 0)
    return total / math.log(len(probabilities)) if len(probabilities) > 1 else 0.0


class _Binner:
    def __init__(self, vectors: Sequence[Sequence[float]], bins: int = 8):
        width = len(vectors[0]) if vectors else 0
        self.edges: list[list[float]] = []
        for feature in range(width):
            values = sorted(vector[feature] for vector in vectors)
            cuts = []
            for index in range(1, bins):
                position = min(len(values) - 1, int(index * len(values) / bins))
                cuts.append(values[position])
            self.edges.append(cuts)

    def bin(self, value: float, feature: int) -> int:
        import bisect

        return bisect.bisect_right(self.edges[feature], value)

    def transform(self, vectors: Sequence[Sequence[float]]) -> list[list[int]]:
        return [[self.bin(value, feature) for feature, value in enumerate(vector)] for vector in vectors]


class _Tree:
    __slots__ = ("feature", "threshold", "left", "right", "value")

    def __init__(self, feature: int = -1, threshold: int = -1, value: float = 0.0):
        self.feature = feature
        self.threshold = threshold
        self.left: _Tree | None = None
        self.right: _Tree | None = None
        self.value = value

    def predict(self, bins: Sequence[int]) -> float:
        node = self
        while node.feature >= 0:
            node = node.left if bins[node.feature] <= node.threshold else node.right  # type: ignore[assignment]
        return node.value


class _Booster:
    """Histogram gradient boosting for binary logistic loss."""

    def __init__(self, rounds: int = 12, depth: int = 2, learning_rate: float = 0.25, seed: int = 20261204):
        self.rounds = rounds
        self.depth = depth
        self.learning_rate = learning_rate
        self.seed = seed
        self.trees: list[_Tree] = []
        self.base = 0.0
        self.feature_subset: list[int] = []

    def fit(self, bins: Sequence[Sequence[int]], labels: Sequence[int], features: int) -> "_Booster":
        n = len(labels)
        positives = sum(labels)
        rate = (positives + 1.0) / (n + 2.0)
        self.base = math.log(rate / (1.0 - rate))
        rng = random.Random(self.seed)
        self.feature_subset = list(range(features))
        logits = [self.base] * n
        self.trees = []
        for _ in range(self.rounds):
            gradients = []
            hessians = []
            for index in range(n):
                probability = _sigmoid(logits[index])
                gradients.append(probability - labels[index])
                hessians.append(max(probability * (1.0 - probability), 1e-6))
            tree = self._build(bins, gradients, hessians, depth=self.depth, rng=rng)
            self.trees.append(tree)
            for index in range(n):
                logits[index] += self.learning_rate * tree.predict(bins[index])
        return self

    def _build(
        self,
        bins: Sequence[Sequence[int]],
        gradients: Sequence[float],
        hessians: Sequence[float],
        *,
        depth: int,
        rng: random.Random,
    ) -> _Tree:
        total_gradient = sum(gradients)
        total_hessian = sum(hessians)
        node = _Tree(value=-total_gradient / (total_hessian + 1.0))
        if depth <= 0 or len(bins) < 8:
            return node
        features = self.feature_subset
        best_gain, best_feature, best_threshold = 0.0, -1, -1
        bin_count = 9
        for feature in features:
            sums_g = [0.0] * bin_count
            sums_h = [0.0] * bin_count
            counts = [0] * bin_count
            for index, row in enumerate(bins):
                slot = row[feature]
                sums_g[slot] += gradients[index]
                sums_h[slot] += hessians[index]
                counts[slot] += 1
            left_g = left_h = 0.0
            left_n = 0
            for threshold in range(bin_count - 1):
                left_g += sums_g[threshold]
                left_h += sums_h[threshold]
                left_n += counts[threshold]
                if left_n == 0 or left_n == len(bins):
                    continue
                right_g = total_gradient - left_g
                right_h = total_hessian - left_h
                gain = left_g * left_g / (left_h + 1.0) + right_g * right_g / (right_h + 1.0)
                gain -= total_gradient * total_gradient / (total_hessian + 1.0)
                if gain > best_gain + 1e-12:
                    best_gain, best_feature, best_threshold = gain, feature, threshold
        if best_feature < 0:
            return node
        left_indices = [index for index, row in enumerate(bins) if row[best_feature] <= best_threshold]
        right_indices = [index for index, row in enumerate(bins) if row[best_feature] > best_threshold]
        node.feature = best_feature
        node.threshold = best_threshold
        node.left = self._build(
            [bins[index] for index in left_indices],
            [gradients[index] for index in left_indices],
            [hessians[index] for index in left_indices],
            depth=depth - 1,
            rng=rng,
        )
        node.right = self._build(
            [bins[index] for index in right_indices],
            [gradients[index] for index in right_indices],
            [hessians[index] for index in right_indices],
            depth=depth - 1,
            rng=rng,
        )
        return node

    def score(self, bins: Sequence[int]) -> float:
        return self.base + self.learning_rate * sum(tree.predict(bins) for tree in self.trees)


class Router:
    """Common interface for all navigators."""

    name = "router"

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "Router":
        raise NotImplementedError

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        raise NotImplementedError

    def predict_paths(
        self, vector: Mapping[int, float], paths: Sequence[str], max_paths: int = 3, mass: float = 0.8
    ) -> list[tuple[str, float]]:
        probabilities = self.predict_proba(vector)
        order = sorted(range(len(probabilities)), key=lambda index: (-probabilities[index], index))
        out: list[tuple[str, float]] = []
        cumulative = 0.0
        for index in order[:max_paths]:
            out.append((paths[index % len(paths)], probabilities[index]))
            cumulative += probabilities[index]
            if cumulative >= mass:
                break
        return out

    def classes(self) -> int:
        raise NotImplementedError


class LogisticRouter(Router):
    name = "logistic"

    def __init__(self, dim: int, *, epochs: int = 60, learning_rate: float = 0.35, l2: float = 1e-4, seed: int = 20261204):
        self.dim = dim
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.l2 = l2
        self.seed = seed
        self.weights: list[list[float]] = []
        self.bias: list[float] = []

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "LogisticRouter":
        classes = max(labels) + 1 if labels else 0
        self.weights = [[0.0] * self.dim for _ in range(classes)]
        self.bias = [0.0] * classes
        dense = [_dense(vector, self.dim) for vector in vectors]
        rng = random.Random(self.seed)
        order = list(range(len(labels)))
        for epoch in range(self.epochs):
            rng.shuffle(order)
            rate = self.learning_rate / (1.0 + epoch / 20.0)
            for index in order:
                row = dense[index]
                probabilities = _softmax(
                    [
                        sum(weight * value for weight, value in zip(self.weights[c], row)) + self.bias[c]
                        for c in range(classes)
                    ]
                )
                for c in range(classes):
                    error = probabilities[c] - (1.0 if labels[index] == c else 0.0)
                    if error == 0.0:
                        continue
                    gradient = [rate * (error * row[position] - self.l2 * self.weights[c][position]) for position in range(self.dim)]
                    self.weights[c] = [weight - delta for weight, delta in zip(self.weights[c], gradient)]
                    self.bias[c] -= rate * error
        return self

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        row = _dense(vector, self.dim)
        return _softmax(
            [sum(weight * value for weight, value in zip(self.weights[c], row)) + self.bias[c] for c in range(len(self.weights))]
        )

    def classes(self) -> int:
        return len(self.weights)


class MLPRouter(Router):
    name = "mlp"

    def __init__(self, dim: int, hidden: int = 32, *, epochs: int = 50, learning_rate: float = 0.2, seed: int = 20261204):
        self.dim = dim
        self.hidden = hidden
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.seed = seed
        self.w1: list[list[float]] = []
        self.b1: list[float] = []
        self.w2: list[list[float]] = []
        self.b2: list[float] = []

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "MLPRouter":
        classes = max(labels) + 1 if labels else 0
        rng = random.Random(self.seed)
        self.w1 = [[rng.uniform(-0.1, 0.1) for _ in range(self.dim)] for _ in range(self.hidden)]
        self.b1 = [0.0] * self.hidden
        self.w2 = [[rng.uniform(-0.1, 0.1) for _ in range(self.hidden)] for _ in range(classes)]
        self.b2 = [0.0] * classes
        dense = [_dense(vector, self.dim) for vector in vectors]
        order = list(range(len(labels)))
        for epoch in range(self.epochs):
            rng.shuffle(order)
            rate = self.learning_rate / (1.0 + epoch / 25.0)
            for index in order:
                row = dense[index]
                hidden = [
                    math.tanh(sum(weight * value for weight, value in zip(self.w1[h], row)) + self.b1[h])
                    for h in range(self.hidden)
                ]
                probabilities = _softmax(
                    [sum(weight * value for weight, value in zip(self.w2[c], hidden)) + self.b2[c] for c in range(classes)]
                )
                output_error = [
                    probabilities[c] - (1.0 if labels[index] == c else 0.0) for c in range(classes)
                ]
                hidden_error = [0.0] * self.hidden
                for c in range(classes):
                    for h in range(self.hidden):
                        hidden_error[h] += output_error[c] * self.w2[c][h]
                        self.w2[c][h] -= rate * output_error[c] * hidden[h]
                    self.b2[c] -= rate * output_error[c]
                for h in range(self.hidden):
                    derivative = 1.0 - hidden[h] * hidden[h]
                    factor = hidden_error[h] * derivative
                    for position in range(self.dim):
                        self.w1[h][position] -= rate * factor * row[position]
                    self.b1[h] -= rate * factor
        return self

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        row = _dense(vector, self.dim)
        hidden = [
            math.tanh(sum(weight * value for weight, value in zip(self.w1[h], row)) + self.b1[h])
            for h in range(self.hidden)
        ]
        return _softmax(
            [sum(weight * value for weight, value in zip(self.w2[c], hidden)) + self.b2[c] for c in range(len(self.w2))]
        )

    def classes(self) -> int:
        return len(self.w2)


class GradientBoostedRouter(Router):
    name = "gbdt"

    def __init__(self, dim: int, *, rounds: int = 10, depth: int = 2, learning_rate: float = 0.25, seed: int = 20261204):
        self.dim = dim
        self.rounds = rounds
        self.depth = depth
        self.learning_rate = learning_rate
        self.seed = seed
        self.binner: _Binner | None = None
        self.boosters: list[_Booster] = []

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "GradientBoostedRouter":
        classes = max(labels) + 1 if labels else 0
        dense = [_dense(vector, self.dim) for vector in vectors]
        self.binner = _Binner(dense, bins=8)
        bins = self.binner.transform(dense)
        self.boosters = []
        for c in range(classes):
            booster = _Booster(
                rounds=self.rounds, depth=self.depth, learning_rate=self.learning_rate, seed=self.seed + c
            ).fit(bins, [1 if label == c else 0 for label in labels], self.dim)
            self.boosters.append(booster)
        return self

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        if self.binner is None:
            return []
        row = _dense(vector, self.dim)
        bins = [self.binner.bin(value, feature) for feature, value in enumerate(row)]
        return _softmax([booster.score(bins) for booster in self.boosters])

    def classes(self) -> int:
        return len(self.boosters)


class HierarchicalRouter(Router):
    """Root multinomial classifier plus one child classifier per root node."""

    name = "hierarchical"

    def __init__(self, dim: int, *, epochs: int = 40, seed: int = 20261204):
        self.dim = dim
        self.epochs = epochs
        self.seed = seed
        self.root: LogisticRouter | None = None
        self.children: dict[int, LogisticRouter] = {}
        self.root_paths: list[str] = []
        self.child_paths: dict[int, list[str]] = {}

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "HierarchicalRouter":
        # Labels here are *path ids*; root labels come from a supplied mapping.
        raise NotImplementedError("use fit_hierarchical with root labels and paths")

    def fit_hierarchical(
        self,
        vectors: Sequence[Mapping[int, float]],
        root_labels: Sequence[int],
        child_labels: Sequence[int],
        root_paths: Sequence[str],
        child_paths: Mapping[int, Sequence[str]],
    ) -> "HierarchicalRouter":
        self.root_paths = list(root_paths)
        self.child_paths = {key: list(value) for key, value in child_paths.items()}
        self.root = LogisticRouter(self.dim, epochs=self.epochs, seed=self.seed).fit(vectors, root_labels)
        self.children = {}
        for root in range(len(root_paths)):
            indices = [index for index, label in enumerate(root_labels) if label == root]
            if not indices:
                continue
            child_labels_local = [child_labels[index] for index in indices]
            offsets = {value: position for position, value in enumerate(sorted(set(child_labels_local)))}
            remapped = [offsets[value] for value in child_labels_local]
            self.children[root] = LogisticRouter(
                self.dim, epochs=self.epochs, seed=self.seed + root + 1
            ).fit([vectors[index] for index in indices], remapped)
        return self

    def predict_hierarchy(self, vector: Mapping[int, float]) -> tuple[int, int, float]:
        if self.root is None:
            raise RuntimeError("router is not fitted")
        root_probabilities = self.root.predict_proba(vector)
        root = max(range(len(root_probabilities)), key=lambda index: (root_probabilities[index], -index))
        child = 0
        child_probability = 1.0
        if root in self.children:
            child_probabilities = self.children[root].predict_proba(vector)
            child = max(range(len(child_probabilities)), key=lambda index: (child_probabilities[index], -index))
            child_probability = child_probabilities[child]
        return root, child, root_probabilities[root] * child_probability

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        # Flatten to leaf path probabilities for a uniform interface.
        out = [0.0] * max(1, sum(len(paths) for paths in self.child_paths.values()))
        root_probabilities = self.root.predict_proba(vector) if self.root else []
        offset = 0
        for root, paths in sorted(self.child_paths.items()):
            if root >= len(root_probabilities):
                break
            child_probabilities = (
                self.children[root].predict_proba(vector) if root in self.children else [1.0]
            )
            for child in range(len(paths)):
                probability = root_probabilities[root] * (
                    child_probabilities[child] if child < len(child_probabilities) else 0.0
                )
                if offset + child < len(out):
                    out[offset + child] = probability
            offset += len(paths)
        return out

    def classes(self) -> int:
        return sum(len(paths) for paths in self.child_paths.values())


class ContrastiveRouter(Router):
    """Learned linear projection with InfoNCE against leaf-centroid keys."""

    name = "contrastive"

    def __init__(self, dim: int, keys: Sequence[Sequence[float]], *, epochs: int = 40, learning_rate: float = 0.05, seed: int = 20261204):
        self.dim = dim
        self.keys = [list(key) for key in keys]
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.seed = seed
        self.projection: list[list[float]] = []

    def fit(self, vectors: Sequence[Mapping[int, float]], labels: Sequence[int]) -> "ContrastiveRouter":
        rng = random.Random(self.seed)
        self.projection = [
            [1.0 if row == column else 0.0 for column in range(self.dim)]
            for row in range(self.dim)
        ]
        dense = [_dense(vector, self.dim) for vector in vectors]
        order = list(range(len(labels)))
        for epoch in range(self.epochs):
            rng.shuffle(order)
            rate = self.learning_rate / (1.0 + epoch / 20.0)
            for index in order:
                projected = [
                    sum(self.projection[row][column] * dense[index][column] for column in range(self.dim))
                    for row in range(self.dim)
                ]
                norm = math.sqrt(sum(value * value for value in projected)) or 1.0
                scores = [
                    sum(projected[d] * key[d] for d in range(self.dim)) / norm
                    for key in self.keys
                ]
                probabilities = _softmax(scores)
                gradient = [0.0] * self.dim
                for c, key in enumerate(self.keys):
                    error = probabilities[c] - (1.0 if labels[index] == c else 0.0)
                    if error:
                        for d in range(self.dim):
                            gradient[d] += error * key[d]
                for row in range(self.dim):
                    update = rate * gradient[row]
                    if update:
                        for column in range(self.dim):
                            self.projection[row][column] -= update * dense[index][column]
        return self

    def predict_proba(self, vector: Mapping[int, float]) -> list[float]:
        row = _dense(vector, self.dim)
        projected = [
            sum(self.projection[r][c] * row[c] for c in range(self.dim)) for r in range(self.dim)
        ]
        norm = math.sqrt(sum(value * value for value in projected)) or 1.0
        return _softmax(
            [sum(projected[d] * key[d] for d in range(self.dim)) / norm for key in self.keys]
        )

    def classes(self) -> int:
        return len(self.keys)


@dataclass
class RouterReport:
    model: str
    classes: int
    train_examples: int
    dev_examples: int
    train_seconds: float
    inference_seconds_per_query: float
    tokens_processed: int
    flops_estimate: float
    flops_formula: str
    peak_memory_bytes: int
    top1_path_accuracy: float
    top3_path_accuracy: float
    mean_normalised_entropy: float
    fallback_rate: float
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def train_router(
    kind: str,
    train_vectors: Sequence[Mapping[int, float]],
    train_labels: Sequence[int],
    dev_vectors: Sequence[Mapping[int, float]],
    dev_labels: Sequence[int],
    *,
    dim: int,
    paths: Sequence[str] | None = None,
    tokens_processed: int = 0,
    fallback_threshold: float = 0.30,
    seed: int = 20261204,
) -> tuple[Router, RouterReport]:
    """Fit one router and measure cost and path accuracy."""
    tracemalloc.start()
    started = time.perf_counter()
    if kind == "logistic":
        router: Router = LogisticRouter(dim, seed=seed)
    elif kind == "mlp":
        router = MLPRouter(dim, seed=seed)
    elif kind == "gbdt":
        router = GradientBoostedRouter(dim, seed=seed)
    elif kind == "contrastive":
        raise ValueError("contrastive requires explicit centroid keys")
    else:
        raise ValueError(f"unknown router kind: {kind}")
    router.fit(train_vectors, train_labels)
    train_seconds = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    epochs = getattr(router, "epochs", getattr(router, "rounds", 1))
    classes = max(1, router.classes())
    if kind == "logistic":
        flops = 6.0 * len(train_vectors) * dim * classes * epochs
        formula = "6 * examples * dim * classes * epochs"
    elif kind == "mlp":
        flops = 6.0 * len(train_vectors) * (dim * 32 + 32 * classes) * epochs
        formula = "6 * examples * (dim*hidden + hidden*classes) * epochs"
    else:
        flops = 12.0 * len(train_vectors) * dim * classes * 3 * getattr(router, "rounds", 1)
        formula = "12 * examples * dim * classes * tree_nodes * rounds (upper estimate)"
    # Inference timing, repeated to reduce timer noise.
    started = time.perf_counter()
    repeats = 3
    predictions = []
    for _ in range(repeats):
        predictions = [router.predict_proba(vector) for vector in dev_vectors]
    inference = (time.perf_counter() - started) / (repeats * max(1, len(dev_vectors)))
    top1 = 0
    top3 = 0
    entropy = 0.0
    fallbacks = 0
    for vector, label in zip(dev_vectors, dev_labels):
        probabilities = router.predict_proba(vector)
        order = sorted(range(len(probabilities)), key=lambda index: -probabilities[index])
        top1 += 1 if order and order[0] == label else 0
        top3 += 1 if label in order[:3] else 0
        entropy += _entropy(probabilities)
        fallbacks += 1 if (max(probabilities) if probabilities else 0.0) < fallback_threshold else 0
    report = RouterReport(
        model=kind,
        classes=classes,
        train_examples=len(train_vectors),
        dev_examples=len(dev_vectors),
        train_seconds=train_seconds,
        inference_seconds_per_query=inference,
        tokens_processed=tokens_processed * max(1, epochs),
        flops_estimate=flops,
        flops_formula=formula,
        peak_memory_bytes=peak,
        top1_path_accuracy=top1 / max(1, len(dev_vectors)),
        top3_path_accuracy=top3 / max(1, len(dev_vectors)),
        mean_normalised_entropy=entropy / max(1, len(dev_vectors)),
        fallback_rate=fallbacks / max(1, len(dev_vectors)),
        extra={"epochs": epochs},
    )
    return router, report


def train_hierarchical(
    train_vectors: Sequence[Mapping[int, float]],
    train_roots: Sequence[int],
    train_children: Sequence[int],
    dev_vectors: Sequence[Mapping[int, float]],
    dev_roots: Sequence[int],
    dev_children: Sequence[int],
    *,
    dim: int,
    root_paths: Sequence[str],
    child_paths: Mapping[int, Sequence[str]],
    tokens_processed: int = 0,
    fallback_threshold: float = 0.30,
    seed: int = 20261204,
) -> tuple[HierarchicalRouter, RouterReport]:
    tracemalloc.start()
    started = time.perf_counter()
    router = HierarchicalRouter(dim, seed=seed).fit_hierarchical(
        train_vectors, train_roots, train_children, root_paths, child_paths
    )
    train_seconds = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    started = time.perf_counter()
    repeats = 3
    for _ in range(repeats):
        predictions = [router.predict_hierarchy(vector) for vector in dev_vectors]
    inference = (time.perf_counter() - started) / (repeats * max(1, len(dev_vectors)))
    top1 = 0
    top3 = 0
    entropy = 0.0
    fallbacks = 0
    for vector, root, child in zip(dev_vectors, dev_roots, dev_children):
        predicted_root, predicted_child, confidence = router.predict_hierarchy(vector)
        probabilities = router.root.predict_proba(vector) if router.root else []
        order = sorted(range(len(probabilities)), key=lambda index: -probabilities[index])
        top1 += 1 if (predicted_root, predicted_child) == (root, child) else 0
        top3 += 1 if root in order[:3] else 0
        entropy += _entropy(probabilities)
        fallbacks += 1 if confidence < fallback_threshold else 0
    classes = sum(len(paths) for paths in child_paths.values())
    epochs = getattr(router.root, "epochs", 1) if router.root else 1
    report = RouterReport(
        model="hierarchical",
        classes=classes,
        train_examples=len(train_vectors),
        dev_examples=len(dev_vectors),
        train_seconds=train_seconds,
        inference_seconds_per_query=inference,
        tokens_processed=tokens_processed * max(1, epochs),
        flops_estimate=6.0 * len(train_vectors) * dim * (len(root_paths) + classes) * epochs,
        flops_formula="6 * examples * dim * (root_classes + child_classes) * epochs",
        peak_memory_bytes=peak,
        top1_path_accuracy=top1 / max(1, len(dev_vectors)),
        top3_path_accuracy=top3 / max(1, len(dev_vectors)),
        mean_normalised_entropy=entropy / max(1, len(dev_vectors)),
        fallback_rate=fallbacks / max(1, len(dev_vectors)),
        extra={"epochs": epochs},
    )
    return router, report


def evaluate_router(
    router: Router,
    vectors: Sequence[Mapping[int, float]],
    labels: Sequence[int],
) -> dict[str, float]:
    top1 = top3 = 0
    for vector, label in zip(vectors, labels):
        probabilities = router.predict_proba(vector)
        order = sorted(range(len(probabilities)), key=lambda index: -probabilities[index])
        top1 += 1 if order and order[0] == label else 0
        top3 += 1 if label in order[:3] else 0
    return {
        "top1": top1 / max(1, len(vectors)),
        "top3": top3 / max(1, len(vectors)),
    }
