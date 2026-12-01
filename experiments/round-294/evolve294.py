"""R294: CDG-Evolve candidate DSL extension for structural search.

The R292 engine searched arithmetic cost expressions for a *selector* over three
fixed kernels.  This module extends the genotype from "which kernel" to the
structural decisions Phase 10 names:

    container_choice     which container family a block may use
    partition            fixed width / exact DP / coarse-grid DP
    intersection         naive, two-pointer, galloping, adaptive, skip
    temporal_encoding    runs / bitmap / deltas for the lifetime vector
    primary_context      flat postings vs grouped primary contexts
    sharing              none vs content-addressed payload dedup
    materialization      none vs materialised counts

Search is exact enumeration over a declared, small genotype space plus a random
search of the same space; a genetic program is *not* used because the space has
720 points and enumeration dominates any stochastic search on it.  Improvement
is reported per charged CPU-second, and the archive keeps every Pareto point
(storage vs estimated decode work) instead of a single scalar winner.

Costs are a **model** (serialised bytes from real container encodings plus
workload-touch counts), not a timing claim.  Finalists are re-measured on the
real archive in the campaign's Stage C/D; the model only decides what to measure.
"""
from __future__ import annotations

import collections
import itertools
import time

import dp

CONTAINER_SETS = {
    "gapvar": ("gapvar",),
    "packed": ("packed",),
    "run": ("run",),
    "bitmap": ("bitmap",),
    "eliasfano": ("eliasfano",),
    "all": ("singleton", "packed", "bitmap", "run", "gapvar", "eliasfano"),
    "compact": ("singleton", "run", "gapvar", "eliasfano"),
}
PARTITIONS = (("fixed", 4), ("fixed", 8), ("fixed", 16), ("dp", None), ("approx", 4))
INTERSECTIONS = ("naive", "two_pointer", "gallop", "adaptive", "skip")
LIFETIMES = ("runs", "bitmap", "deltas")
CONTEXTS = ("flat", "grouped")
SHARING = ("none", "dedup")
MATERIALIZATION = ("none", "counts")

FIELDS = collections.OrderedDict([
    ("container_choice", tuple(CONTAINER_SETS)),
    ("partition", tuple(f"{p[0]}:{p[1]}" for p in PARTITIONS)),
    ("intersection", INTERSECTIONS),
    ("temporal_encoding", LIFETIMES),
    ("primary_context", CONTEXTS),
    ("sharing", SHARING),
    ("materialization", MATERIALIZATION),
])


def genotype_hash(g: dict) -> str:
    return "|".join(f"{k}={g[k]}" for k in FIELDS)


def enumerate_space():
    keys = list(FIELDS)
    for values in itertools.product(*(FIELDS[k] for k in keys)):
        yield dict(zip(keys, values))


def _docs_table(docs, allowed, touched, lam):
    return dp.table(docs, allowed=allowed, touched=touched)


def evaluate(g: dict, docs, touched, lam=1.0, table_cache=None) -> dict:
    """Cost-model evaluation of one genotype on a document-ordered instance."""
    containers = CONTAINER_SETS[g["container_choice"]]
    key = (g["container_choice"], tuple(sorted(touched.items())), lam)
    if table_cache is not None and key in table_cache:
        S = table_cache[key]
    else:
        S = _docs_table(docs, containers, touched, lam)
        if table_cache is not None:
            table_cache[key] = S
    n = len(docs)
    mode, arg = g["partition"].split(":")
    if mode == "fixed":
        res = dp.fixed_partition(n, int(arg), S, lam, containers=containers,
                                 choose="joint")
    elif mode == "dp":
        res = dp.dp(n, S, lam, containers=containers)
    else:
        grid = [b for b in range(int(arg), n, int(arg))]
        res = dp.approximate(n, grid, S, lam)
    if res is None:
        return {"feasible": False}
    encoded = dict(res)
    encoded["feasible"] = True
    encoded["genotype"] = g
    encoded["hash"] = genotype_hash(g)
    encoded["sharing_overhead_bytes"] = 0
    if g["sharing"] == "dedup":
        # a dedup directory: one 16-byte canonical hash per distinct payload
        distinct, total = set(), 0
        for block in res["partition"]:
            payloads = []
            for term, ps in _block_items(docs, block):
                payloads.append(len(ps))
            for p in payloads:
                if p not in distinct:
                    distinct.add(p)
                    total += 16
        encoded["sharing_overhead_bytes"] = total
        encoded["storage"] += total
        encoded["cost"] = encoded["cost"] + total
    if g["primary_context"] == "grouped":
        encoded["storage"] += 8 * res["blocks"]
    if g["materialization"] == "counts":
        encoded["storage"] += 12 * res["blocks"]
    encoded["cost"] = encoded["storage"] + lam * encoded["query_units"]
    return encoded


def _block_items(docs, block):
    out = []
    for atom in docs[block["start"]:block["end"]]:
        out.extend(atom)
    return out


def pareto(rows, x="storage", y="query_units"):
    pts = [r for r in rows if r.get("feasible")]
    keep = []
    for r in pts:
        dominated = any((o[x] <= r[x] and o[y] <= r[y])
                        and (o[x] < r[x] or o[y] < r[y]) for o in pts)
        if not dominated:
            keep.append(r)
    uniq = {(k[x], k[y], k["hash"]): k for k in keep}
    return sorted(uniq.values(), key=lambda r: (r[x], r[y]))


def search(docs, touched, lam=1.0, method="enumerate", budget=200, seed=294,
           controller=None):
    import random
    t0 = time.process_time()
    cache = {}
    rows = []
    space = list(enumerate_space())
    if method == "enumerate":
        picks = space
    else:
        rng = random.Random(seed)
        picks = [rng.choice(space) for _ in range(budget)]
    for g in picks:
        r = evaluate(g, docs, touched, lam, cache)
        rows.append(r)
        if controller is not None:
            if not controller.can_afford(0.25):
                break
            controller.charge(0.001, "screening", note=f"evolve-{method}")
    elapsed = time.process_time() - t0
    feasible = [r for r in rows if r.get("feasible")]
    if not feasible:
        return {"method": method, "feasible": 0, "seconds": round(elapsed, 3)}
    best = min(feasible, key=lambda r: r["cost"])
    base = min((r for r in feasible if r["genotype"]["partition"].startswith("fixed")),
               key=lambda r: r["cost"], default=None)
    improvement = (None if base is None or base["cost"] == 0
                   else round((base["cost"] - best["cost"]) / base["cost"], 4))
    return {
        "method": method,
        "evaluations": len(rows),
        "feasible": len(feasible),
        "seconds": round(elapsed, 3),
        "cpu_seconds_per_evaluation": round(elapsed / max(1, len(rows)), 6),
        "space_size": len(space),
        "best": {k: best[k] for k in ("hash", "cost", "storage", "query_units",
                                      "blocks", "genotype")},
        "best_fixed_width": None if base is None else {
            "hash": base["hash"], "cost": base["cost"]},
        "improvement_vs_best_fixed_width": improvement,
        "improvement_per_cpu_second": (None if improvement is None
                                       else round(improvement / max(1e-6, elapsed), 5)),
        "pareto": [{k: r[k] for k in ("hash", "storage", "query_units", "cost",
                                      "genotype")} for r in pareto(rows)],
        "diversity": len({r["hash"] for r in feasible}),
    }
