"""R290: exact primary-start context factorization (arms A-E) plus selective
prefix materialization (arm F).

Definitions (matching ``research/CONSOLIDATION.md`` and corrected here).

For a destination start ``s`` let ``c(s)`` be the capacity: the number of tokens
remaining in the copied interval that owns ``s``, counted inclusively, or ``0``
when ``s`` is literal.  For a phrase of length ``m`` a start is **primary**
exactly when ``c(s) < m``; otherwise the whole window lies inside one copied
interval and the occurrence is secondary.  For a supported maximum ``L`` only
starts with ``c(s) < L`` need a record, because primary starts with
``c(s) >= L`` cannot occur for any ``m <= L``.

A context record is ``(capacity, context)`` where ``context`` is the exact token
window truncated to ``L`` tokens or to the document end.  The exact primary count
of ``q`` in version ``v`` is

    sum of multiplicities of records (cid) with c < m and context[:m] == q.

Arms
----
A  per-version independent context dictionaries, scanned per query
B  one shared context dictionary with sparse version multiplicities
C  per-version materialized exact primary n-gram counts
D  shared materialized exact primary n-gram counts
E  sorted, front-coded prefix array with range queries (a compressed prefix trie
   in array form)
F  shared contexts plus selectively materialized aggregates for the prefixes a
   development query set touches most, under an explicit byte budget

Storage for every arm is the actual serialized payload compressed with the one
codec used everywhere in this project (zstandard level 3, length-prefixed).  The
lexicon, source frames and the secondary kernel are excluded identically from
every arm, so the comparison isolates primary counting.
"""

from __future__ import annotations

import bisect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "round-251"))

import qcodec as Q  # noqa: E402

SENTINEL_LOW = "\u0000"
SENTINEL_HIGH = "\uffff"


# ------------------------------------------------------------------ primitives
def capacity_vector(tokens, intervals):
    """``c(s)``: remaining tokens of the owning copied interval, else 0."""
    n = len(tokens)
    cap = [0] * n
    for _a, b, l in intervals:
        end = min(n, b + l)
        for p in range(b, end):
            cap[p] = end - p
    return cap


def primary_records(tokens, intervals, L):
    """``[(start, capacity, context)]`` for every start that can be primary."""
    cap = capacity_vector(tokens, intervals)
    out = []
    for s in range(len(tokens)):
        c = cap[s]
        if c < L:
            out.append((s, c, tuple(tokens[s:s + L])))
    return out


def exact_counts(tokens, lengths):
    """Ground truth: ``{m: {ngram: count}}`` over every destination window."""
    tables = {m: {} for m in lengths}
    n = len(tokens)
    for m in lengths:
        tab = tables[m]
        for s in range(0, n - m + 1):
            key = tuple(tokens[s:s + m])
            tab[key] = tab.get(key, 0) + 1
    return tables


def _vocab(histories):
    ids = {}
    for h in histories:
        for t in h["tokens"]:
            if t not in ids:
                ids[t] = len(ids)
    return ids


def _codes(tokens, m, ids, base):
    out = []
    for s in range(0, len(tokens) - m + 1):
        c = 0
        for j in range(m):
            c = c * base + ids[tokens[s + j]]
        out.append(c)
    return out


def _ctx_code(ctx, ids, base):
    c = 0
    for t in ctx:
        c = c * base + ids[t]
    return c


# ------------------------------------------------------------------ arms
class Arm:
    """Common interface: build once, then answer exact primary counts."""

    name = "arm"
    kind = "context"

    def __init__(self):
        self.histories = []
        self.L = 0
        self.lengths = ()
        self.vocab = {}
        self.base = 1

    # -- build ------------------------------------------------------------
    def build(self, histories, lengths, L):
        self.histories = histories
        self.lengths = tuple(sorted(lengths))
        self.L = L
        self.vocab = _vocab(histories)
        self.base = max(1, len(self.vocab) + 1)
        self._build(histories, self.lengths, L)
        return self

    def _build(self, histories, lengths, L):  # pragma: no cover - overridden
        raise NotImplementedError

    # -- query ------------------------------------------------------------
    def primary_counts(self, q):
        raise NotImplementedError

    def supports(self, m):
        return m in self.lengths

    # -- accounting -------------------------------------------------------
    def _records(self):
        raise NotImplementedError

    def payload(self):
        """Deterministic byte payload for this arm (before framing)."""
        out = bytearray()
        Q.put_varint(out, len(self.lengths))
        for m in self.lengths:
            Q.put_varint(out, m)
        Q.put_varint(out, self.L)
        recs = sorted(self._records())
        Q.put_varint(out, len(recs))
        for rec in recs:
            for x in rec:
                if isinstance(x, str):
                    b = x.encode("utf8")
                    Q.put_varint(out, len(b))
                    out += b
                elif isinstance(x, tuple):
                    Q.put_varint(out, len(x))
                    for t in x:
                        Q.put_varint(out, self.vocab[t])
                else:
                    Q.put_varint(out, x)
        return bytes(out)

    def storage(self):
        body = self.payload()
        return {"body": len(body), "stored": len(Q.pack(body))}

    def stats(self):
        return {"records": sum(1 for _ in self._records())}


class IndependentContexts(Arm):
    name = "A-independent-contexts"
    kind = "context"

    def _build(self, histories, lengths, L):
        self.agg = []
        for h in histories:
            d = {}
            for _s, c, ctx in primary_records(h["tokens"], h["intervals"], L):
                k = (c, ctx)
                d[k] = d.get(k, 0) + 1
            self.agg.append(d)

    def primary_counts(self, q):
        m = len(q)
        q = tuple(q)
        out = []
        for d in self.agg:
            c = 0
            for (cap, ctx), mult in d.items():
                if cap < m and len(ctx) >= m and ctx[:m] == q:
                    c += mult
            out.append(c)
        return out

    def _records(self):
        for vi, d in enumerate(self.agg):
            for (cap, ctx), mult in d.items():
                yield (vi, cap, ctx, mult)


class SharedContexts(Arm):
    name = "B-shared-contexts"
    kind = "context"

    def _build(self, histories, lengths, L):
        shared = {}
        for vi, h in enumerate(histories):
            for _s, c, ctx in primary_records(h["tokens"], h["intervals"], L):
                slot = shared.setdefault((c, ctx), {})
                slot[vi] = slot.get(vi, 0) + 1
        self.shared = shared
        self.n_versions = len(histories)

    def primary_counts(self, q):
        m = len(q)
        q = tuple(q)
        out = [0] * self.n_versions
        for (cap, ctx), vm in self.shared.items():
            if cap < m and len(ctx) >= m and ctx[:m] == q:
                for vi, mult in vm.items():
                    out[vi] += mult
        return out

    def _records(self):
        for (cap, ctx), vm in self.shared.items():
            for vi, mult in vm.items():
                yield (vi, cap, ctx, mult)


class IndependentMaterialized(Arm):
    name = "C-independent-materialized"
    kind = "materialized"

    def _build(self, histories, lengths, L):
        self.tables = []
        for h in histories:
            caps = capacity_vector(h["tokens"], h["intervals"])
            per = {}
            for m in lengths:
                tab = {}
                for s in range(0, len(h["tokens"]) - m + 1):
                    if caps[s] < m:
                        key = tuple(h["tokens"][s:s + m])
                        tab[key] = tab.get(key, 0) + 1
                per[m] = tab
            self.tables.append(per)

    def primary_counts(self, q):
        key = tuple(q)
        return [per[len(key)].get(key, 0) for per in self.tables]

    def _records(self):
        for vi, per in enumerate(self.tables):
            for m, tab in per.items():
                for key, c in tab.items():
                    yield (vi, m, key, c)


class SharedMaterialized(Arm):
    name = "D-shared-materialized"
    kind = "materialized"

    def _build(self, histories, lengths, L):
        self.tables = {m: {} for m in lengths}
        for vi, h in enumerate(histories):
            caps = capacity_vector(h["tokens"], h["intervals"])
            for m in lengths:
                tab = self.tables[m]
                for s in range(0, len(h["tokens"]) - m + 1):
                    if caps[s] < m:
                        key = tuple(h["tokens"][s:s + m])
                        slot = tab.setdefault(key, {})
                        slot[vi] = slot.get(vi, 0) + 1
        self.n_versions = len(histories)

    def primary_counts(self, q):
        key = tuple(q)
        slot = self.tables[len(key)].get(key)
        out = [0] * self.n_versions
        if slot:
            for vi, mult in slot.items():
                out[vi] = mult
        return out

    def _records(self):
        for m, tab in self.tables.items():
            for key, vm in tab.items():
                for vi, mult in vm.items():
                    yield (vi, m, key, mult)


class PrefixArray(Arm):
    """Sorted prefix array: a compressed prefix trie in flat form.

    Records are sorted by context; queries bisect the range of contexts with the
    required prefix.  The serialized form front-codes contexts against their
    predecessor, which is what makes it smaller than the hashed dictionary of the
    same records.
    """

    name = "E-prefix-array"
    kind = "prefix_range"

    def _build(self, histories, lengths, L):
        recs = []
        for vi, h in enumerate(histories):
            for _s, c, ctx in primary_records(h["tokens"], h["intervals"], L):
                recs.append((ctx, c, vi))
        recs.sort()
        # every context is terminated by a sentinel smaller than any token, so a
        # context that *equals* the query sorts at the lower bound of its range
        self.keys = [r[0] + (SENTINEL_LOW,) for r in recs]
        self.caps = [r[1] for r in recs]
        self.vers = [r[2] for r in recs]
        self.n_versions = len(histories)

    def primary_counts(self, q):
        m = len(q)
        q = tuple(q)
        lo = bisect.bisect_left(self.keys, q + (SENTINEL_LOW,))
        hi = bisect.bisect_left(self.keys, q + (SENTINEL_HIGH,))
        out = [0] * self.n_versions
        for j in range(lo, hi):
            if self.caps[j] < m:
                out[self.vers[j]] += 1
        return out

    def _records(self):
        for j, ctx in enumerate(self.keys):
            yield (self.vers[j], self.caps[j], ctx[:-1], 1)

    def payload(self):
        """Front-coded contexts: shared prefix length, then the new suffix."""
        out = bytearray()
        Q.put_varint(out, self.L)
        Q.put_varint(out, len(self.keys))
        prev = ()
        for j, raw_ctx in enumerate(self.keys):
            ctx = raw_ctx[:-1]
            shared = 0
            limit = min(len(prev), len(ctx))
            while shared < limit and prev[shared] == ctx[shared]:
                shared += 1
            Q.put_varint(out, shared)
            Q.put_varint(out, len(ctx) - shared)
            for t in ctx[shared:]:
                Q.put_varint(out, self.vocab[t])
            Q.put_varint(out, self.caps[j])
            if j == 0 or self.vers[j] != self.vers[j - 1] or self.caps[j] != self.caps[j - 1]:
                Q.put_varint(out, 1)
            else:
                Q.put_varint(out, 0)
            Q.put_varint(out, self.vers[j])
            prev = ctx
        return bytes(out)


class SelectiveMaterialized(SharedContexts):
    """Arm F: shared contexts plus aggregates for the most frequent prefixes.

    A development query set is used to rank prefixes by the number of development
    queries that contain them; the top prefixes are materialized as full
    per-version count vectors until the byte budget is exhausted.  Evaluation
    queries are disjoint from the development set.
    """

    name = "F-selective-materialized"
    kind = "hybrid"

    def build_with_selection(self, histories, lengths, L, dev_queries, budget,
                             rank="frequency"):
        self.build(histories, lengths, L)
        self.n_versions = len(histories)
        freq = {}
        for q in dev_queries:
            if len(q) not in self.lengths:
                continue
            for m in self.lengths:
                if m <= len(q):
                    pref = tuple(q[:m])
                    freq[pref] = freq.get(pref, 0) + 1
        if rank == "frequency":
            order = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
        elif rank == "benefit_per_byte":
            def benefit(item):
                pref, f = item
                vec = SharedContexts.primary_counts(self, pref)
                saved = sum(1 for x in vec if x) or 1
                return (-(f * saved) / max(1, len(vec)), pref)
            order = sorted(freq.items(), key=benefit)
        else:
            raise ValueError("unknown ranking %r" % (rank,))
        self.selected = {}
        self.selected_order = []
        spent = 0
        for pref, _f in order:
            vec = SharedContexts.primary_counts(self, pref)
            if not any(vec):
                continue
            cost = 2 * len(vec) + 4
            if spent + cost > budget:
                continue
            self.selected[(len(pref), pref)] = vec
            self.selected_order.append(pref)
            spent += cost
        self.selected_bytes = spent
        return self

    def primary_counts(self, q):
        key = (len(q), tuple(q))
        got = self.selected.get(key)
        if got is not None:
            self.hits = getattr(self, "hits", 0) + 1
            return list(got)
        return SharedContexts.primary_counts(self, q)

    def _records(self):
        for (cap, ctx), vm in self.shared.items():
            for vi, mult in vm.items():
                yield (vi, cap, ctx, mult)

    def payload(self):
        base = bytearray(SharedContexts.payload(self))
        Q.put_varint(base, len(self.selected_order))
        for pref in self.selected_order:
            Q.put_varint(base, len(pref))
            for t in pref:
                Q.put_varint(base, self.vocab[t])
            vec = self.selected[(len(pref), pref)]
            for x in vec:
                Q.put_varint(base, x)
        return bytes(base)

    def stats(self):
        return {"records": sum(1 for _ in self._records()),
                "selected_prefixes": len(self.selected_order),
                "selected_bytes": self.selected_bytes}


ARMS = {
    "A": IndependentContexts,
    "B": SharedContexts,
    "C": IndependentMaterialized,
    "D": SharedMaterialized,
    "E": PrefixArray,
    "F": SelectiveMaterialized,
}


def build_arm(key, histories, lengths, L):
    cls = ARMS[key]
    return cls().build(histories, lengths, L)
