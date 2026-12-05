"""Phases 5 and 8: end-to-end evidence retrieval ablations A-F.

All arms use the same BM25 implementation, the same top-10 evidence budget
(except the adaptive arm, which additionally obeys a logical byte and token
budget), the same gold labels and the same exact-span verification.  Latency is
in-process, warm-cache, repeated with rotated arm order; it is not device I/O.

Arms
----
A  flat uncompressed BM25 pack (no reader; reader budget is zero).
B  flat independent-Zstandard BM25 pack (the strong compressed baseline).
C  hierarchical compressed RAG with title-order term-union routing.
D  hierarchical RAG with semantic centroid routing.
E  hierarchical RAG with a learned logistic query-to-path router.
F  full adaptive HECG: learned routing + cost-aware evidence policy with
   shared chunk/dictionary costs, uncertainty fallback and dual budgets.

Reader models are absent, so answer EM/F1 and unsupported-claim rate are
reported as ``not_measured`` rather than invented.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from cdg.hecg.datasets import Corpus
from cdg.hecg.ids import _cosine
from cdg.hecg.navigator import LogisticRouter
from cdg.hecg.policy import Candidate, EvidencePolicy

from common import (
    AddressSpace,
    BM25Index,
    BuiltArm,
    build_address_space,
    build_arm,
    cluster_of,
    document_bytes_map,
    exact_span_check,
    percentile,
    recall_at_k,
    tokens_of,
    address_model_bytes,
    bm25_index_bytes,
    bootstrap_cluster_mean_difference,
    bootstrap_cluster_median_ratio,
)

ARMS = ("A_raw", "B_independent", "C_lexical_route", "D_semantic_route", "E_learned_route", "F_adaptive")


def _lexical_groups(corpus: Corpus, size: int = 16) -> tuple[dict[str, set[str]], dict[str, int], list[str]]:
    ordered = sorted(corpus.documents, key=lambda document: (document.title.casefold(), document.evidence_id))
    groups: dict[str, set[str]] = {}
    group_of: dict[str, int] = {}
    for index in range(0, len(ordered), size):
        group_id = f"lex-{index // size:05d}"
        members = ordered[index : index + size]
        terms: set[str] = set()
        for document in members:
            group_of[document.evidence_id] = index // size
            terms.update(tokens_of(document.source.decode("utf-8", errors="ignore")))
            terms.update(tokens_of(document.title.casefold()))
        groups[group_id] = terms
    names = sorted(groups)
    return groups, group_of, names


def _lexical_route(
    query: str,
    names: Sequence[str],
    groups: Mapping[str, set[str]],
    idf: Mapping[str, float],
    beam: int = 4,
) -> tuple[set[str], list[str]]:
    terms = set(tokens_of(query))
    scored = []
    for name in names:
        score = sum(idf.get(term, 0.0) for term in terms & groups[name])
        scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return {name for _score, name in scored[:beam]}, [name for _score, name in scored[:beam]]


def _semantic_route(
    vector: Mapping[int, float],
    space: AddressSpace,
    k: int = 2,
    docs_by_root: Mapping[str, set[str]] | None = None,
) -> tuple[set[str], list[str], float]:
    """Prefix routing: score root codebooks, then admit every leaf below them.

    Leaf-level top-k routing was measured first and admitted too few documents
    (about 3/96 of the corpus for a top-3 leaf set), so a single wrong child
    made recall collapse.  The hierarchy's coarse prefix is the useful routing
    unit; child codes stay available for ranking inside the chosen roots.
    """
    scores = []
    for root, key in zip(space.root_paths, space.root_keys):
        scores.append((_cosine(vector, {index: value for index, value in enumerate(key) if value}), root))
    scores.sort(key=lambda item: (-item[0], item[1]))
    chosen = [root for _score, root in scores[:k]]
    if docs_by_root is not None:
        allowed = set().union(*(docs_by_root.get(root, set()) for root in chosen)) if chosen else set()
    else:
        chosen_set = set(chosen)
        allowed = {
            doc for doc, path in space.path_by_id.items() if space.path_root.get(path) in chosen_set
        }
    confidence = max(0.0, min(1.0, scores[0][0])) if scores else 0.0
    return allowed, chosen, confidence


def _candidate_for(
    doc_id: str,
    relevance: float,
    template: Mapping[str, Any],
    vector: Mapping[int, float],
    uncertainty: float,
) -> Candidate:
    return Candidate(
        doc_id=doc_id,
        relevance=max(0.0, min(1.0, relevance)),
        bytes=template["logical_bytes"],
        tokens=template["tokens"],
        chunks=template["chunks"],
        chunk_sizes=template["chunk_sizes"],
        dictionaries=template["dictionaries"],
        dictionary_sizes=template["dictionary_sizes"],
        metadata_bytes=template["metadata_bytes"],
        group=template["group"],
        uncertainty=uncertainty,
        vector=vector,
    )


def _normalise_scores(scored: Sequence[tuple[str, float]]) -> dict[str, float]:
    if not scored:
        return {}
    values = [score for _doc, score in scored]
    low, high = min(values), max(values)
    if high <= low:
        return {doc: 1.0 for doc, _ in scored}
    return {doc: (score - low) / (high - low) for doc, score in scored}


def _framed_bytes(kind, identifier, record, payload_bytes=0):
    metadata = json.dumps([kind, identifier, record], sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return 16 + len(metadata) + payload_bytes


def _dependency_template(store, doc_id, token_count):
    record = store.docs[doc_id]
    # These retrieval arms use whole-document layouts with deltas disabled.
    # Refuse an unsupported dependency contract rather than undercount it.
    if record.base is not None:
        raise ValueError("logical acquisition model does not support delta bases")
    deps = store.dependencies(doc_id)
    chunks = tuple(deps["chunks"])
    dictionaries = tuple(deps["dictionaries"])
    chunk_sizes = tuple(_framed_bytes("chunk", k, store.chunks[k].as_dict(),
                                     store.chunks[k].payload_length) for k in chunks)
    dictionary_sizes = tuple(_framed_bytes("dictionary", k, store.dictionaries[k].as_dict(),
                                          store.dictionaries[k].stored_length) for k in dictionaries)
    metadata_bytes = _framed_bytes("document", doc_id, {
        "generation": store.generation, "record": record.as_dict()})
    return {"logical_bytes": metadata_bytes + sum(chunk_sizes) + sum(dictionary_sizes),
            "tokens": token_count, "chunks": chunks, "chunk_sizes": chunk_sizes,
            "dictionaries": dictionaries, "dictionary_sizes": dictionary_sizes,
            "metadata_bytes": metadata_bytes, "group": record.group}


def _logical_union(templates):
    chunks, dictionaries = {}, {}
    records = 0
    for t in templates:
        records += t["metadata_bytes"]
        for keys, sizes, target in ((t["chunks"], t["chunk_sizes"], chunks),
                                    (t["dictionaries"], t["dictionary_sizes"], dictionaries)):
            for key, size in zip(keys, sizes, strict=True):
                if key in target and target[key] != size:
                    raise ValueError("inconsistent logical dependency size")
                target[key] = size
    return records + sum(chunks.values()) + sum(dictionaries.values())


def _read_arm(arm: BuiltArm, doc_ids: Sequence[str]) -> dict[str, Any]:
    arm.reset_stats()
    if len(set(doc_ids)) != len(doc_ids):
        raise ValueError("duplicate selected documents")
    if arm.store is not None:
        templates = [_dependency_template(arm.store, doc_id, 0) for doc_id in doc_ids]
        logical = _logical_union(templates)
        record_bytes = sum(t["metadata_bytes"] for t in templates)
        dictionary_ids = {k for t in templates for k in t["dictionaries"]}
        dictionary_bytes = sum(arm.store.dictionaries[k].stored_length for k in dictionary_ids)
        for doc_id in doc_ids:
            arm.get(doc_id)
    else:
        record_bytes = sum(_framed_bytes("raw", doc_id, {}) for doc_id in doc_ids)
        payload_bytes = sum(len(arm.get(doc_id)) for doc_id in doc_ids)
        logical = record_bytes + payload_bytes
        dictionary_bytes = 0
    # Decoder counters may include repeat reads; logical union charges each
    # framed object once per request, including dictionary closure.
    return {"warm_bytes": logical, "read_bytes": arm.bytes_read,
            "evidence_bytes": logical, "record_bytes": record_bytes,
            "decompressed_bytes": arm.decompressed_bytes, "dictionary_bytes": dictionary_bytes}


def _fts5_index(documents: Mapping[str, bytes], path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=OFF")
    connection.execute("PRAGMA synchronous=OFF")
    connection.execute("CREATE VIRTUAL TABLE fts USING fts5(id UNINDEXED, body, tokenize='unicode61')")
    connection.executemany(
        "INSERT INTO fts(id, body) VALUES (?, ?)",
        [
            (doc_id, documents[doc_id].decode("utf-8", errors="ignore"))
            for doc_id in sorted(documents)
        ],
    )
    connection.commit()
    return connection


def _fts_query(connection: sqlite3.Connection, query: str, k: int = 10) -> list[str]:
    terms = [term.replace('"', '""') for term in tokens_of(query)]
    if not terms:
        return []
    expression = " OR ".join(f'"{term}"' for term in terms)
    rows = connection.execute(
        "SELECT id FROM fts WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT ?",
        (expression, k),
    ).fetchall()
    return [row[0] for row in rows]


def run(
    corpora: Mapping[str, Corpus],
    *,
    quick: bool = False,
    dim: int = 48,
    repetitions: int = 3,
    top_k: int = 10,
    policy_bytes_per_doc: float = 3.0,
) -> dict[str, Any]:
    results: dict[str, Any] = {
        "scope": "development-tier, in-process warm-cache latency; no reader model",
        "arms": ARMS,
        "top_k": top_k,
        "families": {},
    }
    for family, corpus in corpora.items():
        if len(corpus.documents) < 20 or len(corpus.queries) < 10:
            results["families"][family] = {"skipped": "insufficient documents or queries"}
            continue
        documents = document_bytes_map(corpus)
        index = BM25Index(documents)
        space = build_address_space(corpus, dim=dim, fit_limit=700 if quick else 900)
        groups, group_of, group_names = _lexical_groups(corpus)
        lexical_store = build_arm(
            "hierarchical_semantic",
            corpus,
            {document.evidence_id: f"lex/{group_of[document.evidence_id]}" for document in corpus.documents},
        )
        semantic_store = build_arm("hierarchical_semantic", corpus, space.path_by_id)
        raw_arm = build_arm("raw", corpus)
        independent_arm = build_arm("independent", corpus)
        # Physical candidate templates and token counts are query-independent.
        # Building them once removes repeated tokenisation and dependency walks
        # from every selection, so the measured F latency is routing/policy
        # work rather than an avoidable implementation artifact.
        document_tokens = {
            doc_id: tokens_of(source.decode("utf-8", errors="ignore"))
            for doc_id, source in documents.items()
        }
        candidate_templates: dict[str, dict[str, Any]] = {}
        for doc_id, source in documents.items():
            candidate_templates[doc_id] = _dependency_template(
                semantic_store.store, doc_id, len(document_tokens[doc_id]))
        docs_by_root: dict[str, set[str]] = {root: set() for root in space.root_paths}
        for doc_id, path in space.path_by_id.items():
            docs_by_root.setdefault(space.path_root.get(path, ""), set()).add(doc_id)
        arms: dict[str, BuiltArm] = {
            "A_raw": raw_arm,
            "B_independent": independent_arm,
            "C_lexical_route": lexical_store,
            "D_semantic_route": semantic_store,
            "E_learned_route": semantic_store,
            "F_adaptive": semantic_store,
        }
        median_doc_tokens = statistics.median(len(tokens) for tokens in document_tokens.values())
        median_doc_bytes = statistics.median(len(document) for document in documents.values())
        policy = EvidencePolicy(
            byte_budget=int(max(1, top_k * median_doc_bytes * policy_bytes_per_doc)),
            token_budget=int(max(1, top_k * statistics.mean(len(tokens) for tokens in document_tokens.values()))),
            cost_mode="shared",
            uncertainty_threshold=0.35,
            fallback_k=20,
            relevance_power=2.0,
            max_items=top_k,
        )
        dev_queries = [query for query in corpus.queries if query.split == "dev"]
        fit_queries = [query for query in corpus.queries if query.split == "fit"]
        dev_queries = dev_queries[: (30 if quick else 120)]
        if len(dev_queries) < 5:
            results["families"][family] = {"skipped": "insufficient dev queries"}
            continue
        # Learned root router (fit only).  Predicting a coarse prefix keeps
        # the candidate set large enough for multihop questions; leaf codes are
        # used for identification and ranking, not as the routing label.
        fit_labels = []
        fit_vectors = []
        for query in fit_queries:
            path = space.path_by_id.get(query.gold_docs[0], "")
            root = space.path_root.get(path)
            label = space.root_index.get(root) if root is not None else None
            if label is not None:
                fit_labels.append(label)
                fit_vectors.append(space.embedder.vector(query.question))
        router = LogisticRouter(dim, epochs=30).fit(fit_vectors, fit_labels) if len(set(fit_labels)) > 1 else None
        root_top2_hits = 0
        if router is not None:
            for query in dev_queries:
                path = space.path_by_id.get(query.gold_docs[0], "")
                root = space.path_root.get(path)
                target = space.root_index.get(root)
                probabilities = router.predict_proba(space.embedder.vector(query.question))
                order = sorted(range(len(probabilities)), key=lambda index: (-probabilities[index], index))[:2]
                root_top2_hits += 1 if target in order else 0
        flattened_idf = index.idf
        address_stats = address_model_bytes(space, router)
        index_stats = bm25_index_bytes(documents)
        # FTS5 conventional baseline.
        temporary = tempfile.TemporaryDirectory()
        fts_path = Path(temporary.name) / "fts.sqlite"
        fts = _fts5_index(documents, fts_path)
        arm_rows: dict[str, list[dict[str, Any]]] = {arm: [] for arm in ARMS}
        fts_rows: list[dict[str, Any]] = []
        for query_index, query in enumerate(dev_queries):
            # Full per-query cost: BM25, embedding, routing, policy selection
            # and reconstruction all count.  Selection is deterministic, so it
            # is computed once and its measured cost is charged to every
            # repetition; only the reconstruction part is re-executed.
            selection_cost: dict[str, int] = {}
            started = time.perf_counter_ns()
            flat_scored = index.search(query.question, k=max(20, top_k))
            flat_ranked = [doc for doc, _ in flat_scored[:top_k]]
            flat_ns = time.perf_counter_ns() - started
            selection_cost["A_raw"] = flat_ns
            selection_cost["B_independent"] = flat_ns

            started = time.perf_counter_ns()
            query_vector = space.embedder.vector(query.question)
            embed_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            lexical_allowed_names, _lexical_names = _lexical_route(
                query.question, group_names, groups, flattened_idf
            )
            lexical_docs = {
                document.evidence_id
                for document in corpus.documents
                if f"lex-{group_of[document.evidence_id]:05d}" in lexical_allowed_names
            }
            lexical_route_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            semantic_allowed, _semantic_paths, _semantic_confidence = _semantic_route(
                query_vector, space, docs_by_root=docs_by_root
            )
            semantic_route_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            if router is not None:
                learned_probabilities = router.predict_proba(query_vector)
                learned_predictions = sorted(
                    range(len(learned_probabilities)),
                    key=lambda index: (-learned_probabilities[index], index),
                )[:2]
                learned_confidence = max(learned_probabilities) if learned_probabilities else 0.0
            else:
                learned_predictions = []
                learned_confidence = 0.0
            learned_roots = {space.root_paths[index] for index in learned_predictions}
            learned_allowed = (
                set().union(*(docs_by_root.get(root, set()) for root in learned_roots))
                if learned_roots
                else set()
            )
            learned_route_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            policy_candidates = [
                _candidate_for(
                    doc_id,
                    relevance,
                    candidate_templates[doc_id],
                    space.vector_by_id.get(doc_id, {}),
                    1.0 - learned_confidence,
                )
                for doc_id, relevance in _normalise_scores(
                    index.search(query.question, k=2 * top_k, allowed=learned_allowed)
                ).items()
            ]
            fallback_candidates = [
                _candidate_for(
                    doc_id,
                    relevance,
                    candidate_templates[doc_id],
                    space.vector_by_id.get(doc_id, {}),
                    1.0,
                )
                for doc_id, relevance in _normalise_scores(flat_scored).items()
            ]
            policy_result = policy.select(
                policy_candidates,
                route_confidence=learned_confidence,
                fallback_candidates=fallback_candidates,
            )
            policy_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            lexical_selected = [
                doc for doc, _ in index.search(query.question, k=top_k, allowed=lexical_docs)
            ]
            lexical_search_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            semantic_selected = [
                doc for doc, _ in index.search(query.question, k=top_k, allowed=semantic_allowed)
            ]
            semantic_search_ns = time.perf_counter_ns() - started

            started = time.perf_counter_ns()
            learned_selected = [
                doc for doc, _ in index.search(query.question, k=top_k, allowed=learned_allowed)
            ]
            learned_search_ns = time.perf_counter_ns() - started

            selection_cost["C_lexical_route"] = lexical_route_ns + lexical_search_ns
            selection_cost["D_semantic_route"] = embed_ns + semantic_route_ns + semantic_search_ns
            selection_cost["E_learned_route"] = embed_ns + learned_route_ns + learned_search_ns
            # F's fallback candidates come from the same flat BM25 pool that
            # A/B already pay for.  Charge that search to F as well; omitting it
            # made the adaptive arm look faster than the baseline it reuses.
            selection_cost["F_adaptive"] = flat_ns + embed_ns + learned_route_ns + policy_ns
            selections = {
                "A_raw": flat_ranked,
                "B_independent": flat_ranked,
                "C_lexical_route": lexical_selected,
                "D_semantic_route": semantic_selected,
                "E_learned_route": learned_selected,
                "F_adaptive": policy_result.selected,
            }
            for repetition in range(repetitions):
                offset = (query_index + repetition) % len(ARMS)
                order = ARMS[offset:] + ARMS[:offset]
                for arm_name in order:
                    arm = arms[arm_name]
                    selected = selections[arm_name]
                    started = time.perf_counter_ns()
                    read_stats = _read_arm(arm, selected)
                    read_elapsed = time.perf_counter_ns() - started
                    if arm_name == "F_adaptive":
                        if (read_stats["evidence_bytes"] != policy_result.bytes_read
                                or read_stats["evidence_bytes"] > policy.byte_budget
                                or policy_result.tokens_read > policy.token_budget):
                            raise ValueError("logical acquisition budget mismatch")
                    arm.reset_stats()
                    span_bytes = 0
                    span_decompressed = 0
                    spans_verified = 0
                    span_started = time.perf_counter_ns()
                    for span in query.gold_spans:
                        if span.evidence_id not in selected:
                            continue
                        expected = documents[span.evidence_id][span.start : span.end]
                        result = arm.read_range(span.evidence_id, span.start, span.end)
                        if result["bytes"] != expected:
                            raise ValueError("gold span reconstruction mismatch")
                        spans_verified += 1
                        span_bytes += arm.bytes_read
                        span_decompressed += arm.decompressed_bytes
                        arm.reset_stats()
                    span_elapsed = time.perf_counter_ns() - span_started
                    elapsed = read_elapsed + selection_cost[arm_name]
                    evidence_tokens = sum(len(document_tokens[doc]) for doc in selected)
                    if arm_name == "C_lexical_route":
                        route_docs = lexical_docs
                    elif arm_name in ("D_semantic_route", "E_learned_route", "F_adaptive"):
                        route_docs = learned_allowed if arm_name in ("E_learned_route", "F_adaptive") else semantic_allowed
                    else:
                        route_docs = None
                    arm_rows[arm_name].append(
                        {
                            "qid": query.qid,
                            "rep": repetition,
                            "latency_ns": elapsed,
                            "selection_ns": selection_cost[arm_name],
                            "read_ns": read_elapsed,
                            "span_ns": span_elapsed,
                            "recall_at_k": recall_at_k(selected, query.gold_docs, top_k),
                            "complete": all(doc in set(selected[:top_k]) for doc in query.gold_docs),
                            "selected": selected,
                            "warm_bytes": read_stats["warm_bytes"],
                            "read_bytes": read_stats["read_bytes"],
                            "evidence_bytes": read_stats["evidence_bytes"],
                            "record_bytes": read_stats["record_bytes"],
                            "decompressed_bytes": read_stats["decompressed_bytes"],
                            "offline_span_decompressed_bytes": span_decompressed,
                            "dictionary_bytes": read_stats["dictionary_bytes"],
                            "evidence_tokens": evidence_tokens,
                            "spans_verified": spans_verified,
                            "span_bytes": span_bytes,
                            "route_candidates": len(route_docs) if route_docs is not None else len(documents),
                            "route_recall": recall_at_k(list(route_docs), query.gold_docs, len(route_docs))
                            if route_docs is not None
                            else 1.0,
                            "fallback": policy_result.fallback_used if arm_name == "F_adaptive" else False,
                            "policy_bytes": policy_result.bytes_read if arm_name == "F_adaptive" else None,
                            "policy_tokens": policy_result.tokens_read if arm_name == "F_adaptive" else None,
                            "policy_trace": policy_result.trace if arm_name == "F_adaptive" else None,
                        }
                    )
            # FTS5 latency and recall, outside the rotated HECG arm timing.
            started = time.perf_counter_ns()
            fts_selected = _fts_query(fts, query.question, top_k)
            elapsed = time.perf_counter_ns() - started
            fts_rows.append(
                {
                    "qid": query.qid,
                    "latency_ns": elapsed,
                    "recall_at_k": recall_at_k(fts_selected, query.gold_docs, top_k),
                    "selected": fts_selected,
                }
            )
        fts.close()
        temporary.cleanup()
        family_result: dict[str, Any] = {
            "documents": len(corpus.documents),
            "dev_queries": len(dev_queries),
            "codebook_seconds": space.fit_seconds,
            "root_paths": len(space.root_paths),
            "router_root_top2_recall": root_top2_hits / max(1, len(dev_queries)),
            "policy_budgets": {"bytes": policy.byte_budget, "tokens": policy.token_budget},
            "acquisition_scope": "framed logical union including dictionary closure; decoder payload separate; no physical I/O",
            "policy_relevance_power": policy.relevance_power,
            "policy_guarantee": "none claimed: shared costs are submodular; measured heuristic",
            "address_model": address_stats,
            "lexical_route_index": {
                "status": "not charged",
                "reason": "C recomputes title/term groups from source; it is a diagnostic routing arm, not a storage arm",
            },
            "retrieval_index": index_stats,
            "arms": {},
            "fts5": {
                "median_latency_ns": statistics.median(row["latency_ns"] for row in fts_rows),
                "recall_at_k": statistics.mean(row["recall_at_k"] for row in fts_rows),
            },
        }
        for arm_name in ARMS:
            rows = arm_rows[arm_name]
            once = [row for row in rows if row["rep"] == 0]
            latencies = [row["latency_ns"] for row in rows]
            family_result["arms"][arm_name] = {
                "n_queries": len(once),
                "n_latency_samples": len(latencies),
                "median_latency_ns": statistics.median(latencies),
                "median_selection_ns": statistics.median(row["selection_ns"] for row in once),
                "median_read_ns": statistics.median(row["read_ns"] for row in once),
                "median_span_ns": statistics.median(row["span_ns"] for row in once),
                "p50_latency_ns": percentile(latencies, 0.50),
                "p95_latency_ns": percentile(latencies, 0.95),
                "p99_latency_ns": percentile(latencies, 0.99),
                "recall_at_k": statistics.mean(row["recall_at_k"] for row in once),
                "complete_evidence_recall": statistics.mean(1.0 if row["complete"] else 0.0 for row in once),
                "median_warm_bytes": statistics.median(row["warm_bytes"] for row in once),  # legacy field, logical union
                "median_logical_bytes": statistics.median(row["evidence_bytes"] for row in once),
                "max_warm_bytes": max(row["warm_bytes"] for row in once),
                "median_read_bytes": statistics.median(row["read_bytes"] for row in once),
                "max_read_bytes": max(row["read_bytes"] for row in once),
                "median_evidence_bytes": statistics.median(row["evidence_bytes"] for row in once),
                "median_record_bytes": statistics.median(row["record_bytes"] for row in once),
                "max_evidence_bytes": max(row["evidence_bytes"] for row in once),
                "median_cold_dictionary_bytes": statistics.median(row["dictionary_bytes"] for row in once),
                "median_decompressed_bytes": statistics.median(row["decompressed_bytes"] for row in once),
                "median_evidence_tokens": statistics.median(row["evidence_tokens"] for row in once),
                "median_span_bytes": statistics.median(row["span_bytes"] for row in once),
                "mean_selected": statistics.mean(len(row["selected"]) for row in once),
                "mean_route_recall": statistics.mean(row["route_recall"] for row in once),
                "mean_route_candidates": statistics.mean(row["route_candidates"] for row in once),
                "fallback_fraction": statistics.mean(1.0 if row["fallback"] else 0.0 for row in once),
                "spans_verified": sum(row["spans_verified"] for row in once),
                "span_bytes": sum(row["span_bytes"] for row in once),
                "median_policy_bytes": statistics.median(row["policy_bytes"] for row in once if row["policy_bytes"] is not None) if arm_name == "F_adaptive" else None,
                "max_policy_bytes": max((row["policy_bytes"] for row in once if row["policy_bytes"] is not None), default=None) if arm_name == "F_adaptive" else None,
                "max_policy_tokens": max((row["policy_tokens"] for row in once if row["policy_tokens"] is not None), default=None) if arm_name == "F_adaptive" else None,
                "median_policy_tokens": statistics.median(row["policy_tokens"] for row in once if row["policy_tokens"] is not None) if arm_name == "F_adaptive" else None,
                "max_selected": max((len(row["selected"]) for row in once), default=0),
                "queries_over_budget": sum(
                    1
                    for row in once
                    if row["policy_bytes"] is not None and row["policy_bytes"] > policy.byte_budget
                ) if arm_name == "F_adaptive" else None,
                "policy_guarantee": "none claimed: shared costs are submodular; measured heuristic" if arm_name == "F_adaptive" else None,
                "storage": {
                    "bytes": arms[arm_name].report.get("total_bytes"),
                    "chunk_bytes": arms[arm_name].report.get("chunk_bytes"),
                    "dictionary_bytes": arms[arm_name].report.get("dictionary_bytes"),
                    "manifest_bytes": arms[arm_name].report.get("manifest_bytes"),
                    "address_model_bytes": address_stats["zstd_bytes"] if arm_name in ("D_semantic_route", "E_learned_route", "F_adaptive") else 0,
                    "total_with_address_bytes": (arms[arm_name].report.get("total_bytes") or 0) + (address_stats["zstd_bytes"] if arm_name in ("D_semantic_route", "E_learned_route", "F_adaptive") else 0),
                },
            }
        # Paired comparisons against the strong compressed baseline B.
        document_lookup = {doc.evidence_id: doc for doc in corpus.documents}
        clusters = {query.qid: cluster_of(query, document_lookup) for query in dev_queries}
        for candidate in ("D_semantic_route", "E_learned_route", "F_adaptive"):
            baseline = {row["qid"]: row for row in arm_rows["B_independent"] if row["rep"] == 0}
            treatment = {row["qid"]: row for row in arm_rows[candidate] if row["rep"] == 0}
            latency_pairs = [
                (clusters[qid], baseline[qid]["latency_ns"], treatment[qid]["latency_ns"])
                for qid in baseline
                if qid in treatment
            ]
            recall_pairs = [
                (clusters[qid], baseline[qid]["recall_at_k"], treatment[qid]["recall_at_k"])
                for qid in baseline
                if qid in treatment
            ]
            complete_pairs = [
                (clusters[qid], 1.0 if baseline[qid]["complete"] else 0.0, 1.0 if treatment[qid]["complete"] else 0.0)
                for qid in baseline
                if qid in treatment
            ]
            family_result["arms"][candidate]["vs_B"] = {
                "latency_ratio": bootstrap_cluster_median_ratio(latency_pairs),
                "recall_difference": bootstrap_cluster_mean_difference(recall_pairs),
                "complete_difference": bootstrap_cluster_mean_difference(complete_pairs),
            }
        # Oracle headroom: a route that returned every document.
        family_result["oracle"] = {
            "route_recall_upper_bound": 1.0,
            "best_learned_route_recall": family_result["arms"]["E_learned_route"]["mean_route_recall"],
            "learned_headroom": 1.0 - family_result["arms"]["E_learned_route"]["mean_route_recall"],
            "flat_bm25_recall": family_result["arms"]["B_independent"]["recall_at_k"],
        }
        f_storage = arms["F_adaptive"].report.get("total_bytes") or 0
        b_storage = arms["B_independent"].report.get("total_bytes") or 0
        family_result["full_hecg_storage"] = {
            "store_bytes": f_storage,
            "address_model_bytes": address_stats["zstd_bytes"],
            "retrieval_index_bytes": index_stats["zstd_bytes"],
            "total_bytes": f_storage + address_stats["zstd_bytes"] + index_stats["zstd_bytes"],
            "independent_store_bytes": b_storage,
            "independent_with_index_bytes": b_storage + index_stats["zstd_bytes"],
            "reduction_vs_independent_with_index": 1.0
            - (f_storage + address_stats["zstd_bytes"] + index_stats["zstd_bytes"])
            / max(1, b_storage + index_stats["zstd_bytes"]),
        }
        family_result["not_measured"] = {
            "answer_exact_match": "no reader model; not measured",
            "answer_f1": "no reader model; not measured",
            "unsupported_claim_rate": "no reader model; not measured",
        }
        results["families"][family] = family_result
        print(
            f"  {family}: B R@10 {family_result['arms']['B_independent']['recall_at_k']:.3f} "
            f"F R@10 {family_result['arms']['F_adaptive']['recall_at_k']:.3f}",
            flush=True,
        )
    # Acceptance summary.
    storage = {}
    latency = {}
    recall = {}
    for family, data in results["families"].items():
        if "arms" not in data:
            continue
        b = data["arms"]["B_independent"]
        f = data["arms"]["F_adaptive"]
        e = data["arms"]["E_learned_route"]
        storage[family] = {
            "independent_bytes": b["storage"]["bytes"],
            "hierarchical_bytes": e["storage"]["bytes"],
            "reduction": 1.0 - e["storage"]["bytes"] / b["storage"]["bytes"]
            if b["storage"]["bytes"] and e["storage"]["bytes"]
            else None,
        }
        latency[family] = {
            "B_median_ns": b["median_latency_ns"],
            "F_median_ns": f["median_latency_ns"],
            "improvement": 1.0 - f["median_latency_ns"] / b["median_latency_ns"]
            if b["median_latency_ns"]
            else None,
        }
        recall[family] = {
            "B": b["recall_at_k"],
            "F": f["recall_at_k"],
            "difference": f["recall_at_k"] - b["recall_at_k"],
            "paired_bootstrap": f["vs_B"]["recall_difference"],
            "complete_paired_bootstrap": f["vs_B"]["complete_difference"],
        }
    results["summary"] = {
        "storage": storage,
        "latency": latency,
        "recall": recall,
        "targets": {
            "storage_reduction": 0.30,
            "latency_improvement": 0.20,
            "recall_non_inferiority_margin": -0.02,
        },
        "families_evaluated": len(storage),
        "exact_reconstruction": "every store arm verifies every document; gold spans verified per query",
    }
    return results
