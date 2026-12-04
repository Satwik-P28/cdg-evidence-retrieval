"""Learnable knowledge addressing, separate from evidence identity.

Two identifiers are deliberately kept apart:

* :func:`evidence_identifier` is the immutable SHA-256 of the exact source
  bytes.  It is the provenance handle; it never changes and it is not meant to
  be compressed into a short semantic code.
* :class:`HierarchicalSemanticIds` and the quantisers here produce *compact
  semantic paths* for routing.  They are learned, may change when a codebook is
  refit, and never substitute for an evidence digest.

Everything is implemented with the standard library so the navigation layer
has no hidden model dependency.  Identifier length is reported in real
tokenizer tokens when ``tiktoken`` is importable and the encoding file is
available; otherwise the result is labelled ``utf8-proxy`` and must not be
reported as tokenizer tokens.
"""

from __future__ import annotations

import functools
import hashlib
import math
import random
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from ..tokenizer import token_texts

ALPHABET = "0123456789abcdefghjkmnpqrstuvwxyz"
_WORD = re.compile(r"[\w]+", re.UNICODE)


def evidence_identifier(source: bytes) -> str:
    """Immutable cryptographic evidence id: SHA-256 of the exact bytes."""
    return hashlib.sha256(source).hexdigest()


@functools.lru_cache(maxsize=50000)
def _tokenize_cached(raw: bytes) -> tuple[str, ...]:
    return token_texts(raw)


def _tokenize(text: str | bytes) -> list[str]:
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    return list(_tokenize_cached(raw))


def random_identifier(key: str, bits: int = 128) -> str:
    """Deterministic random-style identifier (the control arm)."""
    raw = hashlib.blake2b(key.encode("utf-8"), digest_size=bits // 8).digest()
    return raw.hex()


def lexical_identifier(title: str, depth: int = 2) -> str:
    """Deterministic lexical path from a title (the strong non-learned control)."""
    tokens = _tokenize(title.casefold())
    parts = tokens[:depth] or ["untitled"]
    slug = "-".join(part[:24] for part in parts)
    suffix = hashlib.blake2b(title.encode("utf-8"), digest_size=4).hexdigest()
    return f"{slug}-{suffix}"


def _b32(value: int, width: int = 3) -> str:
    chars = []
    for _ in range(width):
        chars.append(ALPHABET[value % 32])
        value //= 32
    return "".join(reversed(chars))


def _hash_feature(token: str, dim: int) -> tuple[int, float]:
    raw = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(raw, "big")
    index = value % dim
    sign = 1.0 if value >> 63 else -1.0
    return index, sign


class HashedTfidfEmbedder:
    """Deterministic sparse TF-IDF feature hashing over ``cdg-word-v1`` tokens."""

    def __init__(self, dim: int = 64):
        if dim < 8:
            raise ValueError("dim must be >= 8")
        self.dim = dim
        self.idf: dict[str, float] = {}
        self.document_count = 0

    def fit(self, documents: Iterable[bytes | str]) -> "HashedTfidfEmbedder":
        counts: dict[str, int] = {}
        total = 0
        for document in documents:
            total += 1
            for token in set(_tokenize(document)):
                counts[token] = counts.get(token, 0) + 1
        self.document_count = total
        self.idf = {
            token: math.log((1 + total) / (1 + df)) + 1.0 for token, df in counts.items()
        }
        return self

    def vector(self, document: bytes | str) -> dict[int, float]:
        tokens = _tokenize(document)
        if not tokens:
            return {}
        tf: dict[str, int] = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        out: dict[int, float] = {}
        for token, count in tf.items():
            index, sign = _hash_feature(token, self.dim)
            weight = (1.0 + math.log(count)) * self.idf.get(token, 1.0)
            out[index] = out.get(index, 0.0) + sign * weight
        norm = math.sqrt(sum(value * value for value in out.values())) or 1.0
        return {index: value / norm for index, value in out.items()}

    def fit_transform(self, documents: Sequence[bytes | str]) -> list[dict[int, float]]:
        self.fit(documents)
        return [self.vector(document) for document in documents]

    def measure_tokens(self, documents: Sequence[bytes | str]) -> int:
        return sum(len(_tokenize(document)) for document in documents)


def _dot(a: Mapping[int, float], b: Mapping[int, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(value * b.get(index, 0.0) for index, value in a.items())


def _norm(vector: Mapping[int, float]) -> float:
    return math.sqrt(sum(value * value for value in vector.values()))


def _cosine(a: Mapping[int, float], b: Mapping[int, float]) -> float:
    denominator = _norm(a) * _norm(b)
    return _dot(a, b) / denominator if denominator else 0.0


def _dense(vector: Mapping[int, float], dim: int) -> list[float]:
    out = [0.0] * dim
    for index, value in vector.items():
        out[index] = value
    return out


def _distance2(a: Sequence[float], b: Sequence[float]) -> float:
    return sum((x - y) * (x - y) for x, y in zip(a, b))


class _KMeans:
    """Small deterministic k-means for dense low-dimensional vectors."""

    def __init__(self, k: int, *, seed: int = 20261204, iterations: int = 12):
        self.k = k
        self.seed = seed
        self.iterations = iterations
        self.centroids: list[list[float]] = []
        self.assignments: list[int] = []

    def fit(self, vectors: Sequence[Sequence[float]]) -> "_KMeans":
        n = len(vectors)
        dim = len(vectors[0]) if vectors else 0
        k = min(self.k, n)
        rng = random.Random(self.seed)
        if n == 0:
            self.centroids, self.assignments = [], []
            return self
        # k-means++ initialisation, deterministic.
        centroids = [list(vectors[rng.randrange(n)])]
        while len(centroids) < k:
            distances = []
            for vector in vectors:
                distances.append(
                    min(_distance2(vector, centroid) for centroid in centroids)
                )
            total = sum(distances)
            if total <= 0:
                centroids.append(list(vectors[rng.randrange(n)]))
                continue
            target = rng.random() * total
            running = 0.0
            chosen = n - 1
            for index, distance in enumerate(distances):
                running += distance
                if running >= target:
                    chosen = index
                    break
            centroids.append(list(vectors[chosen]))
        assignments = [0] * n
        for _ in range(self.iterations):
            changed = False
            for index, vector in enumerate(vectors):
                best = min(
                    range(len(centroids)),
                    key=lambda c: (_distance2(vector, centroids[c]), c),
                )
                if assignments[index] != best:
                    changed = True
                    assignments[index] = best
            sums = [[0.0] * dim for _ in centroids]
            counts = [0] * len(centroids)
            for index, vector in enumerate(vectors):
                cluster = assignments[index]
                counts[cluster] += 1
                row = sums[cluster]
                for position, value in enumerate(vector):
                    row[position] += value
            for cluster in range(len(centroids)):
                if counts[cluster]:
                    centroids[cluster] = [
                        value / counts[cluster] for value in sums[cluster]
                    ]
                else:
                    centroids[cluster] = list(vectors[rng.randrange(n)])
            if not changed:
                break
        self.centroids = centroids
        self.assignments = assignments
        return self

    def predict(self, vector: Sequence[float]) -> int:
        return min(
            range(len(self.centroids)),
            key=lambda index: (_distance2(vector, self.centroids[index]), index),
        )


@dataclass
class PrefixStat:
    prefix: str
    documents: int
    distinct_leaves: int
    dominant_fraction: float


@dataclass
class IdentifierReport:
    method: str
    bits: int
    identifier_bytes: float
    tokenizer: str
    tokens_mean: float
    tokens_p95: float
    lexical_purity: float
    silhouette: float
    stability_unchanged: float | None = None
    prefix_stats: list[PrefixStat] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "bits": self.bits,
            "identifier_bytes": self.identifier_bytes,
            "tokenizer": self.tokenizer,
            "tokens_mean": self.tokens_mean,
            "tokens_p95": self.tokens_p95,
            "lexical_purity": self.lexical_purity,
            "silhouette": self.silhouette,
            "stability_unchanged": self.stability_unchanged,
            "prefix_stats": [stat.__dict__ for stat in self.prefix_stats],
            "extra": self.extra,
        }


_ENCODING = None
_TOKENIZER_NAME = "unavailable"


def _encoding():
    global _ENCODING, _TOKENIZER_NAME
    if _ENCODING is not None:
        return _ENCODING
    try:  # pragma: no cover - depends on optional package and network cache
        import tiktoken

        _ENCODING = tiktoken.get_encoding("cl100k_base")
        _TOKENIZER_NAME = "tiktoken/cl100k_base"
        return _ENCODING
    except Exception:
        _ENCODING = False
        _TOKENIZER_NAME = "utf8-proxy"
        return False


def count_identifier_tokens(identifier: str) -> dict[str, Any]:
    """Tokens, bytes and characters for one identifier.

    ``tokens`` is a real tokenizer count when the optional encoding is
    available.  Otherwise ``tokenizer`` is ``utf8-proxy`` and ``tokens`` is the
    byte length; callers must not report that proxy as a tokenizer count.
    """
    encoding = _encoding()
    raw = identifier.encode("utf-8")
    if encoding:
        return {
            "identifier": identifier,
            "tokens": len(encoding.encode(identifier)),
            "bytes": len(raw),
            "chars": len(identifier),
            "tokenizer": _TOKENIZER_NAME,
        }
    return {
        "identifier": identifier,
        "tokens": len(raw),
        "bytes": len(raw),
        "chars": len(identifier),
        "tokenizer": _TOKENIZER_NAME,
    }


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return float(ordered[index])


class HierarchicalSemanticIds:
    """Two-level k-means semantic paths over hashed TF-IDF embeddings."""

    def __init__(
        self,
        *,
        level1: int = 8,
        level2: int = 8,
        seed: int = 20261204,
        dim: int = 64,
    ):
        self.level1 = level1
        self.level2 = level2
        self.seed = seed
        self.dim = dim
        self.embedder = HashedTfidfEmbedder(dim)
        self.root: _KMeans | None = None
        self.children: dict[int, _KMeans] = {}
        self.keys: list[str] = []
        self.vectors: list[dict[int, float]] = []

    def fit(self, keys: Sequence[str], documents: Sequence[bytes | str]) -> "HierarchicalSemanticIds":
        if len(keys) != len(documents):
            raise ValueError("keys and documents must align")
        self.keys = list(keys)
        self.vectors = self.embedder.fit_transform(documents)
        dense = [_dense(vector, self.dim) for vector in self.vectors]
        self.root = _KMeans(min(self.level1, max(1, len(keys))), seed=self.seed).fit(dense)
        self.children = {}
        for cluster in range(len(self.root.centroids)):
            members = [
                index for index, assignment in enumerate(self.root.assignments) if assignment == cluster
            ]
            if not members:
                continue
            self.children[cluster] = _KMeans(
                min(self.level2, len(members)), seed=self.seed + cluster + 1
            ).fit([dense[index] for index in members])
        return self

    def encode_vector(self, vector: Mapping[int, float]) -> str:
        if self.root is None:
            raise RuntimeError("codebook is not fitted")
        dense = _dense(vector, self.dim)
        first = self.root.predict(dense)
        child = self.children.get(first)
        second = child.predict(dense) if child is not None else 0
        return f"{_b32(first, 2)}-{_b32(second, 2)}"

    def encode_document(self, document: bytes | str) -> str:
        return self.encode_vector(self.embedder.vector(document))

    def path_of(self, key: str) -> str:
        index = self.keys.index(key)
        return self.encode_vector(self.vectors[index])

    def paths(self) -> list[str]:
        return [self.encode_vector(vector) for vector in self.vectors]

    def centroids(self) -> list[dict[int, float]]:
        """Leaf centroids as sparse vectors (root/child concatenation)."""
        out = []
        for first, child in sorted(self.children.items()):
            for second, centroid in enumerate(child.centroids):
                sparse = {index: value for index, value in enumerate(centroid) if value}
                out.append(
                    {
                        "path": f"{_b32(first, 2)}-{_b32(second, 2)}",
                        "vector": sparse,
                    }
                )
        return out


class ProductQuantizer:
    """Product quantisation over dense hashed embeddings (m subspaces, k codes)."""

    def __init__(self, dim: int, subspaces: int = 4, codes: int = 8, seed: int = 20261204):
        if dim % subspaces:
            raise ValueError("dim must be divisible by subspaces")
        self.dim = dim
        self.subspaces = subspaces
        self.codes = codes
        self.seed = seed
        self.codebooks: list[_KMeans] = []
        self.width = dim // subspaces

    def fit(self, vectors: Sequence[Sequence[float]]) -> "ProductQuantizer":
        self.codebooks = []
        for subspace in range(self.subspaces):
            start = subspace * self.width
            block = [list(vector[start : start + self.width]) for vector in vectors]
            self.codebooks.append(
                _KMeans(min(self.codes, len(block)), seed=self.seed + subspace).fit(block)
            )
        return self

    def encode(self, vector: Sequence[float]) -> str:
        digits = []
        for subspace, codebook in enumerate(self.codebooks):
            start = subspace * self.width
            code = codebook.predict(vector[start : start + self.width])
            digits.append(ALPHABET[code % 32])
        return "".join(digits)

    def reconstruct(self, code: str) -> list[float]:
        out: list[float] = []
        for subspace, character in enumerate(code):
            index = ALPHABET.index(character)
            centroid = self.codebooks[subspace].centroids[index]
            out.extend(centroid)
        return out

    def mse(self, vectors: Sequence[Sequence[float]]) -> float:
        if not vectors:
            return 0.0
        total = 0.0
        for vector in vectors:
            reconstructed = self.reconstruct(self.encode(vector))
            total += sum((a - b) ** 2 for a, b in zip(vector, reconstructed))
        return total / len(vectors)


class ResidualVectorQuantizer:
    """Two-stage residual vector quantiser over dense embeddings."""

    def __init__(self, dim: int, coarse: int = 8, fine: int = 8, seed: int = 20261204):
        self.dim = dim
        self.coarse = coarse
        self.fine = fine
        self.seed = seed
        self.coarse_model: _KMeans | None = None
        self.fine_model: _KMeans | None = None

    def fit(self, vectors: Sequence[Sequence[float]]) -> "ResidualVectorQuantizer":
        self.coarse_model = _KMeans(min(self.coarse, len(vectors)), seed=self.seed).fit(vectors)
        residuals = []
        for vector in vectors:
            centre = self.coarse_model.centroids[self.coarse_model.predict(vector)]
            residuals.append([a - b for a, b in zip(vector, centre)])
        self.fine_model = _KMeans(min(self.fine, len(vectors)), seed=self.seed + 1).fit(residuals)
        return self

    def encode(self, vector: Sequence[float]) -> str:
        if self.coarse_model is None or self.fine_model is None:
            raise RuntimeError("codebook is not fitted")
        coarse = self.coarse_model.predict(vector)
        centre = self.coarse_model.centroids[coarse]
        residual = [a - b for a, b in zip(vector, centre)]
        fine = self.fine_model.predict(residual)
        return f"{ALPHABET[coarse % 32]}{ALPHABET[fine % 32]}"

    def reconstruct(self, code: str) -> list[float]:
        coarse = ALPHABET.index(code[0])
        fine = ALPHABET.index(code[1])
        return [
            a + b
            for a, b in zip(
                self.coarse_model.centroids[coarse], self.fine_model.centroids[fine]
            )
        ]

    def mse(self, vectors: Sequence[Sequence[float]]) -> float:
        if not vectors:
            return 0.0
        total = 0.0
        for vector in vectors:
            reconstructed = self.reconstruct(self.encode(vector))
            total += sum((a - b) ** 2 for a, b in zip(vector, reconstructed))
        return total / len(vectors)


def silhouette_score(vectors: Sequence[Mapping[int, float]], assignments: Sequence[int]) -> float:
    """Mean cosine margin between own centroid and the nearest other centroid."""
    if not vectors:
        return 0.0
    groups: dict[int, list[int]] = {}
    for index, cluster in enumerate(assignments):
        groups.setdefault(cluster, []).append(index)
    centroids: dict[int, dict[int, float]] = {}
    for cluster, members in groups.items():
        sums: dict[int, float] = {}
        for index in members:
            for position, value in vectors[index].items():
                sums[position] = sums.get(position, 0.0) + value
        norm = math.sqrt(sum(value * value for value in sums.values())) or 1.0
        centroids[cluster] = {position: value / norm for position, value in sums.items()}
    total = 0.0
    for index, vector in enumerate(vectors):
        own = assignments[index]
        own_similarity = _cosine(vector, centroids[own])
        other = max(
            (_cosine(vector, centroid) for cluster, centroid in centroids.items() if cluster != own),
            default=0.0,
        )
        total += own_similarity - other
    return total / len(vectors)


def prefix_purity(paths: Sequence[str], assignments: Sequence[int], depth: int) -> float:
    """Fraction of documents in the dominant true cluster under each prefix."""
    groups: dict[str, list[int]] = {}
    for path, cluster in zip(paths, assignments):
        groups.setdefault("-".join(path.split("-")[:depth]), []).append(cluster)
    if not groups:
        return 0.0
    weighted = 0.0
    for members in groups.values():
        counts: dict[int, int] = {}
        for cluster in members:
            counts[cluster] = counts.get(cluster, 0) + 1
        weighted += max(counts.values())
    return weighted / len(paths)
