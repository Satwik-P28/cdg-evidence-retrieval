"""R269/R270: exact copied-interval algebra and three independent counting kernels.

Objects
-------
A *reference* is a token sequence ``A`` (length ``N``).  A *version* is a token
sequence ``B`` (length ``n``) plus a set of copied intervals ``(ref, a, b, l)``
meaning ``B[b:b+l] == A[a:a+l]`` exactly, and a set of literal positions (the
complement).  Intervals are monotone in both coordinates and disjoint in the
destination, which is what a validated copy/literal script yields.

For a phrase ``q`` of ``m`` tokens and a reference occurrence list
``O_A(q)`` (sorted starts), the *copied* count of ``q`` in a version is

    C(q, a, l) = rank(O_A(q), a + l - m + 1) - rank(O_A(q), a)

summed over the version's intervals with ``l >= m``, where ``rank(x)`` counts
occurrences with start strictly below ``x``.  This counts exactly the reference
occurrences fully contained in ``[a, a+l)``.

Everything here is exact integer arithmetic over token sequences; no floats and
no construction-time cache is needed by the counting paths.
"""

from __future__ import annotations

import bisect
from collections import defaultdict

# ------------------------------------------------------------------ alignment
def valid_decomposition(intervals, n):
    """True when ``intervals`` are monotone and non-overlapping in the destination."""
    prev_b = 0
    for _a, b, l in intervals:
        if l <= 0 or b < prev_b or b + l > n:
            return False
        prev_b = b + l
    return prev_b <= n


def segments(intervals, n):
    """Maximal segments of the destination, in order.

    Returns a list of ``("copy", a, b, l, index)`` / ``("lit", b, l, -1)`` tuples.
    The number of maximal segments is what the boundary bounds are stated in
    terms of (copied and literal segments together).
    """
    out = []
    pos = 0
    for k, (a, b, l) in enumerate(intervals):
        if b > pos:
            out.append(("lit", pos, b - pos, -1))
        elif b < pos:
            raise ValueError("overlapping destination intervals")
        out.append(("copy", a, b, l, k))
        pos = b + l
    if n > pos:
        out.append(("lit", pos, n - pos, -1))
    return out


def literal_mask(intervals, n):
    """``True`` where the destination position is literal (not copied)."""
    mask = bytearray(b"\x01") * n
    for _a, b, l in intervals:
        for p in range(b, min(n, b + l)):
            mask[p] = 0
    return mask


def interior_boundaries(seg_list):
    """Destination coordinates where two maximal segments meet."""
    out = []
    pos = 0
    for seg in seg_list:
        start = seg[2] if seg[0] == "copy" else seg[1]
        if start != pos:
            raise ValueError("non-contiguous segments")
        ln = seg[3] if seg[0] == "copy" else seg[2]
        if pos > 0:
            out.append(pos)
        pos += ln
    return out


# ------------------------------------------------------------------ occurrence
def occurrences(tokens, phrase):
    """Sorted start positions of ``phrase`` in ``tokens`` (exact tuple match)."""
    m = len(phrase)
    if m == 0 or m > len(tokens):
        return []
    first = phrase[0]
    out = []
    for i in range(len(tokens) - m + 1):
        if tokens[i] == first and tuple(tokens[i:i + m]) == phrase:
            out.append(i)
    return out


class OccIndex:
    """Inverted index over one token sequence: exact phrase occurrences."""

    __slots__ = ("tokens", "m", "_pos")

    def __init__(self, tokens, m):
        self.tokens = tokens
        self.m = m
        pos = defaultdict(list)
        for i, t in enumerate(tokens):
            pos[t].append(i)
        self._pos = pos

    def occ(self, phrase):
        if len(phrase) != self.m:
            raise ValueError("phrase length does not match the index")
        cand = self._pos.get(phrase[0])
        if not cand:
            return []
        toks = self.tokens
        out = []
        for i in cand:
            if i + self.m <= len(toks) and tuple(toks[i:i + self.m]) == phrase:
                out.append(i)
        return out


def rank(occ, x):
    return bisect.bisect_left(occ, x)


def copied_count(occ, intervals, m):
    """Sum of ``C(q, a, l)`` -- occurrences fully contained in copied intervals."""
    total = 0
    for a, _b, l in intervals:
        if l < m:
            continue
        total += bisect.bisect_left(occ, a + l - m + 1) - bisect.bisect_left(occ, a)
    return total


def classify(tokens, phrase, intervals, n):
    """(secondary, primary) counts by independent destination scan."""
    m = len(phrase)
    owner = [-1] * n
    for k, (_a, b, l) in enumerate(intervals):
        for p in range(b, min(n, b + l)):
            owner[p] = k
    sec = prim = 0
    for s in occurrences(tokens, phrase):
        k = owner[s]
        if k >= 0 and s + m <= intervals[k][1] + intervals[k][2]:
            sec += 1
        else:
            prim += 1
    return sec, prim


# ------------------------------------------------------------------ signatures
def endpoint_row(intervals, m):
    """Aggregated signed endpoints ``{position: coefficient}`` for one version.

    A copy of length ``l >= m`` contributes ``-1`` at ``a`` and ``+1`` at
    ``a + l - m + 1``; repeated endpoints are aggregated and zeros dropped.
    The row depends only on the intervals and ``m``, never on the query.
    """
    row = defaultdict(int)
    for a, _b, l in intervals:
        if l < m:
            continue
        row[a] -= 1
        row[a + l - m + 1] += 1
    return {k: v for k, v in row.items() if v}


def row_value(row_items, occ):
    """``sum_p sum_e c_e [p < e]`` for sorted ``(endpoint, coefficient)`` items."""
    items = sorted(row_items)
    total = 0
    for e, c in items:
        total += c * bisect.bisect_left(occ, e)
    return total


def row_nnz(rows):
    return sum(len(r) for r in rows)


def differential(base, rows):
    """``(row0, [row1-row0, row2-row1, ...])`` as sparse dicts."""
    if not rows:
        return {}, []
    corr = []
    prev = rows[0]
    for cur in rows[1:]:
        d = defaultdict(int)
        for k, v in cur.items():
            d[k] += v
        for k, v in prev.items():
            d[k] -= v
        corr.append({k: v for k, v in d.items() if v})
        prev = cur
    return dict(rows[0]), corr


def apply_differential(base, corr, upto):
    row = defaultdict(int, base)
    for d in corr[:upto]:
        for k, v in d.items():
            row[k] += v
    return {k: v for k, v in row.items() if v}


def rebuild_rows(base, corr):
    rows = [dict(base)]
    for d in corr:
        row = defaultdict(int, rows[-1])
        for k, v in d.items():
            row[k] += v
        rows.append({k: v for k, v in row.items() if v})
    return rows


def delta_nnz(base, corr):
    return len(base) + sum(len(d) for d in corr)


# ------------------------------------------------------------------ dual slabs
def slab_partition(rows, m, n):
    """Breakpoints of the coverage function, clipped to ``[0, n]``."""
    pts = {0, n}
    for row in rows:
        for e in row:
            if 0 <= e <= n:
                pts.add(e)
    return sorted(pts)


def coverage_vectors(rows, slabs):
    """``G[s][v]`` -- number of version-``v`` intervals covering slab ``s``.

    ``rows`` is one version's endpoint row; a slab ``s = [T_s, T_{s+1})`` is
    covered by a copy exactly when ``row`` contributes ``-1`` at or before ``T_s``
    and ``+1`` after it.  Computed by a running sum over the breakpoints.
    """
    V = len(rows)
    G = [[0] * V for _ in range(len(slabs) - 1)]
    for v, row in enumerate(rows):
        # the signed counting row is minus the indicator delta: -1 at ``a`` and
        # +1 at ``a + l - m + 1``, so coverage uses the negated coefficients
        events = sorted((e, -c) for e, c in row.items() if 0 <= e <= slabs[-1])
        cur = 0
        j = 0
        for s in range(len(slabs) - 1):
            while j < len(events) and events[j][0] <= slabs[s]:
                cur += events[j][1]
                j += 1
            G[s][v] = cur
    return G


def dedupe_vectors(G):
    """Map each slab to a vector id; identical coverage vectors share an id."""
    seen = {}
    ids = []
    vectors = []
    for vec in G:
        key = tuple(vec)
        vid = seen.get(key)
        if vid is None:
            vid = len(vectors)
            seen[key] = vid
            vectors.append(key)
        ids.append(vid)
    return ids, vectors


def temporal_differences(vectors):
    """``D[0] = G[0]``, ``D[v] = G[v] - G[v-1]`` for every distinct vector."""
    out = []
    for vec in vectors:
        d = [vec[0]] if vec else []
        for v in range(1, len(vec)):
            d.append(vec[v] - vec[v - 1])
        out.append(d)
    return out


def occupied_slabs(occ, slabs):
    """``[(slab_index, count)]`` for reference occurrences (bisect per slab)."""
    out = []
    for s in range(len(slabs) - 1):
        k = bisect.bisect_left(occ, slabs[s + 1]) - bisect.bisect_left(occ, slabs[s])
        if k:
            out.append((s, k))
    return out


def dual_count(plan, occ):
    """Exact copied count per version from a parsed (or in-memory) dual plan.

    ``plan`` exposes ``slabs``, ``vec_ids``, ``diffs`` and ``n_versions``.
    Returns ``(counts, visited)`` where ``visited`` is the number of temporal
    coefficients actually touched.
    """
    counts = [0] * plan.n_versions
    visited = 0
    for s, k in occupied_slabs(occ, plan.slabs):
        d = plan.diffs[plan.vec_ids[s]]
        visited += len(d)
        for v in range(plan.n_versions):
            counts[v] += k * d[v]
    run = 0
    for v in range(plan.n_versions):
        run += counts[v]
        counts[v] = run
    return counts, visited


def halo(intervals, n, L):
    """``H_L``: every literal position plus the ``L-1`` positions on each side of a cut."""
    if n == 0:
        return []
    lit = literal_mask(intervals, n)
    out = {i for i in range(n) if lit[i]}
    for c in interior_boundaries(segments(intervals, n)):
        out.update(range(max(0, c - (L - 1)), min(n, c + (L - 1))))
    return sorted(out)


def crossing_starts(tokens, phrase, intervals, n):
    """Occurrence starts whose window intersects two or more maximal segments."""
    m = len(phrase)
    seg = segments(intervals, n)
    bounds = interior_boundaries(seg)
    out = []
    for s in occurrences(tokens, phrase):
        w = range(s, s + m)
        if any(s < c <= s + m - 1 for c in bounds):
            out.append(s)
    return out


class DualPlan:
    """In-memory dual temporal plan for one reference and one phrase length."""

    __slots__ = ("slabs", "vec_ids", "vectors", "diffs", "n_versions", "m", "n")

    def __init__(self, slabs, vec_ids, vectors, diffs, n_versions, m, n):
        self.slabs = slabs
        self.vec_ids = vec_ids
        self.vectors = vectors
        self.diffs = diffs
        self.n_versions = n_versions
        self.m = m
        self.n = n

    @classmethod
    def build(cls, rows, m, n):
        slabs = slab_partition(rows, m, n)
        G = coverage_vectors(rows, slabs)
        ids, vectors = dedupe_vectors(G)
        return cls(slabs, ids, vectors, temporal_differences(vectors), len(rows), m, n)

    def count(self, occ):
        return dual_count(self, occ)

    def nnz(self):
        return sum(len(d) for d in self.diffs)
