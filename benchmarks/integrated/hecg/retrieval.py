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


def _portfolio_probe(pool, policy, original, arm, query, top_k):
    """Exploratory real-query policy comparison; frozen candidate pool and budgets."""
    from cdg.hecg.policy import _prepare, _utility, greedy_select

    if not pool:
        return None
    if len({c.doc_id for c in pool}) != len(pool):
        raise ValueError("duplicate portfolio candidates")
    pool = [c.with_temporal_decay(policy.temporal_half_life_ns) for c in pool]
    n = len(pool)
    cap = min(n, policy.max_items if policy.max_items is not None else n)
    byte_budget, token_budget = policy.byte_budget, policy.token_budget
    positions = {c.doc_id: i for i, c in enumerate(pool)}
    dependencies = []
    consistent = {}
    for c in pool:
        objects = {}
        for kind, keys, sizes in (("chunk", c.chunks, c.chunk_sizes),
                                  ("dictionary", c.dictionaries, c.dictionary_sizes)):
            for key, size in zip(keys, sizes, strict=True):
                identifier = (kind, key)
                if identifier in consistent and consistent[identifier] != size:
                    raise ValueError("inconsistent dependency size")
                consistent[identifier] = size
                objects[identifier] = size
        if c.bytes != c.metadata_bytes + sum(objects.values()):
            raise ValueError("candidate logical cost mismatch")
        dependencies.append(objects)

    def cost(indices):
        union = set()
        for i in indices:
            union.update(dependencies[i])
        return sum(pool[i].metadata_bytes for i in indices) + sum(consistent[key] for key in union)

    def token_cost(indices):
        return sum(pool[i].tokens for i in indices)

    def greedy():
        return greedy_select(pool, byte_budget=byte_budget, token_budget=token_budget,
                             cost_mode="shared", relevance_power=policy.relevance_power,
                             max_items=cap)

    def portfolio():
        baseline = greedy()
        weights, similarity = _prepare(pool, policy.relevance_power)
        options = [("baseline", tuple(positions[d] for d in baseline.selected))]
        for weight in (0.0, 0.25, 0.5, 0.75, 1.0):
            chosen = []
            acquired = set()
            covered = [0.0] * n
            used_bytes = used_tokens = 0
            while len(chosen) < cap:
                best = None
                for i, candidate in enumerate(pool):
                    if i in chosen:
                        continue
                    marginal = candidate.metadata_bytes + sum(
                        size for key, size in dependencies[i].items() if key not in acquired)
                    if used_bytes + marginal > byte_budget or used_tokens + candidate.tokens > token_budget:
                        continue
                    gain = sum(w * max(0.0, similarity[j][i] - covered[j])
                               for j, w in enumerate(weights))
                    if gain <= 1e-12:
                        continue
                    normalized = (weight * marginal / max(1, byte_budget)
                                  + (1.0 - weight) * candidate.tokens / max(1, token_budget))
                    key = (gain / max(normalized, 1e-15), gain, -i)
                    if best is None or key > best[0]:
                        best = (key, i, marginal)
                if best is None:
                    break
                _, i, marginal = best
                chosen.append(i)
                acquired.update(dependencies[i])
                used_bytes += marginal
                used_tokens += pool[i].tokens
                covered = [max(v, similarity[j][i]) for j, v in enumerate(covered)]
            if cost(chosen) != used_bytes or token_cost(chosen) != used_tokens:
                raise ValueError("incremental portfolio accounting mismatch")
            options.append((str(weight), tuple(chosen)))
        options.extend(("singleton", (i,)) for i in range(n)
                       if cap >= 1 and cost((i,)) <= byte_budget and token_cost((i,)) <= token_budget)
        label, chosen = max(options, key=lambda pair: (
            _utility(pair[1], weights, similarity), -cost(pair[1]), -token_cost(pair[1])))
        value = _utility(chosen, weights, similarity)
        if value + 1e-10 < baseline.utility:
            raise ValueError("portfolio lost baseline utility")
        if cost(chosen) > byte_budget or token_cost(chosen) > token_budget or len(chosen) > cap:
            raise ValueError("portfolio budget violation")
        return label, chosen, value

    paired = []
    for rep in range(3):
        methods = (("greedy", greedy), ("portfolio", portfolio))
        if (rep + int(hashlib.sha256(query.qid.encode()).hexdigest(), 16)) % 2:
            methods = methods[::-1]
        output = {}
        elapsed = {}
        for name, method in methods:
            started = time.perf_counter_ns()
            output[name] = method()
            elapsed[name] = time.perf_counter_ns() - started
        baseline = output["greedy"]
        label, chosen, value = output["portfolio"]
        if baseline.selected != original.selected or abs(baseline.utility - original.utility) > 1e-10:
            raise ValueError("matched-pool greedy reproduction mismatch")
        ids = [pool[i].doc_id for i in chosen]
        row = {"rep": rep, "greedy_ns": elapsed["greedy"], "portfolio_ns": elapsed["portfolio"],
               "selected": ids, "utility": value, "winner": label}
        if paired and any(row[k] != paired[0][k] for k in ("selected", "utility", "winner")):
            raise ValueError("nondeterministic portfolio selection")
        paired.append(row)
    selected = paired[0]["selected"]
    indices = tuple(positions[d] for d in selected)
    # Independent online read of actual source-store objects; keep outside optimizer timing.
    read = _read_arm(arm, selected)
    if read["evidence_bytes"] != cost(indices):
        raise ValueError("portfolio/store logical cost mismatch")
    gold = set(query.gold_docs)
    return {"qid": query.qid, "pool_size": n, "fallback": original.fallback_used,
            "baseline_utility": original.utility, "portfolio_utility": paired[0]["utility"],
            "baseline_selected": original.selected, "portfolio_selected": selected,
            "baseline_bytes": original.bytes_read, "portfolio_bytes": cost(indices),
            "baseline_tokens": original.tokens_read, "portfolio_tokens": token_cost(indices),
            "baseline_recall": recall_at_k(original.selected, query.gold_docs, top_k),
            "portfolio_recall": recall_at_k(selected, query.gold_docs, top_k),
            "baseline_complete": gold.issubset(original.selected),
            "portfolio_complete": gold.issubset(selected),
            "candidate_gold_recall": len(gold.intersection(positions)) / max(1, len(gold)),
            "paired_timings": paired}


def _budget_layout_probe(pool, policy, original, semantic_arm, independent_arm,
                         independent_templates, flat_scored, query, top_k):
    """Matched budgets and candidate pools, separating layout from selection."""
    from cdg.hecg.policy import greedy_select
    gold = set(query.gold_docs)
    byte_cap, token_cap = policy.byte_budget, policy.token_budget
    cap = policy.max_items if policy.max_items is not None else top_k
    def eligible(c):
        return c.bytes <= byte_cap and c.tokens <= token_cap and cap > 0
    def rebase(c):
        return _candidate_for(c.doc_id, c.relevance, independent_templates[c.doc_id],
                              c.vector, c.uncertainty).with_temporal_decay(policy.temporal_half_life_ns)
    independent_pool = [rebase(c) for c in pool]
    started = time.perf_counter_ns()
    independent = greedy_select(independent_pool, byte_budget=byte_cap, token_budget=token_cap,
                                max_items=cap, cost_mode="shared", relevance_power=policy.relevance_power)
    independent_ns = time.perf_counter_ns() - started
    flat = []
    tokens = 0
    acquired = set()
    logical = 0
    started = time.perf_counter_ns()
    # Full flat-ranked pool (same top-20 source used for F fallback), no routing.
    # Skip infeasible items rather than silently enlarging either budget.
    for doc_id, _ in flat_scored:
        if len(flat) >= cap:
            break
        t = independent_templates[doc_id]
        objects = {("chunk", k): v for k, v in zip(t["chunks"], t["chunk_sizes"], strict=True)}
        objects.update({("dict", k): v for k, v in zip(t["dictionaries"], t["dictionary_sizes"], strict=True)})
        marginal = t["metadata_bytes"] + sum(v for k,v in objects.items() if k not in acquired)
        if logical + marginal <= byte_cap and tokens + t["tokens"] <= token_cap:
            flat.append(doc_id)
            logical += marginal
            tokens += t["tokens"]
            acquired.update(objects)
    flat_ns = time.perf_counter_ns() - started
    for arm, ids, charged, token_count in (
        (semantic_arm, original.selected, original.bytes_read, original.tokens_read),
        (independent_arm, independent.selected, independent.bytes_read, independent.tokens_read),
        (independent_arm, flat, logical, tokens),
    ):
        if charged > byte_cap or token_count > token_cap or len(ids) > cap:
            raise ValueError("matched budget exceeded")
        if _read_arm(arm, ids)["evidence_bytes"] != charged:
            raise ValueError("matched budget reconstruction cost mismatch")
    def counts(cs):
        return {"pool": len(cs), "byte_feasible": sum(c.bytes <= byte_cap for c in cs),
                "token_feasible": sum(c.tokens <= token_cap for c in cs),
                "joint_feasible": sum(eligible(c) for c in cs),
                "gold_in_pool": sum(c.doc_id in gold for c in cs),
                "gold_joint_feasible": sum(c.doc_id in gold and eligible(c) for c in cs),
                "minimum_singleton_bytes": min((c.bytes for c in cs), default=None)}
    def metrics(ids, charged, token_count, elapsed):
        return {"selected": ids, "bytes": charged, "tokens": token_count,
                "recall": recall_at_k(ids, query.gold_docs, top_k),
                "complete": gold.issubset(ids), "selector_ns": elapsed}
    return {"qid": query.qid, "byte_budget": byte_cap, "token_budget": token_cap,
            "hierarchical_feasibility": counts(pool), "independent_feasibility": counts(independent_pool),
            "hierarchical": metrics(original.selected, original.bytes_read, original.tokens_read, None),
            "independent_same_pool": metrics(independent.selected, independent.bytes_read,
                                             independent.tokens_read, independent_ns),
            "independent_flat": metrics(flat, logical, tokens, flat_ns)}


def _maximum_closure(weights, prerequisites):
    """Integer max-weight closure via a certified s-t cut (Picard reduction)."""
    from collections import deque
    n = len(weights)
    source, sink = n, n+1
    graph = [[] for _ in range(n+2)]
    def edge(a, b, capacity):
        graph[a].append([b, capacity, len(graph[b])])
        graph[b].append([a, 0, len(graph[a])-1])
    positive = sum(max(0, w) for w in weights)
    infinite = positive + 1
    for i, w in enumerate(weights):
        if w > 0:
            edge(source, i, w)
        elif w < 0:
            edge(i, sink, -w)
    for a, b in prerequisites:
        edge(a, b, infinite)
    flow = 0
    while True:
        level = [-1]*(n+2)
        level[source] = 0
        queue = deque([source])
        while queue:
            a = queue.popleft()
            for b, capacity, _ in graph[a]:
                if capacity and level[b] < 0:
                    level[b] = level[a]+1
                    queue.append(b)
        if level[sink] < 0:
            break
        cursor = [0]*(n+2)
        def push(a, capacity):
            if a == sink:
                return capacity
            while cursor[a] < len(graph[a]):
                item = graph[a][cursor[a]]
                b, available, rev = item
                if available and level[b] == level[a]+1:
                    sent = push(b, min(capacity, available))
                    if sent:
                        item[1] -= sent
                        graph[b][rev][1] += sent
                        return sent
                cursor[a] += 1
            return 0
        while True:
            sent = push(source, infinite)
            if not sent:
                break
            flow += sent
    selected = {i for i in range(n) if level[i] >= 0}
    if any(a in selected and b not in selected for a,b in prerequisites):
        raise ValueError("infeasible closure")
    objective = sum(weights[i] for i in selected)
    # Independently recompute the cut capacity from original weights.
    cut = sum(w for i,w in enumerate(weights) if w>0 and i not in selected)
    cut += sum(-w for i,w in enumerate(weights) if w<0 and i in selected)
    if cut != flow or objective != positive-flow:
        raise ValueError("max-flow/min-cut certificate mismatch")
    return selected, objective


def _closure_controls():
    import random
    for seed in range(24):
        rng = random.Random(81200+seed)
        weights = [rng.randint(-20, 20) for _ in range(8)]
        arcs = [(a,b) for a in range(8) for b in range(a+1,8) if rng.random()<0.25]
        chosen, objective = _maximum_closure(weights, arcs)
        oracle = max(sum(w for i,w in enumerate(weights) if mask & (1<<i))
                     for mask in range(1<<8)
                     if all(not mask & (1<<a) or mask & (1<<b) for a,b in arcs))
        if objective != oracle:
            raise ValueError("closure exhaustive-oracle mismatch")


def _mixed_dictionary_layout(global_arm, corpus, documents, index, horizon, *, mode='closure', smooth=False):
    """Optimize a fixed-query payload-storage/whole-document acquisition proxy.

    The selected documents share one trained dictionary. A document choice
    activates a single storage charge and one cold charge per fit query that
    includes it. This is maximum closure, not an optimum of actual manifest
    bytes, dynamic ranking, or constrained recall. No gold labels are used.
    """
    from cdg.hecg.store import HierarchicalStore
    start = time.perf_counter_ns()
    store = HierarchicalStore.deserialize(global_arm.store.serialize())
    if len(store.dictionaries) != 1:
        raise ValueError("mixed experiment requires one trained dictionary")
    dictionary = next(iter(store.dictionaries))
    record = store.dictionaries[dictionary]
    dictionary_cost = _framed_bytes("dictionary", dictionary, record.as_dict(), record.stored_length)
    doc_ids = sorted(documents)
    query_ids = []
    fit_sets = []
    for q in corpus.queries:
        if q.split == "fit":
            query_ids.append(q.qid)
            fit_sets.append(set(doc for doc,_ in index.search(q.question, k=10)))
    m = len(fit_sets)
    if not m:
        raise ValueError("missing fit queries for mixed-layout selection")
    # Each fit query gets equal mass. Smoothing gives half the total mass
    # to three deterministic, corpus-wide partitions of ten documents.
    # This covers unseen documents without accessing dev-query identities.
    workloads = list(fit_sets)
    pseudo = []
    if smooth:
        for seed in (104, 205, 306):
            order = sorted(doc_ids, key=lambda doc: hashlib.sha256(
                f"{seed}:{doc}".encode()).hexdigest())
            pseudo.extend(set(order[i:i+10]) for i in range(0, len(order), 10))
        workloads.extend(pseudo)
        query_weights = [len(pseudo)]*m + [m]*len(pseudo)
    else:
        query_weights = [1]*m
    scale = sum(query_weights)
    membership = {doc: [] for doc in doc_ids}
    for j, docs in enumerate(workloads):
        for doc in docs:
            membership[doc].append(j)
    payloads = {}
    weights = []
    edges = []
    n = len(doc_ids)
    dict_node = n+len(workloads)
    storage_gains = []
    for i, doc in enumerate(doc_ids):
        d = store.docs[doc]
        if len(d.chunks) != 1 or d.chunks[0] != doc or d.base is not None:
            raise ValueError("mixed closure requires unique whole-document chunks")
        chunk = store.chunks[doc]
        if chunk.dictionary != dictionary:
            raise ValueError("unexpected dictionary assignment")
        plain = store._compressor(None).compress(documents[doc])
        payloads[doc] = plain
        plain_meta = dict(chunk.as_dict(), dictionary=None, payload_length=len(plain),
                          payload_sha256=hashlib.sha256(plain).hexdigest())
        storage_saved = len(plain)-chunk.payload_length
        acquisition_saved = (_framed_bytes("chunk", doc, plain_meta, len(plain))
                             - _framed_bytes("chunk", doc, chunk.as_dict(), chunk.payload_length))
        storage_gains.append(storage_saved)
        weights.append(scale*storage_saved + horizon*sum(query_weights[j] for j in membership[doc])*acquisition_saved)
        edges.append((i, dict_node))
        edges.extend((i, n+j) for j in membership[doc])
    weights.extend(-horizon*dictionary_cost*w for w in query_weights)
    weights.append(-scale*record.stored_length)
    def closure_of(indices):
        indices = set(indices)
        if not indices:
            return indices
        return indices | {dict_node} | {n+j for i in indices for j in membership[doc_ids[i]]}
    if mode == "storage_only":
        # Strong simple baseline: choose smaller payload per document, but
        # charge the dictionary once and decline it if total gain is negative.
        indices = {i for i,gain in enumerate(storage_gains) if gain > 0}
        if sum(storage_gains[i] for i in indices) <= record.stored_length:
            indices = set()
        selected = closure_of(indices)
        optimum = sum(weights[i] for i in selected)
        certificate = "feasible storage-only comparator; no workload optimality claim"
    elif mode == "closure":
        selected, optimum = _maximum_closure(weights, edges)
        simple = closure_of(i for i,g in enumerate(storage_gains) if g>0)
        if optimum < max(0, sum(weights[i] for i in simple)):
            raise ValueError("closure worse than storage-only comparator")
        certificate = "integer feasible flow equals recomputed cut"
    else:
        raise ValueError("unknown mixed assignment mode")
    chosen = {doc_ids[i] for i in selected if i<n}
    all_objective = sum(weights[i] for i in closure_of(range(n)))
    if mode == "closure" and optimum < max(0, all_objective):
        raise ValueError("closure worse than all-independent or all-dictionary")
    for doc, plain in payloads.items():
        if doc in chosen:
            continue
        chunk = store.chunks[doc]
        chunk.dictionary = None
        chunk.payload_length = len(plain)
        chunk.payload_sha256 = hashlib.sha256(plain).hexdigest()
        store._chunk_payloads[doc] = plain
    if not chosen:
        store.dictionaries.clear()
        store._dict_raw.clear()
        store._dict_stored.clear()
        store._leaf_dictionary.clear()
        store._compressors.clear()
        store._decompressors.clear()
    store._invalidate()
    # Real persisted representation, not a modeled byte count.
    serialized = store.serialize()
    restored = HierarchicalStore.deserialize(serialized)
    for doc, source in documents.items():
        if restored.get(doc) != source:
            raise ValueError("mixed layout serialization mismatch")
    report = restored.storage_report()
    report["closure"] = {
        "fit_queries": m, "query_ids_sha256": hashlib.sha256(
            json.dumps(query_ids, separators=(",", ":")).encode()).hexdigest(),
        "horizon": horizon, "selected_dictionary_documents": len(chosen),
        "proxy_gain_scaled": optimum, "all_dictionary_proxy_gain_scaled": all_objective,
        "proxy_scale": scale, "certificate": certificate,
        "mode": mode, "pseudo_queries": len(pseudo),
        "pseudo_weight_fraction": (sum(query_weights[m:])/scale),
        "scope": "payload storage plus fixed weighted acquisition; manifest measured separately"}
    return BuiltArm(name=f"mixed_{horizon}", store=restored, report=report,
                    build_seconds=(time.perf_counter_ns()-start)/1e9)


def _small_dictionary_layouts(corpus, documents, document_tokens, independent_arm, index):
    """Transductive development layouts: whole documents, one small shared dictionary."""
    from cdg.hecg.store import HierarchicalStore, StoreConfig
    layouts = {"independent": independent_arm}
    for size in (1024, 4096):
        config = StoreConfig(chunking="whole", dict_mode="group", level=19,
                             group_size=10**9, leaf_dict_bytes=size, max_delta_depth=0)
        started = time.perf_counter_ns()
        store = HierarchicalStore.build(
            [(d.key, d.source, "global", d.version or "") for d in corpus.documents], config)
        # Include actual serialized manifest and dictionary payloads in storage.
        report = store.storage_report()
        for doc_id, source in documents.items():
            if store.get(doc_id) != source:
                raise ValueError("small dictionary exact reconstruction mismatch")
        if len(store.dictionaries) > 1:
            raise ValueError("expected at most one global dictionary")
        layouts[f"global_{size}"] = BuiltArm(
            name=f"global_{size}", store=store, report=report,
            build_seconds=(time.perf_counter_ns()-started)/1e9)
    _closure_controls()
    for horizon in (64, 1024):
        layouts[f"mixed_{horizon}"] = _mixed_dictionary_layout(
            layouts["global_4096"], corpus, documents, index, horizon)
    layouts["storage_only_4096"] = _mixed_dictionary_layout(
        layouts["global_4096"], corpus, documents, index, 64, mode="storage_only")
    layouts["smoothed_4096_64"] = _mixed_dictionary_layout(
        layouts["global_4096"], corpus, documents, index, 64, smooth=True)
    layouts["smoothed_1024_64"] = _mixed_dictionary_layout(
        layouts["global_1024"], corpus, documents, index, 64, smooth=True)
    templates = {name: {doc_id: _dependency_template(arm.store, doc_id, len(document_tokens[doc_id]))
                        for doc_id in documents} for name, arm in layouts.items()}
    return layouts, templates


def _fixed_workload_validation(layouts, templates, corpus, index, clusters):
    """Evaluate identical top-10 sets; query selection is not affected by byte caps.

    Fit queries are used for layout design only. Development results are reported
    separately. This is exposed development, not prospective holdout evidence.
    """
    rows = {"fit": [], "dev": []}
    for q in corpus.queries:
        if q.split not in rows:
            continue
        selected = [doc for doc,_ in index.search(q.question, k=10)]
        if len(selected) != len(set(selected)):
            raise ValueError("duplicate fixed-query evidence")
        costs = {}
        for name, arm in layouts.items():
            objects = {}
            metadata = 0
            for doc in selected:
                t = templates[name][doc]
                metadata += t["metadata_bytes"]
                for kind, keys, sizes in (
                    ("chunk", t["chunks"], t["chunk_sizes"]),
                    ("dictionary", t["dictionaries"], t["dictionary_sizes"]),
                ):
                    for k,v in zip(keys, sizes, strict=True):
                        key = (kind,k)
                        if key in objects and objects[key] != v:
                            raise ValueError("inconsistent fixed-workload dependency")
                        objects[key] = v
            cost = metadata + sum(objects.values())
            observed = _read_arm(arm, selected)["evidence_bytes"]
            if cost != observed:
                raise ValueError("fixed-query cost parity failure")
            costs[name] = {"logical_bytes": cost,
                           "dictionary_activated": any(k[0]=="dictionary" for k in objects)}
        rows[q.split].append({"qid": q.qid, "selected": selected, "costs": costs})
    fit_ids = {r["qid"] for r in rows["fit"]}
    dev_ids = {r["qid"] for r in rows["dev"]}
    if not fit_ids or not dev_ids or fit_ids.intersection(dev_ids):
        raise ValueError("invalid fixed-query fit/dev split")
    summary = {"scope": "fixed top-10 BM25 sets; exact acquisition accounting; exposed development",
               "splits": {}}
    for split, data in rows.items():
        split_summary = {"queries": len(data), "arms": {}}
        for name, arm in layouts.items():
            values = [r["costs"][name]["logical_bytes"] for r in data]
            baseline = [r["costs"]["independent"]["logical_bytes"] for r in data]
            item = {"mean_logical_bytes": statistics.mean(values),
                    "median_logical_bytes": statistics.median(values),
                    "total_logical_bytes": sum(values),
                    "relative_total_cost": sum(values)/max(1,sum(baseline)),
                    "worse_queries": sum(a>b for a,b in zip(values,baseline)),
                    "dictionary_activation_rate": statistics.mean(r["costs"][name]["dictionary_activated"] for r in data),
                    "serialized_bytes": arm.report["total_bytes"],
                    "combined_objectives": {
                        str(h): arm.report["total_bytes"] + h*statistics.mean(values)
                        for h in (64,1024)}}
            if split=="dev" and all(r["qid"] in clusters for r in data):
                item["paired_logical_byte_delta_ci"] = bootstrap_cluster_mean_difference([
                    (clusters[r["qid"]], r["costs"]["independent"]["logical_bytes"],
                     r["costs"][name]["logical_bytes"]) for r in data])
            split_summary["arms"][name] = item
        summary["splits"][split] = split_summary
    return {"summary": summary, "rows": rows}


def _flat_layout_probe(layouts, templates, flat_scored, policy, query, top_k):
    """Identical ranking and cold logical cost contract, across fixed byte caps."""
    gold = set(query.gold_docs)
    output = {}
    for multiplier in (0.5, 1.0, 2.0):
        cap = int(policy.byte_budget * multiplier)
        for name, arm in layouts.items():
            selected = []
            charged = tokens = 0
            acquired = set()
            for doc_id, _score in flat_scored:
                if len(selected) >= top_k:
                    break
                t = templates[name][doc_id]
                objects = {("chunk", k): v for k, v in zip(t["chunks"], t["chunk_sizes"], strict=True)}
                objects.update({("dict", k): v for k,v in zip(t["dictionaries"], t["dictionary_sizes"], strict=True)})
                marginal = t["metadata_bytes"] + sum(v for k,v in objects.items() if k not in acquired)
                if charged + marginal <= cap and tokens + t["tokens"] <= policy.token_budget:
                    selected.append(doc_id)
                    charged += marginal
                    tokens += t["tokens"]
                    acquired.update(objects)
            if _read_arm(arm, selected)["evidence_bytes"] != charged:
                raise ValueError("small-dictionary query accounting mismatch")
            if charged > cap or tokens > policy.token_budget or len(selected) > top_k:
                raise ValueError("small-dictionary cap exceeded")
            output[f"{name}/{multiplier}"] = {
                "selected": selected, "logical_bytes": charged, "tokens": tokens,
                "recall": recall_at_k(selected, query.gold_docs, top_k),
                "complete": gold.issubset(selected),
                "dictionary_payload_bytes": sum(
                    arm.store.dictionaries[k].stored_length for kind,k in acquired if kind=="dict"),
            }
    return {"qid": query.qid, "arms": output}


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
        independent_templates = {
            doc_id: _dependency_template(independent_arm.store, doc_id, len(document_tokens[doc_id]))
            for doc_id in documents
        }
        budget_layout_rows = []
        small_dictionary_layouts, small_dictionary_templates = _small_dictionary_layouts(
            corpus, documents, document_tokens, independent_arm, index)
        small_dictionary_rows = []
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
        portfolio_rows = []
        # Fixed hash-order sample, selected without gold labels; no holdout.
        portfolio_qids = {q.qid for q in sorted(dev_queries, key=lambda q: (
            hashlib.sha256(q.qid.encode()).hexdigest(), q.qid))[:12]}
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
            small_dictionary_rows.append(_flat_layout_probe(
                small_dictionary_layouts, small_dictionary_templates, flat_scored, policy, query, top_k))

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
            pool = (fallback_candidates[:policy.fallback_k] if policy_result.fallback_used
                    else policy_candidates)
            budget_layout_rows.append(_budget_layout_probe(
                pool, policy, policy_result, semantic_store, independent_arm,
                independent_templates, flat_scored, query, top_k))
            if query.qid in portfolio_qids:
                pool = (fallback_candidates[:policy.fallback_k] if policy_result.fallback_used
                        else policy_candidates)
                probe = _portfolio_probe(pool, policy, policy_result, semantic_store, query, top_k)
                if probe is not None:
                    portfolio_rows.append(probe)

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
        if small_dictionary_rows:
            fixed_workload = _fixed_workload_validation(
                small_dictionary_layouts, small_dictionary_templates, corpus, index, clusters)
            family_result["fixed_workload_development"] = fixed_workload
            print(f"  {family} fixed workload development: " +
                  json.dumps(fixed_workload["summary"], sort_keys=True), flush=True)
            small_summary = {"scope": "transductive whole-doc global dictionary layout; identical flat ranking; cold logical acquisition, not physical I/O",
                             "queries": len(small_dictionary_rows), "layouts": {}, "arms": {}}
            for name, arm in small_dictionary_layouts.items():
                small_summary["layouts"][name] = {
                    "serialized_bytes": arm.report["total_bytes"],
                    "dictionary_bytes": arm.report["dictionary_bytes"],
                    "dictionary_count": arm.report["dictionary_count"],
                    "build_seconds": arm.build_seconds,
                    "exact_documents": len(documents), "closure": arm.report.get("closure")}
            for key in small_dictionary_rows[0]["arms"]:
                multiplier = key.split("/")[1]
                control = "independent/" + multiplier
                rows = [r["arms"][key] for r in small_dictionary_rows]
                small_summary["arms"][key] = {
                    "recall": statistics.mean(r["recall"] for r in rows),
                    "complete": statistics.mean(r["complete"] for r in rows),
                    "empty": sum(not r["selected"] for r in rows),
                    "median_logical_bytes": statistics.median(r["logical_bytes"] for r in rows),
                    "median_dictionary_payload_bytes": statistics.median(r["dictionary_payload_bytes"] for r in rows),
                    "recall_delta_ci": bootstrap_cluster_mean_difference([
                        (clusters[r["qid"]], r["arms"][control]["recall"], r["arms"][key]["recall"])
                        for r in small_dictionary_rows]),
                }
            family_result["small_dictionary_development"] = {"summary": small_summary, "rows": small_dictionary_rows}
            print(f"  {family} small dictionary development: " + json.dumps(small_summary, sort_keys=True), flush=True)
        if budget_layout_rows:
            layout_summary = {
                "scope": "matched logical byte/token/item budgets; diagnostic development only",
                "queries": len(budget_layout_rows),
                "byte_budget": policy.byte_budget,
                "token_budget": policy.token_budget,
                "hierarchical_zero_feasible": sum(r["hierarchical_feasibility"]["joint_feasible"] == 0 for r in budget_layout_rows),
                "independent_zero_feasible": sum(r["independent_feasibility"]["joint_feasible"] == 0 for r in budget_layout_rows),
                "hierarchical_zero_byte_feasible": sum(r["hierarchical_feasibility"]["byte_feasible"] == 0 for r in budget_layout_rows),
                "independent_zero_byte_feasible": sum(r["independent_feasibility"]["byte_feasible"] == 0 for r in budget_layout_rows),
                "hierarchical_minimum_singleton_bytes": statistics.median([
                    r["hierarchical_feasibility"]["minimum_singleton_bytes"] for r in budget_layout_rows
                    if r["hierarchical_feasibility"]["minimum_singleton_bytes"] is not None]),
                "independent_minimum_singleton_bytes": statistics.median([
                    r["independent_feasibility"]["minimum_singleton_bytes"] for r in budget_layout_rows
                    if r["independent_feasibility"]["minimum_singleton_bytes"] is not None]),
                "arms": {},
            }
            for method in ("hierarchical", "independent_same_pool", "independent_flat"):
                layout_summary["arms"][method] = {
                    "recall": statistics.mean(r[method]["recall"] for r in budget_layout_rows),
                    "complete": statistics.mean(r[method]["complete"] for r in budget_layout_rows),
                    "empty": sum(not r[method]["selected"] for r in budget_layout_rows),
                    "median_bytes": statistics.median(r[method]["bytes"] for r in budget_layout_rows),
                    "recall_delta_ci": bootstrap_cluster_mean_difference([
                        (clusters[r["qid"]], r["hierarchical"]["recall"], r[method]["recall"])
                        for r in budget_layout_rows]),
                }
            family_result["budget_layout_development"] = {"summary": layout_summary, "rows": budget_layout_rows}
            print(f"  {family} budget layout development: " + json.dumps(layout_summary, sort_keys=True), flush=True)
        if portfolio_rows:
            portfolio_summary = {
                "scope": "exploratory matched-pool development; optimizer timing only; no reader or holdout",
                "queries": len(portfolio_rows), "requested_queries": len(portfolio_qids),
                "baseline_mean_utility": statistics.mean(r["baseline_utility"] for r in portfolio_rows),
                "portfolio_mean_utility": statistics.mean(r["portfolio_utility"] for r in portfolio_rows),
                "strict_utility_improvements": sum(r["portfolio_utility"] > r["baseline_utility"] + 1e-10 for r in portfolio_rows),
                "baseline_mean_recall": statistics.mean(r["baseline_recall"] for r in portfolio_rows),
                "portfolio_mean_recall": statistics.mean(r["portfolio_recall"] for r in portfolio_rows),
                "baseline_complete_recall": statistics.mean(r["baseline_complete"] for r in portfolio_rows),
                "portfolio_complete_recall": statistics.mean(r["portfolio_complete"] for r in portfolio_rows),
                "mean_candidate_gold_recall": statistics.mean(r["candidate_gold_recall"] for r in portfolio_rows),
                "baseline_median_ns": statistics.median(t["greedy_ns"] for r in portfolio_rows for t in r["paired_timings"]),
                "portfolio_median_ns": statistics.median(t["portfolio_ns"] for r in portfolio_rows for t in r["paired_timings"]),
                "recall_difference_ci": bootstrap_cluster_mean_difference([
                    (clusters[r["qid"]], r["baseline_recall"], r["portfolio_recall"]) for r in portfolio_rows]),
                "complete_difference_ci": bootstrap_cluster_mean_difference([
                    (clusters[r["qid"]], float(r["baseline_complete"]), float(r["portfolio_complete"])) for r in portfolio_rows]),
            }
            family_result["portfolio_development"] = {"summary": portfolio_summary, "rows": portfolio_rows}
            print(f"  {family} portfolio development: " + json.dumps(portfolio_summary, sort_keys=True), flush=True)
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
