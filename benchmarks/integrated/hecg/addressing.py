"""Phase 3: identifier systems compared on cost, routing and stability.

Four identifier families are measured on the same documents:

``random``        deterministic 128-bit hash identifiers (control).
``lexical``       normalized title path plus a short hash suffix.
``hierarchical``  two-level k-means path over hashed TF-IDF embeddings.
``learned``       hierarchical path plus a product-quantised residual code.

Identifier length is measured with a real tokenizer (``tiktoken/cl100k_base``
when available; otherwise the artifact records ``utf8-proxy``).  Stability is
measured both with a frozen codebook (old identifiers must not change) and
with a full refit (how much churn an incremental corpus update causes).
"""

from __future__ import annotations

import hashlib
import math
import statistics
from typing import Any, Mapping, Sequence

from cdg.hecg.datasets import Corpus
from cdg.hecg.ids import (
    HashedTfidfEmbedder,
    HierarchicalSemanticIds,
    ProductQuantizer,
    ResidualVectorQuantizer,
    _cosine,
    _dense,
    count_identifier_tokens,
    lexical_identifier,
    random_identifier,
    silhouette_score,
)


def _hash_order(items: Sequence[Any], size: int) -> list[Any]:
    return sorted(
        items, key=lambda item: hashlib.sha256(str(item).encode()).hexdigest()
    )[:size]


def _token_stats(identifiers: Sequence[str]) -> dict[str, Any]:
    measured = [count_identifier_tokens(identifier) for identifier in identifiers]
    tokens = [item["tokens"] for item in measured]
    bytes_ = [item["bytes"] for item in measured]
    ordered = sorted(tokens)
    return {
        "tokenizer": measured[0]["tokenizer"] if measured else "unavailable",
        "tokens_mean": statistics.mean(tokens) if tokens else 0.0,
        "tokens_p50": ordered[len(ordered) // 2] if ordered else 0,
        "tokens_p95": ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))] if ordered else 0,
        "bytes_mean": statistics.mean(bytes_) if bytes_ else 0.0,
        "unique": len(set(identifiers)),
    }


def _prefix_stats(paths: Sequence[str]) -> list[dict[str, Any]]:
    groups: dict[str, list[str]] = {}
    for path in paths:
        groups.setdefault(path.split("-")[0], []).append(path)
    stats = []
    for prefix, members in sorted(groups.items()):
        counts: dict[str, int] = {}
        for path in members:
            counts[path] = counts.get(path, 0) + 1
        stats.append(
            {
                "prefix": prefix,
                "documents": len(members),
                "distinct_leaves": len(counts),
                "dominant_fraction": max(counts.values()) / len(members),
            }
        )
    return stats


def _neighbourhood_purity(
    vectors: Sequence[Mapping[int, float]], paths: Sequence[str], sample_size: int = 200
) -> dict[str, float]:
    if len(vectors) < 4:
        return {"purity": 0.0, "chance": 0.0, "lift": 0.0, "sample": 0}
    indices = sorted(
        range(len(vectors)),
        key=lambda index: hashlib.sha256(str(index).encode()).hexdigest(),
    )[: min(sample_size, len(vectors))]
    roots = [path.split("-")[0] for path in paths]
    same = 0
    total = 0
    for index in indices:
        best, best_similarity = -1, -2.0
        for other in indices:
            if other == index:
                continue
            similarity = _cosine(vectors[index], vectors[other])
            if similarity > best_similarity:
                best, best_similarity = other, similarity
        if best >= 0:
            total += 1
            same += 1 if roots[index] == roots[best] else 0
    counts: dict[str, int] = {}
    for root in roots:
        counts[root] = counts.get(root, 0) + 1
    chance = sum((count / len(roots)) ** 2 for count in counts.values())
    purity = same / total if total else 0.0
    return {
        "purity": purity,
        "chance": chance,
        "lift": purity - chance,
        "sample": total,
    }


def run(
    corpora: Mapping[str, Corpus],
    *,
    quick: bool = False,
    fit_limit: int = 900,
) -> dict[str, Any]:
    results: dict[str, Any] = {
        "scope": "development-tier identifier measurement; transductive document clustering, no query labels",
        "families": {},
    }
    for family, corpus in corpora.items():
        documents = corpus.documents
        if len(documents) < 12:
            continue
        dim = 48
        embedder = HashedTfidfEmbedder(dim)
        vectors = embedder.fit_transform([document.source for document in documents])
        vector_by_id = {
            document.evidence_id: vector for document, vector in zip(documents, vectors)
        }
        dense_by_id = {
            document.evidence_id: _dense(vector, dim)
            for document, vector in zip(documents, vectors)
        }
        ordered = sorted(
            documents, key=lambda document: hashlib.sha256(document.evidence_id.encode()).hexdigest()
        )
        sample = ordered[: min(fit_limit, len(ordered))]
        codebook = HierarchicalSemanticIds(level1=min(12, len(sample)), level2=8, dim=dim).fit(
            [document.evidence_id for document in sample], [document.source for document in sample]
        )
        path_by_id = {
            document.evidence_id: codebook.encode_vector(vector_by_id[document.evidence_id])
            for document in documents
        }
        paths = [path_by_id[document.evidence_id] for document in documents]
        root_labels = [int(path.split("-")[0], 32) for path in paths]
        sample_vectors = [dense_by_id[document.evidence_id] for document in sample]

        pq = ProductQuantizer(dim, subspaces=4, codes=8).fit(sample_vectors)
        rvq = ResidualVectorQuantizer(dim, coarse=8, fine=8).fit(sample_vectors)
        pq_codes = [pq.encode(dense_by_id[document.evidence_id]) for document in documents]
        rvq_codes = [rvq.encode(dense_by_id[document.evidence_id]) for document in documents]

        identifiers = {
            "random": [random_identifier(document.evidence_id) for document in documents],
            "lexical": [lexical_identifier(document.title) for document in documents],
            "hierarchical": paths,
            "learned_pq": [f"{path}-{code}" for path, code in zip(paths, pq_codes)],
            "learned_rvq": [f"{path}-{code}" for path, code in zip(paths, rvq_codes)],
            "evidence_sha256": [document.evidence_id for document in documents],
        }
        systems: dict[str, Any] = {}
        for name, values in identifiers.items():
            systems[name] = _token_stats(values)
            if name in ("hierarchical", "learned_pq", "learned_rvq"):
                systems[name]["prefix_stats"] = _prefix_stats(paths)
        purity = _neighbourhood_purity(vectors, paths)
        silhouette = silhouette_score(vectors, root_labels)

        # Stability: frozen codebook vs full refit.
        stability: dict[str, Any] = {}
        if len(ordered) >= 40:
            holdout = ordered[-max(4, len(ordered) // 10) :]
            fit_part = ordered[: -len(holdout)]
            frozen = HierarchicalSemanticIds(level1=min(12, len(fit_part)), level2=8, dim=dim).fit(
                [document.evidence_id for document in fit_part[:fit_limit]],
                [document.source for document in fit_part[:fit_limit]],
            )
            frozen_paths = {
                document.evidence_id: frozen.encode_vector(vector_by_id[document.evidence_id])
                for document in fit_part
            }
            # Refit on the old corpus *plus* the held-out tail.  Using the
            # same capped prefix as the frozen fit made every doc look stable
            # whenever the corpus exceeded fit_limit, which hid the churn the
            # endpoint is meant to measure.
            refit = HierarchicalSemanticIds(level1=min(12, len(ordered)), level2=8, dim=dim).fit(
                [document.evidence_id for document in ordered],
                [document.source for document in ordered],
            )
            refit_paths = {
                document.evidence_id: refit.encode_vector(vector_by_id[document.evidence_id])
                for document in fit_part
            }
            unchanged = sum(
                1 for doc_id, path in frozen_paths.items() if refit_paths.get(doc_id) == path
            )
            frozen_vocabulary = set(frozen_paths.values())
            new_paths = [frozen.encode_vector(vector_by_id[document.evidence_id]) for document in holdout]
            stability = {
                "frozen_documents": len(fit_part),
                "holdout_documents": len(holdout),
                "unchanged_after_refit_fraction": unchanged / max(1, len(fit_part)),
                "holdout_assigned_to_existing_prefix": sum(
                    1 for path in new_paths if path in frozen_vocabulary
                )
                / max(1, len(new_paths)),
                "unique_prefixes_before": len(frozen_vocabulary),
                "unique_prefixes_after": len(set(refit_paths.values()) | set(new_paths)),
            }

        results["families"][family] = {
            "documents": len(documents),
            "dimensions": dim,
            "codebook": {
                "fit_documents": len(sample),
                "documents": len(documents),
                "unique_paths": len(set(paths)),
                "paths_per_document": len(set(paths)) / max(1, len(documents)),
                "collision_rate": 1.0 - len(set(paths)) / max(1, len(documents)),
                "silhouette": silhouette,
                "neighbourhood": purity,
            },
            "systems": systems,
            "quantisation": {
                "pq_mse": pq.mse(sample_vectors),
                "rvq_mse": rvq.mse(sample_vectors),
                "pq_code_tokens": _token_stats(pq_codes),
                "rvq_code_tokens": _token_stats(rvq_codes),
            },
            "stability": stability,
        }
        print(f"  {family}: {len(documents)} docs, {len(set(paths))} paths, purity {purity['purity']:.3f}", flush=True)
    results["summary"] = {
        "semantic_path_tokens_vs_hex": {
            family: {
                "hierarchical_tokens": data["systems"]["hierarchical"]["tokens_mean"],
                "evidence_tokens": data["systems"]["evidence_sha256"]["tokens_mean"],
                "reduction": 1.0
                - data["systems"]["hierarchical"]["tokens_mean"]
                / data["systems"]["evidence_sha256"]["tokens_mean"],
            }
            for family, data in results["families"].items()
        },
        "refit_churn": {
            family: data.get("stability", {}).get("unchanged_after_refit_fraction")
            for family, data in results["families"].items()
        },
    }
    return results
