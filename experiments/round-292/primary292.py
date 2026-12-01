"""R292: grouped primary-context representations, reconstructed from bytes.

R290 arm E serialized a flat front-coded prefix array but *queried the
construction-time object*.  This module encodes and decodes every arm through its
serialized payload, so a query touches only what was written.

Arms (all share the same records, the same L, the same token ids, the same codec
and the same query plan):

``E``        R290 front-coded prefix array, one record per (context, capacity,
             version).  Query: bisect a sentinel-terminated sorted key array.
``G``        grouped sparse multiplicities.  One record per distinct
             ``(context, capacity)``, contexts sorted lexicographically and
             front-coded; each record carries ``(version gap, multiplicity)``
             pairs with positive multiplicities only.
``GD``       grouped temporal differences.  Same grouping and the same pointwise
             ``(version, multiplicity)`` information, but the version gaps are
             stored as second differences (the change between consecutive gaps)
             instead of the gaps themselves, so a group whose versions are
             regularly spaced costs less and an irregular one costs more.
             Versions are independent documents, so nothing is ever prefix-summed
             across them.
``D``        shared fully materialized exact counts (the R290 high-storage arm),
             reconstructed from its payload rather than queried in construction
             form.

Byte counts are the actual serialized payloads after the one project codec
(``qcodec``: zstd level 3, length-prefixed).  The archive token dictionary is
excluded identically from every arm; ``archive292.py`` charges it once for the
complete archive.
"""

from __future__ import annotations

import bisect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-290"))
sys.path.insert(0, str(HERE.parent / "round-251"))

import common292 as C  # noqa: E402
import primary as PR  # noqa: E402
import qcodec as Q  # noqa: E402

SENT_LOW = "\u0000"
SENT_HIGH = "\uffff"
SENT_LOW_ID = -1          # token ids are >= 0, so a sentinel id sorts first


def zigzag(x):
    return (x << 1) ^ (x >> 63)


def unzigzag(u):
    return (u >> 1) ^ -(u & 1)


# ------------------------------------------------------------------ build
def grouped_records(versions, L, ids):
    """``{(capacity, context ids): {version: multiplicity}}``.

    The context is mapped to archive token ids before grouping, so every arm
    stores the same symbols at the same width.
    """
    groups = {}
    for vi, h in enumerate(versions):
        for _s, c, ctx in PR.primary_records(h["tokens"], h["intervals"], L):
            key = (c, tuple(ids[t] for t in ctx))
            slot = groups.setdefault(key, {})
            slot[vi] = slot.get(vi, 0) + 1
    return groups


def encode_grouped(groups, L, kind="sparse"):
    """Front-code contexts, then gap-encode versions with multiplicities."""
    order = sorted(groups, key=lambda k: (k[1], k[0]))
    body = bytearray()
    Q.put_varint(body, L)
    Q.put_varint(body, 1 if kind == "differential" else 0)
    Q.put_varint(body, len(order))
    prev = ()
    for cap, ctx in order:
        shared = 0
        limit = min(len(prev), len(ctx))
        while shared < limit and prev[shared] == ctx[shared]:
            shared += 1
        Q.put_varint(body, shared)
        Q.put_varint(body, len(ctx) - shared)
        for t in ctx[shared:]:
            Q.put_varint(body, t)
        Q.put_varint(body, cap)
        vm = groups[(cap, ctx)]
        entries = [(v, vm[v]) for v in sorted(vm) if vm[v] > 0]
        Q.put_varint(body, len(entries))
        prev_v = 0
        prev_gap = 0
        for j, (v, mult) in enumerate(entries):
            gap = v - prev_v
            if kind == "differential" and j:
                # second difference of the version sequence: the change in gap
                Q.put_varint(body, zigzag(gap - prev_gap))
            else:
                Q.put_varint(body, gap)
            prev_gap = gap
            prev_v = v
            Q.put_varint(body, mult)
        prev = ctx
    return Q.pack(bytes(body))


class GroupedPrimary:
    """A grouped arm decoded from its payload, queried without build state."""

    def __init__(self, L, keys, caps, entries, kind, n_versions):
        self.L = L
        self.keys = keys
        self.caps = caps
        self.entries = entries
        self.kind = kind
        self.n_versions = n_versions
        self.groups = len(keys)

    def counts(self, q):
        m = len(q)
        lo = bisect.bisect_left(self.keys, list(q) + [SENT_LOW_ID])
        hi = bisect.bisect_left(self.keys, list(q) + [SENT_HIGH_ID])
        out = [0] * self.n_versions
        for j in range(lo, hi):
            if self.caps[j] >= m:
                continue
            for v, mult in self.entries[j]:
                out[v] += mult
        return out


SENT_HIGH_ID = 1 << 60


def decode_grouped(blob, n_versions):
    body, _ = Q.unpack(blob)
    i = 0
    L, i = Q.get_varint(body, i)
    kind_flag, i = Q.get_varint(body, i)
    kind = "differential" if kind_flag else "sparse"
    n, i = Q.get_varint(body, i)
    keys, caps, entries = [], [], []
    prev_ctx = []
    for _ in range(n):
        shared, i = Q.get_varint(body, i)
        k, i = Q.get_varint(body, i)
        ctx = list(prev_ctx[:shared])
        for _j in range(k):
            t, i = Q.get_varint(body, i)
            ctx.append(t)
        cap, i = Q.get_varint(body, i)
        ne, i = Q.get_varint(body, i)
        ents = []
        prev_v = 0
        prev_gap = 0
        for j in range(ne):
            d, i = Q.get_varint(body, i)
            gap = unzigzag(d) + prev_gap if (kind == "differential" and j) else d
            prev_gap = gap
            prev_v += gap
            mult, i = Q.get_varint(body, i)
            if mult <= 0:
                raise ValueError("non-positive multiplicity")
            ents.append((prev_v, mult))
        keys.append(ctx + [SENT_LOW_ID])
        caps.append(cap)
        entries.append(ents)
        prev_ctx = ctx
    if i != len(body):
        raise ValueError("trailing bytes in grouped primary payload")
    return GroupedPrimary(L, keys, caps, entries, kind, n_versions)


# ------------------------------------------------------------------ arm E
def encode_prefix_array(records, L):
    """R290 arm E payload, unchanged, so E is measured through its own bytes."""
    recs = sorted(records)
    body = bytearray()
    Q.put_varint(body, L)
    Q.put_varint(body, len(recs))
    prev = ()
    for ctx, cap, ver in recs:
        shared = 0
        limit = min(len(prev), len(ctx))
        while shared < limit and prev[shared] == ctx[shared]:
            shared += 1
        Q.put_varint(body, shared)
        Q.put_varint(body, len(ctx) - shared)
        for t in ctx[shared:]:
            Q.put_varint(body, t)
        Q.put_varint(body, cap)
        Q.put_varint(body, ver)
        prev = ctx
    return Q.pack(bytes(body))


def decode_prefix_array(blob, n_versions=None):
    body, _ = Q.unpack(blob)
    i = 0
    L, i = Q.get_varint(body, i)
    n, i = Q.get_varint(body, i)
    keys, caps, vers = [], [], []
    prev = ()
    for _ in range(n):
        shared, i = Q.get_varint(body, i)
        k, i = Q.get_varint(body, i)
        ctx = list(prev[:shared])
        for _j in range(k):
            t, i = Q.get_varint(body, i)
            ctx.append(t)
        cap, i = Q.get_varint(body, i)
        v, i = Q.get_varint(body, i)
        keys.append(tuple(ctx) + (SENT_LOW_ID,))
        caps.append(cap)
        vers.append(v)
        prev = tuple(ctx)
    return PrefixArrayCodes(L, keys, caps, vers, n_versions)


class PrefixArrayCodes:
    def __init__(self, L, keys, caps, vers, n_versions=None):
        self.L = L
        self.keys = keys
        self.caps = caps
        self.vers = vers
        self.n_versions = (n_versions if n_versions is not None
                           else (max(vers) + 1 if vers else 0))

    def counts(self, q):
        m = len(q)
        q = tuple(q)
        lo = bisect.bisect_left(self.keys, q + (SENT_LOW_ID,))
        hi = bisect.bisect_left(self.keys, q + (SENT_HIGH_ID,))
        out = [0] * self.n_versions
        for j in range(lo, hi):
            if self.caps[j] < m:
                out[self.vers[j]] += 1
        return out


# ------------------------------------------------------------------ arm D
def encode_materialized(tables, n_versions):
    body = bytearray()
    Q.put_varint(body, n_versions)
    Q.put_varint(body, len(tables))
    for m in sorted(tables):
        Q.put_varint(body, m)
        tab = tables[m]
        Q.put_varint(body, len(tab))
        for key in sorted(tab):
            Q.put_varint(body, len(key))
            for t in key:
                Q.put_varint(body, t)
            vm = tab[key]
            Q.put_varint(body, len(vm))
            prev = 0
            for j, v in enumerate(sorted(vm)):
                Q.put_varint(body, v - prev)
                prev = v
                Q.put_varint(body, vm[v])
    return Q.pack(bytes(body))


def decode_materialized(blob):
    body, _ = Q.unpack(blob)
    i = 0
    V, i = Q.get_varint(body, i)
    nt, i = Q.get_varint(body, i)
    tables = {}
    for _ in range(nt):
        m, i = Q.get_varint(body, i)
        n, i = Q.get_varint(body, i)
        tab = {}
        for _j in range(n):
            ln, i = Q.get_varint(body, i)
            key = []
            for _k in range(ln):
                t, i = Q.get_varint(body, i)
                key.append(t)
            vm_n, i = Q.get_varint(body, i)
            slot = {}
            prev = 0
            for _k in range(vm_n):
                d, i = Q.get_varint(body, i)
                prev += d
                c, i = Q.get_varint(body, i)
                slot[prev] = c
            tab[tuple(key)] = slot
        tables[m] = tab
    return MaterializedCodes(V, tables)


class MaterializedCodes:
    def __init__(self, n_versions, tables):
        self.n_versions = n_versions
        self.tables = tables

    def counts(self, q):
        slot = self.tables.get(len(q), {}).get(tuple(q))
        out = [0] * self.n_versions
        if slot:
            for v, c in slot.items():
                out[v] = c
        return out


# ------------------------------------------------------------------ building all
def build_all(hist, L, lengths, ids):
    """Encode every arm of one history from the same records."""
    import time
    versions = hist["versions"]
    t0 = time.perf_counter()
    groups = grouped_records(versions, L, ids)
    t_group = time.perf_counter() - t0
    # arm E is one record per primary start, exactly as R290 encoded it, so a
    # version that holds the same (capacity, context) k times contributes k
    # records and its multiplicity is not lost
    records = []
    for (cap, ctx), vm in groups.items():
        for v, mult in vm.items():
            records.extend((ctx, cap, v) for _ in range(mult))
    t0 = time.perf_counter()
    payloads = {
        "G": encode_grouped(groups, L, "sparse"),
        "GD": encode_grouped(groups, L, "differential"),
        "E": encode_prefix_array(records, L),
    }
    t_enc = time.perf_counter() - t0
    tables = {}
    for m in lengths:
        tab = {}
        for vi, h in enumerate(versions):
            caps = PR.capacity_vector(h["tokens"], h["intervals"])
            for s in range(0, len(h["tokens"]) - m + 1):
                if caps[s] < m:
                    key = tuple(ids[t] for t in h["tokens"][s:s + m])
                    slot = tab.setdefault(key, {})
                    slot[vi] = slot.get(vi, 0) + 1
        tables[m] = tab
    t0 = time.perf_counter()
    payloads["D"] = encode_materialized(tables, len(versions))
    t_enc += time.perf_counter() - t0
    return payloads, {"build_group_seconds": t_group,
                      "encode_seconds": t_enc,
                      "groups": len(groups),
                      "records": len(records)}


def decode_arm(name, blob, n_versions):
    if name in ("G", "GD"):
        return decode_grouped(blob, n_versions)
    if name == "E":
        return decode_prefix_array(blob, n_versions)
    if name == "D":
        return decode_materialized(blob)
    raise ValueError(name)
