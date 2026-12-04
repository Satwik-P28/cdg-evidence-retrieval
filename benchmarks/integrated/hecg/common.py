"""Shared measurement utilities for the HECG development suite.

Nothing here produces a claim by itself.  The helpers exist so every arm uses
the same tokenizer, BM25 implementation, store reader, byte counter and
bootstrap routine.  Raw data and model state stay in the configured cache;
only JSON measurements and receipts enter the repository.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sqlite3
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from cdg.hecg.datasets import Corpus, EvidenceDocument, QueryCase
from cdg.hecg.ids import HashedTfidfEmbedder
from cdg.hecg.store import HierarchicalStore, StoreConfig
from cdg.tokenizer import token_texts

TOKEN_CACHE: dict[str, tuple[str, ...]] = {}


def tokens_of(text: str) -> tuple[str, ...]:
    cached = TOKEN_CACHE.get(text)
    if cached is None:
        cached = token_texts(text.encode("utf-8"))
        if len(TOKEN_CACHE) < 200_000:
            TOKEN_CACHE[text] = cached
    return cached


class BM25Index:
    """Standard BM25 (k1=1.2, b=0.75); identical across every arm."""

    def __init__(self, documents: Mapping[str, bytes]):
        self.doc_ids = sorted(documents)
        self.counts: dict[str, dict[str, int]] = {}
        self.lengths: dict[str, int] = {}
        df: dict[str, int] = {}
        for doc_id in self.doc_ids:
            text = documents[doc_id].decode("utf-8", errors="ignore")
            terms = tokens_of(text)
            counter: dict[str, int] = {}
            for term in terms:
                counter[term] = counter.get(term, 0) + 1
            self.counts[doc_id] = counter
            self.lengths[doc_id] = len(terms)
            for term in counter:
                df[term] = df.get(term, 0) + 1
        self.n = len(self.doc_ids)
        self.avg = (sum(self.lengths.values()) / self.n) if self.n else 1.0
        self.idf = {
            term: math.log(1.0 + (self.n - count + 0.5) / (count + 0.5))
            for term, count in df.items()
        }

    def score(self, query: str, doc_id: str) -> float:
        counter = self.counts[doc_id]
        length_norm = 1.2 * (0.25 + 0.75 * self.lengths[doc_id] / self.avg)
        total = 0.0
        for term in set(tokens_of(query)):
            tf = counter.get(term, 0)
            if tf:
                total += self.idf.get(term, 0.0) * tf * 2.2 / (tf + length_norm)
        return total

    def search(
        self, query: str, k: int = 20, allowed: set[str] | None = None
    ) -> list[tuple[str, float]]:
        pool = self.doc_ids if allowed is None else [doc_id for doc_id in self.doc_ids if doc_id in allowed]
        scored = [(doc_id, self.score(query, doc_id)) for doc_id in pool]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:k]


@dataclass
class RawPack:
    """Uncompressed content-addressed-ish pack used as the conventional arm."""

    offsets: dict[str, tuple[int, int]] = field(default_factory=dict)
    blob: bytes = b""
    last_bytes_read: int = 0
    total_bytes: int = 0

    @classmethod
    def build(cls, documents: Mapping[str, bytes]) -> "RawPack":
        blob = bytearray()
        offsets: dict[str, tuple[int, int]] = {}
        for doc_id in sorted(documents):
            start = len(blob)
            blob += documents[doc_id]
            offsets[doc_id] = (start, len(documents[doc_id]))
        pack = cls(offsets=offsets, blob=bytes(blob))
        pack.total_bytes = len(pack.blob) + 8 * len(offsets) + 64 * len(offsets)
        return pack

    def get(self, doc_id: str) -> bytes:
        start, length = self.offsets[doc_id]
        self.last_bytes_read += length
        data = self.blob[start : start + length]
        if hashlib.sha256(data).hexdigest() != doc_id:
            raise ValueError("raw pack digest mismatch")
        return data

    def reset(self) -> None:
        self.last_bytes_read = 0


@dataclass
class ArchiveArm:
    """One zstd frame over the whole corpus: a non-random-access bound."""

    total_bytes: int
    chunk_bytes: int
    manifest_bytes: int


def zstd_archive(documents: Mapping[str, bytes], level: int = 19) -> ArchiveArm:
    import zstandard as zstd

    payload = bytearray()
    offsets = []
    for doc_id in sorted(documents):
        payload += documents[doc_id]
        offsets.append([doc_id, len(documents[doc_id])])
    compressor = zstd.ZstdCompressor(level=level, write_checksum=True)
    compressed = compressor.compress(bytes(payload))
    manifest = json.dumps(offsets, separators=(",", ":")).encode()
    stored_manifest = zstd.ZstdCompressor(level=level).compress(manifest)
    return ArchiveArm(
        total_bytes=len(compressed) + len(stored_manifest) + 4,
        chunk_bytes=len(compressed),
        manifest_bytes=len(stored_manifest) + 4,
    )


def sqlite_fts5_bytes(documents: Mapping[str, bytes]) -> dict[str, Any]:
    """Conventional SQLite + FTS5 baseline, measured after VACUUM."""
    import tempfile

    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "cdg-hecg-fts5.sqlite"
        connection = sqlite3.connect(path)
        try:
            connection.execute("PRAGMA journal_mode=DELETE")
            connection.execute("CREATE TABLE docs(id TEXT PRIMARY KEY, source BLOB NOT NULL)")
            connection.execute(
                "CREATE VIRTUAL TABLE fts USING fts5(id UNINDEXED, body, tokenize='unicode61')"
            )
            rows = [
                (doc_id, documents[doc_id], documents[doc_id].decode("utf-8", errors="ignore"))
                for doc_id in sorted(documents)
            ]
            connection.executemany("INSERT INTO docs(id, source) VALUES (?, ?)", [(row[0], row[1]) for row in rows])
            connection.executemany("INSERT INTO fts(id, body) VALUES (?, ?)", [(row[0], row[2]) for row in rows])
            connection.commit()
            connection.execute("VACUUM")
            connection.commit()
            size = path.stat().st_size
            page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            page_count = connection.execute("PRAGMA page_count").fetchone()[0]
            fts_rows = connection.execute("SELECT count(*) FROM fts").fetchone()[0]
        finally:
            connection.close()
        return {
            "total_bytes": size,
            "page_size": page_size,
            "page_count": page_count,
            "fts_rows": fts_rows,
            "documents": len(documents),
        }


@dataclass
class BuiltArm:
    name: str
    store: HierarchicalStore | None
    raw: RawPack | None = None
    build_seconds: float = 0.0
    peak_memory_bytes: int = 0
    report: dict[str, Any] = field(default_factory=dict)

    def get(self, doc_id: str) -> bytes:
        if self.store is not None:
            return self.store.get(doc_id)
        if self.raw is not None:
            return self.raw.get(doc_id)
        raise RuntimeError("arm has no reader")

    def read_range(self, doc_id: str, start: int, end: int) -> dict[str, Any]:
        if self.store is not None:
            return self.store.read_range(doc_id, start, end)
        if self.raw is not None:
            data = self.get(doc_id)
            return {
                "bytes": data[start:end],
                "chunks_touched": 1,
                "verified_whole_source": True,
            }
        raise RuntimeError("arm has no reader")

    def reset_stats(self) -> None:
        if self.store is not None:
            self.store.reset_read_stats()
        if self.raw is not None:
            self.raw.reset()

    @property
    def bytes_read(self) -> int:
        if self.store is not None:
            return self.store.last_read_bytes
        return self.raw.last_bytes_read if self.raw else 0

    @property
    def decompressed_bytes(self) -> int:
        if self.store is not None:
            return self.store.last_decompressed_bytes
        return self.raw.last_bytes_read if self.raw else 0


def arm_config(name: str) -> StoreConfig:
    if name == "independent":
        return StoreConfig(chunking="whole", dict_mode="none", level=19, max_delta_depth=0)
    if name == "independent_cdc":
        return StoreConfig(chunking="cdc", dict_mode="none", level=19, average_chunk=1024, max_delta_depth=0)
    if name == "grouped_lexical":
        return StoreConfig(chunking="whole", dict_mode="group", level=19, group_size=32, leaf_dict_bytes=8192, max_delta_depth=0)
    if name == "grouped_semantic":
        return StoreConfig(chunking="whole", dict_mode="group", level=19, group_size=32, leaf_dict_bytes=8192, max_delta_depth=0)
    if name == "global_semantic":
        # One corpus-wide shared Zstandard dictionary.  A development sweep
        # found that 25 small group dictionaries cost more than they saved on
        # these corpora; the global arm is the strong shared-dictionary control.
        return StoreConfig(
            chunking="whole",
            dict_mode="group",
            level=19,
            group_size=10**9,
            leaf_dict_bytes=32768,
            max_delta_depth=0,
        )
    if name == "shared_semantic":
        return StoreConfig(chunking="cdc", dict_mode="group", level=19, average_chunk=1024, group_size=32, leaf_dict_bytes=8192, max_delta_depth=2)
    if name == "hierarchical_semantic":
        return StoreConfig(
            chunking="cdc",
            dict_mode="hierarchical",
            level=19,
            average_chunk=1024,
            group_size=32,
            leaf_dict_bytes=8192,
            parent_dict_bytes=16384,
            max_dict_depth=2,
            max_delta_depth=2,
            parent_fanout=8,
        )
    raise ValueError(f"unknown arm {name}")


def build_arm(
    name: str,
    corpus: Corpus,
    group_keys: Mapping[str, str] | None = None,
) -> BuiltArm:
    import tracemalloc

    if name == "raw":
        tracemalloc.start()
        started = time.perf_counter()
        raw = RawPack.build({document.evidence_id: document.source for document in corpus.documents})
        seconds = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return BuiltArm(
            name=name,
            store=None,
            raw=raw,
            build_seconds=seconds,
            peak_memory_bytes=peak,
            report={"total_bytes": raw.total_bytes, "logical_bytes": sum(len(d.source) for d in corpus.documents)},
        )
    groups = group_keys or {document.evidence_id: document.key for document in corpus.documents}
    bundles = [
        (document.key, document.source, groups.get(document.evidence_id, document.family), document.version or "")
        for document in corpus.documents
    ]
    tracemalloc.start()
    started = time.perf_counter()
    store = HierarchicalStore.build(bundles, arm_config(name))
    seconds = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return BuiltArm(
        name=name,
        store=store,
        build_seconds=seconds,
        peak_memory_bytes=peak,
        report=store.storage_report(),
    )


def semantic_group_keys(
    corpus: Corpus,
    *,
    dim: int = 48,
    level1: int = 12,
    level2: int = 8,
    fit_limit: int = 1200,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Transductive semantic groups; no query labels are used.

    The codebook is fit on a deterministic hash-ordered sample so the cost is
    bounded on large corpora, then every document is encoded with the frozen
    codebook.  This is unsupervised corpus structure, not query supervision.
    """
    documents = corpus.documents
    embedder = HashedTfidfEmbedder(dim)
    vectors = embedder.fit_transform([document.source for document in documents])
    from cdg.hecg.ids import HierarchicalSemanticIds, silhouette_score

    ordered = sorted(documents, key=lambda document: hashlib.sha256(document.evidence_id.encode()).hexdigest())
    sample = ordered[: min(fit_limit, len(ordered))]
    hierarchical = HierarchicalSemanticIds(
        level1=min(level1, max(1, len(sample))), level2=level2, dim=dim
    ).fit([document.evidence_id for document in sample], [document.source for document in sample])
    path_by_id = {
        document.evidence_id: hierarchical.encode_document(document.source)
        for document in documents
    }
    paths = [path_by_id[document.evidence_id] for document in documents]
    first = [int(path.split("-")[0], 32) for path in paths]
    return path_by_id, {
        "paths": len(set(paths)),
        "silhouette": silhouette_score(vectors, first),
        "fit_documents": len(sample),
        "embedder_tokens": sum(
            len(tokens_of(document.source.decode("utf-8", errors="ignore"))) for document in documents
        ),
    }


def lexical_group_keys(corpus: Corpus) -> dict[str, str]:
    """Deterministic title-prefix grouping: the non-semantic control."""
    keys = {}
    for document in corpus.documents:
        words = tokens_of(document.title.casefold()) or ("untitled",)
        keys[document.evidence_id] = f"{document.family}/{words[0][:16]}/{hashlib.sha256(document.title.encode()).hexdigest()[:6]}"
    return keys


def random_group_keys(corpus: Corpus) -> dict[str, str]:
    return {
        document.evidence_id: hashlib.sha256(document.evidence_id.encode()).hexdigest()[:16]
        for document in corpus.documents
    }


def document_bytes_map(corpus: Corpus) -> dict[str, bytes]:
    return {document.evidence_id: document.source for document in corpus.documents}


@dataclass
class AddressSpace:
    embedder: HashedTfidfEmbedder
    codebook: Any
    path_by_id: dict[str, str]
    vector_by_id: dict[str, dict[int, float]]
    classes: list[str]
    class_index: dict[str, int]
    leaf_keys: list[list[float]]
    root_paths: list[str]
    root_keys: list[list[float]]
    root_index: dict[str, int]
    path_root: dict[str, str]
    child_paths: dict[int, list[str]]
    fit_seconds: float


def build_address_space(
    corpus: Corpus,
    *,
    dim: int = 48,
    level1: int = 12,
    level2: int = 8,
    fit_limit: int = 900,
    seed: int = 20261204,
) -> AddressSpace:
    """Fit the unsupervised document codebook once and encode every document."""
    import time

    from cdg.hecg.ids import HierarchicalSemanticIds, _dense, _KMeans

    started = time.perf_counter()
    documents = corpus.documents
    embedder = HashedTfidfEmbedder(dim)
    vectors = embedder.fit_transform([document.source for document in documents])
    vector_by_id = {document.evidence_id: vector for document, vector in zip(documents, vectors)}
    ordered = sorted(
        documents, key=lambda document: hashlib.sha256(document.evidence_id.encode()).hexdigest()
    )
    sample = ordered[: min(fit_limit, len(ordered))]
    codebook = HierarchicalSemanticIds(
        level1=min(level1, max(1, len(sample))), level2=level2, dim=dim, seed=seed
    ).fit([document.evidence_id for document in sample], [document.source for document in sample])
    path_by_id = {
        document.evidence_id: codebook.encode_vector(vector_by_id[document.evidence_id])
        for document in documents
    }
    classes = sorted(set(path_by_id.values()))
    class_index = {path: index for index, path in enumerate(classes)}
    leaf_keys: list[list[float]] = []
    root_paths = sorted({path.split("-")[0] for path in classes})
    root_index = {root: index for index, root in enumerate(root_paths)}
    path_root = {path: path.split("-")[0] for path in classes}
    root_keys = [[0.0] * dim for _ in root_paths]
    root_counts = [0] * len(root_paths)
    child_paths: dict[int, list[str]] = {}
    for path in classes:
        root_code, child_code = path.split("-")
        root = int(root_code, 32)
        child = int(child_code, 32)
        model = codebook.children.get(root)
        if model is not None and child < len(model.centroids):
            leaf_keys.append(list(model.centroids[child]))
        else:
            leaf_keys.append([0.0] * dim)
        child_paths.setdefault(root, []).append(path)
    for path, key in zip(classes, leaf_keys):
        root = path_root[path]
        slot = root_index[root]
        root_counts[slot] += 1
        for index, value in enumerate(key):
            root_keys[slot][index] += value
    for slot, count in enumerate(root_counts):
        if count:
            norm = math.sqrt(sum(value * value for value in root_keys[slot])) or 1.0
            root_keys[slot] = [value / (count * norm) for value in root_keys[slot]]
    return AddressSpace(
        embedder=embedder,
        codebook=codebook,
        path_by_id=path_by_id,
        vector_by_id=vector_by_id,
        classes=classes,
        class_index=class_index,
        leaf_keys=leaf_keys,
        root_paths=root_paths,
        root_keys=root_keys,
        root_index=root_index,
        path_root=path_root,
        child_paths=child_paths,
        fit_seconds=time.perf_counter() - started,
    )


def bm25_index_bytes(documents: Mapping[str, bytes]) -> dict[str, int]:
    """Serialized size of the retrieval index that every arm needs.

    The same index is shared by every HECG arm, so charging it once per arm is
    the honest end-to-end comparison.  The charged number is the Zstandard-19
    size of the canonical index payload; the raw JSON size is reported too.
    """
    import json
    import zstandard as zstd

    index = BM25Index(documents)
    payload = {
        "doc_ids": index.doc_ids,
        "lengths": {doc_id: index.lengths[doc_id] for doc_id in index.doc_ids},
        "counts": {doc_id: {str(term): count for term, count in index.counts[doc_id].items()} for doc_id in index.doc_ids},
        # IDF is derived from counts and N; storing it would charge the same
        # recomputable table twice (AUD-6).
        "avg": index.avg,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    compressed = zstd.ZstdCompressor(level=19).compress(raw)
    return {"raw_bytes": len(raw), "zstd_bytes": len(compressed)}


def percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = fraction * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower))


def bootstrap_cluster_median_ratio(
    paired: Sequence[tuple[str, float, float]],
    *,
    iterations: int = 1000,
    seed: int = 20261204,
) -> dict[str, Any]:
    """Cluster bootstrap of the paired latency ratio (baseline / candidate)."""
    clusters: dict[str, list[float]] = {}
    for cluster, baseline, candidate in paired:
        if candidate <= 0 or baseline <= 0:
            continue
        clusters.setdefault(cluster, []).append(baseline / candidate)
    names = sorted(clusters)
    if not names:
        return {"median": None, "low": None, "high": None, "clusters": 0, "n": 0}
    observed = statistics.median(value for values in clusters.values() for value in values)
    rng = random.Random(seed)
    samples = []
    for _ in range(iterations):
        drawn = []
        for _ in range(len(names)):
            drawn.extend(clusters[names[rng.randrange(len(names))]])
        if drawn:
            samples.append(statistics.median(drawn))
    samples.sort()
    return {
        "median": observed,
        "low": samples[int(0.025 * (len(samples) - 1))] if samples else None,
        "high": samples[int(0.975 * (len(samples) - 1))] if samples else None,
        "clusters": len(names),
        "n": sum(len(values) for values in clusters.values()),
        "iterations": iterations,
    }


def bootstrap_cluster_mean_difference(
    paired: Sequence[tuple[str, float, float]],
    *,
    iterations: int = 1000,
    seed: int = 20261204,
) -> dict[str, Any]:
    """Paired cluster bootstrap of the mean candidate-minus-baseline difference.

    A median of per-query differences is zero whenever more than half the
    queries are tied, which made the earlier recall interval degenerate.  The
    mean is the quantity the recall point estimate reports, and clustering by
    source keeps repeated evidence from the same document together.
    """
    clusters: dict[str, list[float]] = {}
    for cluster, baseline, candidate in paired:
        clusters.setdefault(cluster, []).append(candidate - baseline)
    names = sorted(clusters)
    if not names:
        return {"mean": None, "low": None, "high": None, "clusters": 0, "n": 0}
    observed = statistics.mean(value for values in clusters.values() for value in values)
    rng = random.Random(seed)
    samples = []
    for _ in range(iterations):
        drawn = []
        for _ in range(len(names)):
            drawn.extend(clusters[names[rng.randrange(len(names))]])
        if drawn:
            samples.append(statistics.mean(drawn))
    samples.sort()
    return {
        "mean": observed,
        "low": samples[int(0.025 * (len(samples) - 1))] if samples else None,
        "high": samples[int(0.975 * (len(samples) - 1))] if samples else None,
        "clusters": len(names),
        "n": sum(len(values) for values in clusters.values()),
        "iterations": iterations,
    }


def address_model_bytes(space: "AddressSpace", router: Any | None = None) -> dict[str, int]:
    """Serialized bytes of the semantic address model used by D/E/F.

    Document vectors are derived from the stored source and are not charged;
    codebooks, root keys, the id-to-path table and learned router weights are
    retained artifacts and must be paid for.  Zstandard-19 is used to match the
    other storage measurements.
    """
    import json
    import zstandard as zstd

    payload: dict[str, Any] = {
        "classes": space.classes,
        "leaf_keys": [[round(value, 6) for value in key] for key in space.leaf_keys],
        "root_paths": space.root_paths,
        "root_keys": [[round(value, 6) for value in key] for key in space.root_keys],
        "path_by_id": space.path_by_id,
        "child_paths": {str(key): value for key, value in space.child_paths.items()},
    }
    if router is not None:
        payload["router"] = {
            "dim": router.dim,
            "weights": [[round(value, 6) for value in row] for row in router.weights],
            "bias": [round(value, 6) for value in router.bias],
        }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return {
        "raw_bytes": len(raw),
        "zstd_bytes": len(zstd.ZstdCompressor(level=19).compress(raw)),
    }


def cluster_of(query: QueryCase, documents: Mapping[str, EvidenceDocument]) -> str:
    if query.gold_docs:
        document = documents.get(query.gold_docs[0])
        if document:
            return f"{query.family}:{hashlib.sha256(document.title.encode()).hexdigest()[:10]}"
        return f"{query.family}:{query.gold_docs[0][:10]}"
    return f"{query.family}:{query.qid[:10]}"


def recall_at_k(ranked: Sequence[str], gold: Sequence[str], k: int) -> float:
    if not gold:
        return 0.0
    top = set(ranked[:k])
    return sum(1 for doc in gold if doc in top) / len(gold)


def exact_span_check(arm: BuiltArm, corpus: Corpus, query: QueryCase) -> dict[str, Any]:
    """Fetch every gold span and verify the exact bytes against the source."""
    documents = {document.evidence_id: document for document in corpus.documents}
    verified = 0
    bytes_read = 0
    decompressed = 0
    misses = []
    for span in query.gold_spans:
        document = documents.get(span.evidence_id)
        if document is None:
            misses.append(span.evidence_id)
            continue
        result = arm.read_range(span.evidence_id, span.start, span.end)
        expected = document.source[span.start : span.end]
        if result["bytes"] != expected:
            raise ValueError("gold span reconstruction mismatch")
        verified += 1
        bytes_read += arm.bytes_read
        decompressed += arm.decompressed_bytes
    return {
        "spans": len(query.gold_spans),
        "verified": verified,
        "bytes_read": bytes_read,
        "decompressed": decompressed,
        "misses": misses,
    }


def json_dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
