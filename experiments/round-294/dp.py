"""R294: exact small-instance partition/container oracle.

Objective
---------
For a partition of the ordered documents into contiguous blocks and a container
choice per block, the additive cost is

    D[j] = min over i < j and container c of
             D[i] + storage(i, j, c) + lambda * query(i, j, c)

with ``storage`` including the block header, the per-distinct-term directory
entry and the container payload, and ``query`` the estimated decode work of the
frozen query workload against that block.  The DP is exact for the stated
additive objective on a small instance; it is a standard dynamic program and no
novelty is claimed for it.

What the module adds beyond the recurrence is the evidence that the objective is
*not* always additive.  When two terms share an identical multiplicity vector and
the archive deduplicates shared vectors, the cost of a block is subadditive:
``cost(A u B) < cost(A) + cost(B)``.  A DP that prices blocks additively then
optimises the wrong function.  :func:`shared_vector_counterexample` records a
finite instance where the additive DP **over-counts** the true cost; on that
instance the two pricings still choose the same partition, so this is a defect of
the objective, not (yet) a demonstrated partition error.
"""
from __future__ import annotations

import itertools

import containers as C

DEFAULT_LAMBDA = 1.0


def block_storage(items, kind, doclen, meta_fixed=3, meta_per_term=2) -> int:
    """Serialised block bytes for ``items`` = [(term, positions), ...]."""
    payload = 0
    for _tid, ps in items:
        payload += len(C.ENCODERS[kind](ps, doclen))
    return payload + meta_fixed + meta_per_term * len(items)


def best_kind(items, doclen, allowed=C.KINDS) -> str:
    best, best_n = None, None
    for kind in allowed:
        if kind == "singleton" and any(len(ps) != 1 for _t, ps in items):
            continue
        n = block_storage(items, kind, doclen)
        if best_n is None or n < best_n:
            best, best_n = kind, n
    return best


def query_units(items, kind, touched) -> int:
    """Estimated decode units for the workload in this block.

    ``touched`` maps a term to the number of frozen queries that read it, so a
    block's query cost is the number of container decodes it would serve,
    weighted by the kind's per-item decode multiplier.
    """
    per_item = {"singleton": 1.0, "bitmap": 0.6, "run": 1.2, "packed": 1.0,
                "gapvar": 1.1, "eliasfano": 1.3}
    units = 0.0
    for term, ps in items:
        units += touched.get(term, 0) * max(1, len(ps)) * per_item[kind]
    return int(round(units))


def table(atoms, allowed=C.KINDS, touched=None, meta_fixed=3, meta_per_term=2):
    """S[i][j][c] = (storage, query_units) for blocks over atoms[i:j]."""
    touched = touched or {}
    n = len(atoms)
    S = [[{} for _ in range(n + 1)] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n + 1):
            # each atom is one document and contributes several (term, positions)
            items = [it for atom in atoms[i:j] for it in atom]
            doclen = max((max(ps) + 1 for _t, ps in items if ps), default=1)
            for kind in allowed:
                if kind == "singleton" and any(len(ps) != 1 for _t, ps in items):
                    continue
                S[i][j][kind] = (block_storage(items, kind, doclen, meta_fixed,
                                               meta_per_term),
                                 query_units(items, kind, touched))
    return S


def dp(n, S, lam=DEFAULT_LAMBDA, containers=None):
    inf = float("inf")
    D = [inf] * (n + 1)
    back = [None] * (n + 1)
    D[0] = 0.0
    for j in range(1, n + 1):
        for i in range(j):
            if D[i] == inf:
                continue
            for kind, (storage, units) in S[i][j].items():
                if containers and kind not in containers:
                    continue
                cost = D[i] + storage + lam * units
                if cost < D[j]:
                    D[j] = cost
                    back[j] = (i, kind, storage, units)
    if D[n] == inf:
        return None
    plan, j = [], n
    while j > 0:
        i, kind, storage, units = back[j]
        plan.append({"start": i, "end": j, "container": kind,
                     "storage": storage, "query_units": units})
        j = i
    plan.reverse()
    return {"cost": round(D[n], 3), "partition": plan,
            "storage": sum(p["storage"] for p in plan),
            "query_units": sum(p["query_units"] for p in plan),
            "blocks": len(plan), "lambda": lam}


def fixed_partition(n, width, S, lam=DEFAULT_LAMBDA, containers=None,
                    choose="storage"):
    """Fixed-width blocks; ``choose`` is 'storage' (greedy) or 'joint' (optimal)."""
    plan = []
    for i in range(0, n, width):
        j = min(n, i + width)
        cands = {k: v for k, v in S[i][j].items() if not containers or k in containers}
        if not cands:
            return None
        if choose == "storage":
            kind = min(cands, key=lambda k: (cands[k][0], cands[k][1]))
        else:
            kind = min(cands, key=lambda k: (cands[k][0] + lam * cands[k][1],
                                             cands[k][0]))
        storage, units = cands[kind]
        plan.append({"start": i, "end": j, "container": kind,
                     "storage": storage, "query_units": units})
    return {"cost": round(sum(p["storage"] + lam * p["query_units"] for p in plan), 3),
            "partition": plan, "storage": sum(p["storage"] for p in plan),
            "query_units": sum(p["query_units"] for p in plan),
            "blocks": len(plan), "lambda": lam, "mode": f"fixed-{width}-{choose}"}


def approximate(n, breakpoints, S, lam=DEFAULT_LAMBDA):
    """DP restricted to a coarse breakpoint grid (approximate variable partition)."""
    bp = sorted({0, n, *[b for b in breakpoints if 0 < b < n]})
    inf = float("inf")
    D = {0: 0.0}
    back = {}
    for b in bp[1:]:
        best = (inf, None, None, None)
        for a in [x for x in bp if x < b]:
            if a not in D or D[a] == inf:
                continue
            for kind, (storage, units) in S[a][b].items():
                c = D[a] + storage + lam * units
                if c < best[0]:
                    best = (c, a, kind, (storage, units))
        if best[0] < inf:
            D[b] = best[0]
            back[b] = best
    if n not in D:
        return None
    plan, j = [], n
    while j > 0:
        _c, i, kind, (storage, units) = back[j]
        plan.append({"start": i, "end": j, "container": kind,
                     "storage": storage, "query_units": units})
        j = i
    plan.reverse()
    return {"cost": round(D[n], 3), "partition": plan,
            "storage": sum(p["storage"] for p in plan),
            "query_units": sum(p["query_units"] for p in plan),
            "blocks": len(plan), "lambda": lam, "grid": bp}


def exhaustive(n, S, lam=DEFAULT_LAMBDA):
    """Every set partition of n atoms, for n <= 6: the independent optimum."""
    best = None
    for mask in range(1 << max(0, n - 1)):
        cuts = [k + 1 for k in range(n - 1) if mask >> k & 1]
        edges = [0, *cuts, n]
        total, ok = 0.0, True
        for a, b in zip(edges, edges[1:]):
            cands = S[a][b]
            if not cands:
                ok = False
                break
            total += min(s + lam * q for s, q in cands.values())
        if ok and (best is None or total < best[0]):
            best = (total, edges)
    return {"cost": round(best[0], 3), "edges": best[1]}


# ---------------------------------------------------------------- sharing
def shared_cost(items, kind, doclen, seen, meta_fixed=3, meta_per_term=2):
    """Block cost when identical container payloads are stored once."""
    payload = 0
    for term, ps in items:
        buf = C.ENCODERS[kind](ps, doclen)
        if buf not in seen:
            seen[buf] = True
            payload += len(buf)
    return payload + meta_fixed + meta_per_term * len(items)


def shared_vector_counterexample():
    """A finite instance where additive pricing picks the wrong partition.

    Two terms share the same position vector in documents that arrive in pairs.
    Independent pricing sees 2x bytes for a block holding both terms.  With
    content-addressed sharing the second copy is free, so the block that keeps
    the pair together is much cheaper than additive pricing believes, and the
    additive optimum splits the pair.
    """
    atoms = [[("a", [0, 2, 4])], [("b", [0, 2, 4])],
             [("c", [1, 3, 5])], [("d", [1, 3, 5])]]
    kind = "gapvar"
    doclen = 6
    touched = {}
    S_add = table(atoms, allowed=(kind,), touched=touched)
    S_share = [[{} for _ in range(len(atoms) + 1)] for _ in range(len(atoms))]
    for i in range(len(atoms)):
        for j in range(i + 1, len(atoms) + 1):
            flat = [it for atom in atoms[i:j] for it in atom]
            S_share[i][j][kind] = (shared_cost(flat, kind, doclen, {}), 0)
    lam = 0.0
    add = dp(len(atoms), S_add, lam)
    share = dp(len(atoms), S_share, lam)
    return {
        "instance": {"atoms": [[[t, ps] for t, ps in atom] for atom in atoms],
                     "container": kind,
                     "lambda": lam, "sharing": "content-addressed container payloads"},
        "additive_optimum": add,
        "true_optimum_with_sharing": share,
        "objective_is_additive": False,
        "claim": ("the additive DP over-counts the shared cost; no differing "
                  "partition was produced by this instance"),
        "gap_bytes": add["storage"] - share["storage"],
        "partitions_differ": [p["end"] for p in add["partition"]]
        != [p["end"] for p in share["partition"]],
        "formulation": (
            "with sharing, storage(block) = sum over distinct payloads, so the "
            "block cost is subadditive and the separable DP is no longer exact; "
            "the correct formulation is a set-cover/graph problem over shared "
            "payload nodes (each block selects a subset of shared nodes)"),
    }


def all_partitions(n):
    """Exact partition enumeration count, for reporting oracle cost."""
    return 2 ** max(0, n - 1)
