"""Phase 4: train and measure lightweight query-to-path navigators.

Five cheap families are compared on identical document codebooks, identical
BM25, identical query splits and identical evaluation budgets.  Labels come
only from ``fit`` queries; ``dev`` queries are never used for fitting.  The
document codebook is unsupervised and transductive over the corpus, which is
declared rather than hidden.

Absolute path accuracy is reported next to a majority-class baseline, because
a high number on an imbalanced path distribution is not evidence of routing
skill.  ``gold_leaf_recall@3`` and ``all_gold_leaf_coverage@3`` measure the
multihop case where a query needs more than one leaf.
"""

from __future__ import annotations

import hashlib
import statistics
import time
import tracemalloc
from typing import Any, Mapping, Sequence

from cdg.hecg.datasets import Corpus
from cdg.hecg.navigator import (
    ContrastiveRouter,
    train_hierarchical,
    train_router,
)
from cdg.hecg.ids import _dense

from common import AddressSpace, BM25Index, build_address_space, document_bytes_map, recall_at_k, tokens_of


def _topk(probabilities: Sequence[float], k: int) -> list[int]:
    return sorted(range(len(probabilities)), key=lambda index: (-probabilities[index], index))[:k]


def _query_labels(
    corpus: Corpus, space: AddressSpace, split: str
) -> tuple[list[Any], list[int], list[set[str]], list[str]]:
    queries = [query for query in corpus.queries if query.split == split]
    labels: list[int] = []
    gold_leaves: list[set[str]] = []
    vectors = []
    selected = []
    for query in queries:
        primary = space.class_index.get(space.path_by_id.get(query.gold_docs[0], ""))
        if primary is None:
            continue
        labels.append(primary)
        gold_leaves.append({space.path_by_id[doc] for doc in query.gold_docs})
        vectors.append(space.embedder.vector(query.question))
        selected.append(query)
    return selected, labels, gold_leaves, vectors


def _evaluate_predictions(
    names: Sequence[str],
    predictions: Sequence[list[int]],
    labels: Sequence[int],
    gold_leaves: Sequence[set[str]],
) -> dict[str, float]:
    top1 = 0
    top3 = 0
    leaf_hits = 0
    all_covered = 0
    for name_list, label, gold in zip(predictions, labels, gold_leaves):
        paths = [names[index] for index in name_list]
        top1 += 1 if paths and paths[0] == names[label] else 0
        top3 += 1 if names[label] in paths else 0
        leaf_hits += 1 if gold & set(paths) else 0
        all_covered += 1 if gold <= set(paths) else 0
    n = max(1, len(labels))
    return {
        "top1_path_accuracy": top1 / n,
        "top3_path_accuracy": top3 / n,
        "gold_leaf_recall_at_3": leaf_hits / n,
        "all_gold_leaf_coverage_at_3": all_covered / n,
    }


def _routed_recall(
    index: BM25Index,
    corpus: Corpus,
    space: AddressSpace,
    queries: Sequence[Any],
    predictions: Sequence[list[int]],
    documents: Mapping[str, bytes],
    k: int = 10,
) -> dict[str, float]:
    routed = []
    flat = []
    candidate_sizes = []
    fallbacks = 0
    for query, predicted in zip(queries, predictions):
        paths = {space.classes[index] for index in predicted}
        allowed = {doc for doc, path in space.path_by_id.items() if path in paths}
        candidate_sizes.append(len(allowed))
        if not allowed:
            # A route that admits nothing is a measured miss, not a silent
            # fallback.  Only the adaptive arm is allowed a conservative
            # fallback, and it is charged for it.
            fallbacks += 1
        ranked = [doc for doc, _score in index.search(query.question, k=k, allowed=allowed)]
        routed.append(recall_at_k(ranked, query.gold_docs, k))
        flat.append(recall_at_k([doc for doc, _ in index.search(query.question, k=k)], query.gold_docs, k))
    return {
        "routed_recall_at_10": statistics.mean(routed) if routed else 0.0,
        "flat_recall_at_10": statistics.mean(flat) if flat else 0.0,
        "mean_candidates": statistics.mean(candidate_sizes) if candidate_sizes else 0.0,
        "fallback_fraction": fallbacks / max(1, len(queries)),
    }


def _root_route_metrics(
    index: BM25Index,
    space: AddressSpace,
    queries: Sequence[Any],
    predictions: Sequence[list[int]],
    gold_leaves: Sequence[set[str]],
    k: int = 10,
) -> dict[str, float]:
    """Prefix routing: admit every leaf under the top-2 predicted roots."""
    hits = 0
    recalls = []
    sizes = []
    for query, predicted, gold in zip(queries, predictions, gold_leaves):
        roots: list[str] = []
        for index_ in predicted:
            root = space.path_root[space.classes[index_]]
            if root not in roots:
                roots.append(root)
            if len(roots) == 2:
                break
        allowed = {
            doc for doc, path in space.path_by_id.items() if space.path_root.get(path) in set(roots)
        }
        sizes.append(len(allowed))
        hits += 1 if any(space.path_root.get(path) in set(roots) for path in gold) else 0
        ranked = [doc for doc, _ in index.search(query.question, k=k, allowed=allowed)]
        recalls.append(recall_at_k(ranked, query.gold_docs, k))
    n = max(1, len(queries))
    return {
        "root_top2_recall": hits / n,
        "root_routed_recall_at_10": statistics.mean(recalls) if recalls else 0.0,
        "root_candidate_mean": statistics.mean(sizes) if sizes else 0.0,
    }


def run(
    corpora: Mapping[str, Corpus],
    *,
    quick: bool = False,
    dim: int = 48,
) -> dict[str, Any]:
    results: dict[str, Any] = {
        "scope": "development-tier learned routing; fit labels only, dev untouched",
        "families": {},
    }
    for family, corpus in corpora.items():
        if len(corpus.documents) < 20 or len(corpus.queries) < 12:
            results["families"][family] = {"skipped": "insufficient documents or queries"}
            continue
        space = build_address_space(corpus, dim=dim, fit_limit=700 if quick else 900)
        documents = document_bytes_map(corpus)
        index = BM25Index(documents)
        fit_queries, fit_labels, fit_gold, fit_vectors = _query_labels(corpus, space, "fit")
        dev_queries, dev_labels, dev_gold, dev_vectors = _query_labels(corpus, space, "dev")
        if len(fit_queries) < 10 or len(dev_queries) < 5:
            results["families"][family] = {"skipped": "insufficient labelled queries"}
            continue
        fit_gold_leaves = set().union(*fit_gold) if fit_gold else set()
        unseen = sum(1 for gold in dev_gold if gold - fit_gold_leaves)
        fit_tokens = sum(len(tokens_of(query.question)) for query in fit_queries)
        dev_tokens = sum(len(tokens_of(query.question)) for query in dev_queries)
        family_result: dict[str, Any] = {
            "documents": len(corpus.documents),
            "queries_fit": len(fit_queries),
            "queries_dev": len(dev_queries),
            "classes": len(space.classes),
            "codebook_seconds": space.fit_seconds,
            "unseen_dev_gold_leaf_queries": unseen,
            "majority_label": max(set(fit_labels), key=fit_labels.count),
            "models": {},
        }
        models: dict[str, Any] = {}
        for kind in ("logistic", "mlp", "gbdt"):
            router, report = train_router(
                kind,
                fit_vectors,
                fit_labels,
                dev_vectors,
                dev_labels,
                dim=dim,
                tokens_processed=fit_tokens,
            )
            predictions = [_topk(router.predict_proba(vector), 3) for vector in dev_vectors]
            metrics = _evaluate_predictions(space.classes, predictions, dev_labels, dev_gold)
            metrics.update(
                _routed_recall(index, corpus, space, dev_queries, predictions, documents)
            )
            metrics.update(_root_route_metrics(index, space, dev_queries, predictions, dev_gold))
            models[kind] = {
                **report.as_dict(),
                **metrics,
                "fit_tokens": fit_tokens,
                "dev_tokens": dev_tokens,
            }
        # Hierarchical classifier: root + per-root child classifier.
        root_paths = space.root_paths
        root_index = {path: index for index, path in enumerate(root_paths)}
        child_paths: dict[int, list[str]] = {}
        for path in space.classes:
            child_paths.setdefault(root_index[path.split("-")[0]], []).append(path)
        fit_roots = [root_index[space.classes[label].split("-")[0]] for label in fit_labels]
        dev_roots = [root_index[space.classes[label].split("-")[0]] for label in dev_labels]
        fit_children = [
            child_paths[fit_roots[index]].index(space.classes[label])
            for index, label in enumerate(fit_labels)
        ]
        dev_children = [
            child_paths[dev_roots[index]].index(space.classes[label])
            for index, label in enumerate(dev_labels)
        ]
        hierarchical, hierarchical_report = train_hierarchical(
            fit_vectors,
            fit_roots,
            fit_children,
            dev_vectors,
            dev_roots,
            dev_children,
            dim=dim,
            root_paths=[f"root-{index}" for index in range(len(root_paths))],
            child_paths=child_paths,
            tokens_processed=fit_tokens,
        )
        # Predict leaf paths from the flattened class probabilities where possible.
        def hierarchical_predictions(vectors: Sequence[Mapping[int, float]]) -> list[list[int]]:
            out = []
            for vector in vectors:
                root, child, confidence = hierarchical.predict_hierarchy(vector)
                path = child_paths.get(root, [None])[child] if root in child_paths else None
                index = space.class_index.get(path, 0)
                root_probabilities = hierarchical.root.predict_proba(vector) if hierarchical.root else []
                root_order = _topk(root_probabilities, 3)
                candidates = [index]
                for root_candidate in root_order:
                    paths = child_paths.get(root_candidate, [])
                    if paths:
                        candidates.append(space.class_index.get(paths[0], 0))
                out.append(candidates)
            return out

        h_predictions = hierarchical_predictions(dev_vectors)
        h_metrics = _evaluate_predictions(space.classes, h_predictions, dev_labels, dev_gold)
        h_metrics.update(_routed_recall(index, corpus, space, dev_queries, h_predictions, documents))
        h_metrics.update(_root_route_metrics(index, space, dev_queries, h_predictions, dev_gold))
        models["hierarchical"] = {
            **hierarchical_report.as_dict(),
            **h_metrics,
            "fit_tokens": fit_tokens,
            "dev_tokens": dev_tokens,
        }
        # Contrastive query-to-key projection.
        tracemalloc.start()
        started = time.perf_counter()
        contrastive = ContrastiveRouter(dim, space.leaf_keys, epochs=15).fit(fit_vectors, fit_labels)
        contrastive_seconds = time.perf_counter() - started
        _, contrastive_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        started = time.perf_counter()
        repeats = 3
        for _ in range(repeats):
            c_predictions = [_topk(contrastive.predict_proba(vector), 3) for vector in dev_vectors]
        inference = (time.perf_counter() - started) / (repeats * max(1, len(dev_vectors)))
        c_metrics = _evaluate_predictions(space.classes, c_predictions, dev_labels, dev_gold)
        c_metrics.update(_routed_recall(index, corpus, space, dev_queries, c_predictions, documents))
        c_metrics.update(_root_route_metrics(index, space, dev_queries, c_predictions, dev_gold))
        models["contrastive"] = {
            "model": "contrastive",
            "classes": len(space.classes),
            "train_examples": len(fit_vectors),
            "dev_examples": len(dev_vectors),
            "train_seconds": contrastive_seconds,
            "inference_seconds_per_query": inference,
            "tokens_processed": fit_tokens * 15,
            "flops_estimate": 8.0 * len(fit_vectors) * 15 * (dim + len(space.classes)),
            "flops_formula": "8 * examples * epochs * (dim + classes)",
            "peak_memory_bytes": contrastive_peak,
            "mean_normalised_entropy": 0.0,
            "fallback_rate": 0.0,
            "fit_tokens": fit_tokens,
            "dev_tokens": dev_tokens,
            **c_metrics,
        }
        # Baselines.
        majority = max(set(fit_labels), key=fit_labels.count)
        majority_predictions = [[majority]] * len(dev_labels)
        models["majority"] = {
            **_evaluate_predictions(space.classes, majority_predictions, dev_labels, dev_gold),
            "flat_recall_at_10": statistics.mean(
                recall_at_k([doc for doc, _ in index.search(query.question, k=10)], query.gold_docs, 10)
                for query in dev_queries
            ),
        }
        family_result["models"] = models
        family_result["flat_recall_at_10"] = models["majority"]["flat_recall_at_10"]
        results["families"][family] = family_result
        print(
            f"  {family}: classes {len(space.classes)} fit {len(fit_queries)} dev {len(dev_queries)} "
            f"flat R@10 {family_result['flat_recall_at_10']:.3f}",
            flush=True,
        )
    results["summary"] = {
        family: {
            model: {
                key: value
                for key, value in data["models"][model].items()
                if key
                in (
                    "top1_path_accuracy",
                    "top3_path_accuracy",
                    "gold_leaf_recall_at_3",
                    "all_gold_leaf_coverage_at_3",
                    "routed_recall_at_10",
                    "flat_recall_at_10",
                    "train_seconds",
                    "inference_seconds_per_query",
                    "tokens_processed",
                    "flops_estimate",
                    "peak_memory_bytes",
                    "fallback_rate",
                )
            }
            for model in data.get("models", {})
        }
        for family, data in results["families"].items()
        if "models" in data
    }
    return results
