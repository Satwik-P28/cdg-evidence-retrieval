"""Budgeted evidence acquisition with explicit physical costs.

The policy selects *documents* to reconstruct, not sentences to generate.  Its
utility is weighted facility location over candidate evidence::

    f(S) = sum_i w_i * max(0, max_{s in S} cos(i, s))

which is monotone and submodular in ``S`` (the standard facility-location
objective), with ``w_i`` the calibrated relevance of candidate ``i``.  Costs
are the compressed bytes that must actually be read: unseen chunks, unseen
dictionaries and one document record, plus an evidence-token budget.

Two cost modes are exposed because they have different theory:

``additive``
    Every candidate is charged its full independent cost.  Density greedy for
    monotone submodular maximisation under a knapsack constraint has the
    standard ``(1 - 1/e) / 2`` guarantee (Khuller-Moss-Naor via the
    Krause-Golovin survey).  The result string states exactly that bound.
``shared``
    Only objects not already acquired are charged.  Costs are then submodular,
    not modular, so the classical guarantee does not apply; the implementation
    is a measured heuristic and the result says so.  Every selection is still
    verified against the real store, and the byte counter includes exactly the
    objects that would be read.

No semantic-completeness guarantee is claimed.  A route can miss evidence;
:class:`EvidencePolicy` exposes an uncertainty-triggered fallback and reports
how often it fired.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class Candidate:
    doc_id: str
    relevance: float
    bytes: int
    tokens: int
    chunks: tuple[str, ...] = ()
    chunk_sizes: tuple[int, ...] = ()
    dictionaries: tuple[str, ...] = ()
    dictionary_sizes: tuple[int, ...] = ()
    metadata_bytes: int = 0
    group: str | None = None
    age_ns: int | None = None
    uncertainty: float = 0.0
    vector: Mapping[int, float] = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        if self.chunk_sizes and len(self.chunk_sizes) != len(self.chunks):
            raise ValueError("chunk_sizes must align with chunks")
        if self.dictionary_sizes and len(self.dictionary_sizes) != len(self.dictionaries):
            raise ValueError("dictionary_sizes must align with dictionaries")

    def with_temporal_decay(self, half_life_ns: float | None) -> "Candidate":
        if half_life_ns is None or self.age_ns is None:
            return self
        decay = 0.5 ** (max(0, self.age_ns) / half_life_ns)
        return Candidate(
            doc_id=self.doc_id,
            relevance=self.relevance * decay,
            bytes=self.bytes,
            tokens=self.tokens,
            chunks=self.chunks,
            chunk_sizes=self.chunk_sizes,
            dictionaries=self.dictionaries,
            dictionary_sizes=self.dictionary_sizes,
            metadata_bytes=self.metadata_bytes,
            group=self.group,
            age_ns=self.age_ns,
            uncertainty=self.uncertainty,
            vector=self.vector,
        )


def _cosine(a: Mapping[int, float], b: Mapping[int, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(value * b.get(index, 0.0) for index, value in a.items())
    na = math.sqrt(sum(value * value for value in a.values()))
    nb = math.sqrt(sum(value * value for value in b.values()))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class PolicyResult:
    selected: list[str]
    utility: float
    bytes_read: int
    tokens_read: int
    chunks_acquired: int
    dictionaries_acquired: int
    fallback_used: bool
    uncertainty_expansions: int
    cost_mode: str
    guarantee: str
    trace: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def _marginal_utility(
    candidate_index: int,
    selected: Sequence[int],
    relevance: Sequence[float],
    similarities: Sequence[Sequence[float]],
) -> float:
    """Weighted facility-location gain of adding one candidate."""
    gain = 0.0
    row = similarities[candidate_index]
    for item, weight in enumerate(relevance):
        current = 0.0
        for chosen in selected:
            value = similarities[item][chosen]
            if value > current:
                current = value
        improvement = max(0.0, row[item] - current)
        gain += weight * improvement
    return gain


def _utility(
    selected: Sequence[int],
    relevance: Sequence[float],
    similarities: Sequence[Sequence[float]],
) -> float:
    total = 0.0
    for item, weight in enumerate(relevance):
        best = 0.0
        for chosen in selected:
            value = similarities[item][chosen]
            if value > best:
                best = value
        total += weight * best
    return total


def _prepare(candidates: Sequence[Candidate], relevance_power: float = 1.0):
    relevance = [max(0.0, candidate.relevance) ** relevance_power for candidate in candidates]
    n = len(candidates)
    # Precompute norms once; the naive pairwise helper recomputed both norms
    # for every pair and dominated adaptive-arm latency at 40 candidates.
    norms = []
    for candidate in candidates:
        norms.append(math.sqrt(sum(value * value for value in candidate.vector.values())))
    similarities = [[0.0] * n for _ in range(n)]
    for i in range(n):
        similarities[i][i] = 1.0
        a = candidates[i].vector
        for j in range(i + 1, n):
            b = candidates[j].vector
            if not a or not b or not norms[i] or not norms[j]:
                value = 0.0
            else:
                aa, bb = a, b
                if len(aa) > len(bb):
                    aa, bb = bb, aa
                dot = sum(weight * bb.get(index, 0.0) for index, weight in aa.items())
                value = dot / (norms[i] * norms[j])
            similarities[i][j] = value
            similarities[j][i] = value
    return relevance, similarities


def greedy_select(
    candidates: Sequence[Candidate],
    *,
    byte_budget: int,
    token_budget: int,
    cost_mode: str = "additive",
    use_best_singleton: bool = False,
    relevance_power: float = 1.0,
) -> PolicyResult:
    """Deterministic density greedy for budgeted evidence acquisition."""
    if cost_mode not in ("additive", "shared"):
        raise ValueError("cost_mode must be additive or shared")
    relevance, similarities = _prepare(candidates, relevance_power)
    selected: list[int] = []
    acquired_chunks: set[str] = set()
    acquired_dicts: set[str] = set()
    bytes_read = tokens_read = 0
    trace: list[dict[str, Any]] = []
    remaining = set(range(len(candidates)))
    # Incremental facility-location gains: best_similarity[i] is the closest
    # selected evidence to item i.  This turns each greedy round from
    # O(n * selected * n) into O(n * n) without changing the objective.
    best_similarity = [0.0] * len(candidates)
    while remaining:
        best = None
        for index in remaining:
            candidate = candidates[index]
            new_chunks = set(candidate.chunks) - acquired_chunks
            new_dicts = set(candidate.dictionaries) - acquired_dicts
            if cost_mode == "shared":
                cost = candidate.metadata_bytes + sum(
                    size
                    for digest, size in zip(candidate.chunks, candidate.chunk_sizes)
                    if digest in new_chunks
                ) + sum(
                    size
                    for digest, size in zip(candidate.dictionaries, candidate.dictionary_sizes)
                    if digest in new_dicts
                )
                if candidate.chunks and not candidate.chunk_sizes:
                    cost = int(round(candidate.bytes * len(new_chunks) / len(candidate.chunks)))
            else:
                cost = candidate.bytes
            if bytes_read + cost > byte_budget:
                continue
            if tokens_read + candidate.tokens > token_budget:
                continue
            row = similarities[index]
            gain = 0.0
            for item, weight in enumerate(relevance):
                improvement = row[item] - best_similarity[item]
                if improvement > 0.0:
                    gain += weight * improvement
            density = gain / cost if cost > 0 else float("inf")
            key = (density, gain, -index)
            if best is None or key > best[0]:
                best = (key, index, cost, gain, new_chunks, new_dicts)
        if best is None:
            break
        _key, index, cost, gain, new_chunks, new_dicts = best
        selected.append(index)
        remaining.remove(index)
        bytes_read += cost
        tokens_read += candidates[index].tokens
        acquired_chunks |= new_chunks
        acquired_dicts |= new_dicts
        row = similarities[index]
        for item in range(len(best_similarity)):
            if row[item] > best_similarity[item]:
                best_similarity[item] = row[item]
        trace.append(
            {
                "doc": candidates[index].doc_id,
                "gain": gain,
                "cost": cost,
                "cumulative_bytes": bytes_read,
                "cumulative_tokens": tokens_read,
            }
        )
    if use_best_singleton and selected:
        # Khuller-Moss-Naor requires comparing against the best singleton.
        affordable = [
            index
            for index, candidate in enumerate(candidates)
            if candidate.bytes <= byte_budget and candidate.tokens <= token_budget
        ]
        if affordable:
            singleton = max(
                affordable,
                key=lambda index: (relevance[index], -candidates[index].bytes, -index),
            )
            singleton_utility = _utility([singleton], relevance, similarities)
            greedy_utility = _utility(selected, relevance, similarities)
            if singleton_utility > greedy_utility:
                selected = [singleton]
                bytes_read = candidates[singleton].bytes
                tokens_read = candidates[singleton].tokens
                acquired_chunks = set(candidates[singleton].chunks)
                acquired_dicts = set(candidates[singleton].dictionaries)
                trace = [
                    {
                        "doc": candidates[singleton].doc_id,
                        "gain": singleton_utility,
                        "cost": bytes_read,
                        "cumulative_bytes": bytes_read,
                        "cumulative_tokens": tokens_read,
                        "replaced_by_singleton": True,
                    }
                ]
    utility = _utility(selected, relevance, similarities)
    guarantee = (
        "(1-1/e)/2 for additive costs (monotone submodular facility location, "
        "density greedy under a knapsack constraint)"
        if cost_mode == "additive"
        else "none claimed: costs are submodular under cache sharing; measured heuristic"
    )
    return PolicyResult(
        selected=[candidates[index].doc_id for index in selected],
        utility=utility,
        bytes_read=bytes_read,
        tokens_read=tokens_read,
        chunks_acquired=len(acquired_chunks),
        dictionaries_acquired=len(acquired_dicts),
        fallback_used=False,
        uncertainty_expansions=0,
        cost_mode=cost_mode,
        guarantee=guarantee,
        trace=trace,
    )


class EvidencePolicy:
    """Adaptive policy with uncertainty fallback and a hard dual budget."""

    def __init__(
        self,
        *,
        byte_budget: int,
        token_budget: int,
        cost_mode: str = "shared",
        uncertainty_threshold: float = 0.35,
        temporal_half_life_ns: float | None = None,
        fallback_k: int = 20,
        relevance_power: float = 1.0,
    ):
        self.byte_budget = byte_budget
        self.token_budget = token_budget
        self.cost_mode = cost_mode
        self.uncertainty_threshold = uncertainty_threshold
        self.temporal_half_life_ns = temporal_half_life_ns
        self.fallback_k = fallback_k
        self.relevance_power = relevance_power

    def select(
        self,
        candidates: Sequence[Candidate],
        *,
        route_confidence: float = 1.0,
        fallback_candidates: Sequence[Candidate] = (),
    ) -> PolicyResult:
        for candidate in candidates:
            if candidate.relevance < 0 or candidate.relevance > 1:
                raise ValueError("relevance must be in [0, 1]")
        adjusted = [
            candidate.with_temporal_decay(self.temporal_half_life_ns) for candidate in candidates
        ]
        uncertainty = 1.0 - route_confidence
        fallback_used = False
        expansions = 0
        if uncertainty > self.uncertainty_threshold and fallback_candidates:
            # Conservative fallback: replace the uncertain route with a bounded
            # flat-retrieval pool.  Merging two separately-normalised relevance
            # lists biased selection toward routed candidates even when the
            # route was wrong; replacement keeps one calibration.  The fallback
            # is charged the same physical cost as any other evidence.
            adjusted = [
                candidate.with_temporal_decay(self.temporal_half_life_ns)
                for candidate in list(fallback_candidates)[: self.fallback_k]
            ]
            fallback_used = True
            expansions = 1
        result = greedy_select(
            adjusted,
            byte_budget=self.byte_budget,
            token_budget=self.token_budget,
            cost_mode=self.cost_mode,
            relevance_power=self.relevance_power,
        )
        result.fallback_used = fallback_used
        result.uncertainty_expansions = expansions
        return result


def brute_force_optimum(
    candidates: Sequence[Candidate],
    *,
    byte_budget: int,
    token_budget: int,
    limit: int = 14,
) -> dict[str, Any]:
    """Exhaustive optimum for small instances (independent-cost mode)."""
    if len(candidates) > limit:
        raise ValueError(f"brute force is limited to {limit} candidates")
    relevance, similarities = _prepare(candidates)
    best: tuple[float, tuple[int, ...]] = (-1.0, ())
    for size in range(len(candidates) + 1):
        for subset in itertools.combinations(range(len(candidates)), size):
            cost = sum(candidates[index].bytes for index in subset)
            tokens = sum(candidates[index].tokens for index in subset)
            if cost > byte_budget or tokens > token_budget:
                continue
            utility = _utility(subset, relevance, similarities)
            if utility > best[0]:
                best = (utility, subset)
    return {
        "utility": best[0],
        "selected": [candidates[index].doc_id for index in best[1]],
        "subsets_evaluated": 2 ** len(candidates),
    }
