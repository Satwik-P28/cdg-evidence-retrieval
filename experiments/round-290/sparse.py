"""R273: true sparse temporal execution, measured against the dense layout.

The R270 implementation (``experiments/round-268/algebra.py``) stores one dense
integer per version for every distinct coverage vector and scans all ``V``
entries for each occupied slab.  The mathematical proposal is a *sparse event
vector*: only the versions whose coverage changes carry a coefficient.

This module implements both layouts over the same slab partition and the same
deduplicated vector ids, so the only difference under test is the temporal
representation.  Work is counted where the interpreter actually spends it:

``slab_lookups``          bisections performed to place the reference occurrences
``occupied_slabs``        slabs whose occurrence count is nonzero
``unique_vectors``        distinct vector ids referenced by the query
``dict_ops``              weight-aggregation dictionary operations (sparse only)
``dense_entries_visited`` versions scanned in the dense layout
``nz_visited``            nonzero temporal coefficients visited (sparse only)
``mul_add``               multiply-accumulate operations actually executed
``prefix_adds``           temporal prefix-sum additions
``bytes_read``            serialized vector-block bytes touched by the query

``nz_visited`` is never used as a substitute for ``mul_add``: the sparse kernel
also reports the dense entry count it avoided.
"""

from __future__ import annotations

import bisect


def occupied_slabs(occ, slabs):
    """``[(slab_index, occurrence_count)]`` for reference starts ``occ``."""
    out = []
    for s in range(len(slabs) - 1):
        k = bisect.bisect_left(occ, slabs[s + 1]) - bisect.bisect_left(occ, slabs[s])
        if k:
            out.append((s, k))
    return out


def sparsify(dense_vec):
    """Nonzero positions and values of one dense temporal vector."""
    pos = []
    val = []
    for i, x in enumerate(dense_vec):
        if x:
            pos.append(i)
            val.append(x)
    return pos, val


def aggregate_weights(vec_ids, occupied):
    """Combine the occurrence counts of every slab referencing the same vector."""
    w = {}
    for s, k in occupied:
        vid = vec_ids[s]
        w[vid] = w.get(vid, 0) + k
    return w


def _prefix(counts):
    run = 0
    for v in range(len(counts)):
        run += counts[v]
        counts[v] = run
    return counts


class DenseKernel:
    """R270 layout: dense temporal vectors, one integer per version."""

    __slots__ = ("slabs", "vec_ids", "diffs", "n_versions", "m", "n",
                 "vec_bytes", "kind")

    def __init__(self, slabs, vec_ids, diffs, n_versions, m, n, vec_bytes=None):
        self.slabs = list(slabs)
        self.vec_ids = list(vec_ids)
        self.diffs = [list(d) for d in diffs]
        self.n_versions = n_versions
        self.m = m
        self.n = n
        self.vec_bytes = list(vec_bytes) if vec_bytes else [0] * len(self.diffs)
        self.kind = "dense"

    @classmethod
    def build(cls, slabs, vec_ids, diffs, n_versions, m, n, vec_bytes=None):
        return cls(slabs, vec_ids, diffs, n_versions, m, n, vec_bytes)

    def nz_counts(self):
        return [sum(1 for x in d if x) for d in self.diffs]

    def count(self, occ):
        V = self.n_versions
        work = {"slab_lookups": 0, "occupied_slabs": 0, "unique_vectors": 0,
                "dict_ops": 0, "dense_entries_visited": 0, "nz_visited": 0,
                "mul_add": 0, "prefix_adds": 0, "bytes_read": 0,
                "vectors_visited": 0}
        counts = [0] * V
        work["slab_lookups"] = len(self.slabs) - 1
        occupied = occupied_slabs(occ, self.slabs)
        work["occupied_slabs"] = len(occupied)
        seen = set()
        for s, k in occupied:
            vid = self.vec_ids[s]
            d = self.diffs[vid]
            if vid not in seen:
                seen.add(vid)
                work["bytes_read"] += self.vec_bytes[vid]
                work["vectors_visited"] += 1
            work["dense_entries_visited"] += len(d)
            for v in range(V):
                counts[v] += k * d[v]
            work["mul_add"] += V
        work["unique_vectors"] = len(seen)
        _prefix(counts)
        work["prefix_adds"] = V
        return counts, work


class SparseKernel:
    """Sparse event layout: coefficients only where coverage changes."""

    __slots__ = ("slabs", "vec_ids", "nz_pos", "nz_val", "n_versions", "m", "n",
                 "vec_bytes", "kind", "_nz_count")

    def __init__(self, slabs, vec_ids, nz_pos, nz_val, n_versions, m, n,
                 vec_bytes=None):
        self.slabs = list(slabs)
        self.vec_ids = list(vec_ids)
        self.nz_pos = [list(p) for p in nz_pos]
        self.nz_val = [list(v) for v in nz_val]
        self.n_versions = n_versions
        self.m = m
        self.n = n
        self.vec_bytes = list(vec_bytes) if vec_bytes else [0] * len(self.nz_pos)
        self.kind = "sparse"
        self._nz_count = [len(p) for p in self.nz_pos]

    @classmethod
    def from_dense(cls, slabs, vec_ids, diffs, n_versions, m, n, vec_bytes=None):
        pairs = [sparsify(d) for d in diffs]
        return cls(slabs, vec_ids, [p for p, _v in pairs], [v for _p, v in pairs],
                   n_versions, m, n, vec_bytes)

    def nz_counts(self):
        return list(self._nz_count)

    def count(self, occ):
        """Visit each distinct vector once, weighted by its slabs' counts."""
        V = self.n_versions
        work = {"slab_lookups": 0, "occupied_slabs": 0, "unique_vectors": 0,
                "dict_ops": 0, "dense_entries_visited": 0, "nz_visited": 0,
                "mul_add": 0, "prefix_adds": 0, "bytes_read": 0,
                "vectors_visited": 0}
        counts = [0] * V
        work["slab_lookups"] = len(self.slabs) - 1
        occupied = occupied_slabs(occ, self.slabs)
        work["occupied_slabs"] = len(occupied)
        w = aggregate_weights(self.vec_ids, occupied)
        work["dict_ops"] = len(occupied) + len(w)
        work["unique_vectors"] = len(w)
        work["vectors_visited"] = len(w)
        for vid, weight in w.items():
            pos = self.nz_pos[vid]
            val = self.nz_val[vid]
            work["nz_visited"] += len(pos)
            work["mul_add"] += len(pos)
            work["bytes_read"] += self.vec_bytes[vid]
            for j in range(len(pos)):
                counts[pos[j]] += weight * val[j]
        _prefix(counts)
        work["prefix_adds"] = V
        return counts, work
