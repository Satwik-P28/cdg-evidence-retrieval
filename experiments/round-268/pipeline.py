"""R270/R271/R272: exact kernels over real revision histories, their structural
measures, and an analytical execution selector.

For one reference per family the pipeline builds the byte-verified
copy/literal decomposition of every revision.  Primal rows, differential
corrections and the dual slab plan depend only on ``(intervals, m)`` and not on
the query, which is why the structural measures below are query-independent.
Queries are evaluated from the serialized dual plan, never from the builder's
objects.
"""

from __future__ import annotations

import hashlib
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "round-251"))

import algebra as A  # noqa: E402
import plan as P  # noqa: E402
import transport as T  # noqa: E402

TOKENIZER = "cdg-r251-word-lower-v1"


# ------------------------------------------------------------------ alignment
def family_intervals(corpus, ref_cid, cid):
    """Byte-verified token intervals of ``cid`` against reference ``ref_cid``."""
    ops = T.token_opcodes(corpus.tokens_of(ref_cid), corpus.tokens_of(cid))
    script = T.build_script(corpus.raw[ref_cid], corpus.spans(ref_cid),
                            corpus.raw[cid], corpus.spans(cid), ops)
    return [(a, b, l) for a, b, l in script.intervals() if l > 0]


def build_families(corpus, limit=None):
    """One family per article: the first revision is the reference of the rest."""
    by_article = {}
    for e in corpus.events:
        by_article.setdefault(e["article"], []).append(e)
    fams = []
    for article, events in by_article.items():
        events.sort(key=lambda e: e["ordinal"])
        ref = events[0]["cid"]
        versions = []
        for e in events[1:]:
            versions.append({"cid": e["cid"], "ordinal": e["ordinal"],
                             "tokens": corpus.tokens_of(e["cid"]),
                             "intervals": family_intervals(corpus, ref, e["cid"]),
                             "n": corpus.lengths[e["cid"]]})
        fams.append({"article": article, "ref": ref,
                     "ref_tokens": corpus.tokens_of(ref),
                     "versions": versions,
                     "ref_id": hashlib.sha256(
                         "\u0001".join(corpus.tokens_of(ref)).encode()).hexdigest()})
    fams = [f for f in fams if f["versions"]]
    fams.sort(key=lambda f: f["article"])
    return fams[:limit] if limit else fams


# ------------------------------------------------------------------ bundle
def bundle(family, m):
    """Primal rows, differential corrections and the serialized dual plan."""
    rows = [A.endpoint_row(v["intervals"], m) for v in family["versions"]]
    base, corr = A.differential({}, rows)
    plan = A.DualPlan.build(rows, m, len(family["ref_tokens"]))
    stored, body = P.bytes_of(plan, family["ref_id"], TOKENIZER)
    parsed, meta = P.decode(stored)
    return {"rows": rows, "base": base, "corr": corr, "plan": plan,
            "parsed": parsed, "stored": stored, "body": body, "meta": meta, "m": m}


# ------------------------------------------------------------------ queries
def phrase_pool(family, m, per_class=3, rng_seed=268):
    """Development query pool: reference, boundary, dense and absent phrases."""
    ref = family["ref_tokens"]
    out = []
    if len(ref) >= m:
        step = max(1, len(ref) // max(1, per_class))
        for i in range(0, len(ref) - m + 1, step):
            out.append(tuple(ref[i:i + m]))
    for v in family["versions"]:
        toks = v["tokens"]
        for _a, b, l in v["intervals"]:
            for c in (b, b + l):
                for s in (c - m, c - 1):
                    if 0 <= s and s + m <= len(toks):
                        out.append(tuple(toks[s:s + m]))
    if ref:
        counts = {}
        for t in ref:
            counts[t] = counts.get(t, 0) + 1
        dense = max(counts, key=lambda t: counts[t])
        out.append((dense,) * m)
    out.append(tuple(["zzabsentqq"] * m))
    seen = []
    for q in out:
        if len(q) == m and q not in seen:
            seen.append(q)
    h = hashlib.sha256(f"{family['article']}|{m}|{rng_seed}".encode()).digest()
    seen.sort(key=lambda q: hashlib.sha256(h + str(q).encode()).hexdigest())
    return seen[: max(1, per_class) * 4]


def verify_family(family, m, phrases, bnd):
    """Every kernel against independent destination scans, per query."""
    ref_tokens = family["ref_tokens"]
    idx = A.OccIndex(ref_tokens, m)
    results = {"queries": 0, "checks": 0, "failures": [],
               "kernel_ms": {"primal": [], "differential": [], "dual": [], "halo": []},
               "visited": [], "occ": [], "touched": []}
    L = max(m, 4)
    halos = [set(A.halo(v["intervals"], v["n"], L)) for v in family["versions"]]
    rows, base, corr, parsed = bnd["rows"], bnd["base"], bnd["corr"], bnd["parsed"]

    for phrase in phrases:
        occ = idx.occ(phrase)
        results["queries"] += 1
        results["checks"] += 4
        expected = [A.copied_count(occ, v["intervals"], m) for v in family["versions"]]
        scan = [A.classify(v["tokens"], phrase, v["intervals"], v["n"])
                for v in family["versions"]]

        def bad(label, detail):
            if len(results["failures"]) < 30:
                results["failures"].append({"check": label, "phrase": list(phrase),
                                            "article": family["article"], "detail": detail})

        if [s for s, _p in scan] != expected:
            bad("T2 real copied count", {"scan": [s for s, _p in scan], "kernel": expected})
        t0 = time.perf_counter()
        primal = [A.row_value(sorted(r.items()), occ) for r in rows]
        t1 = time.perf_counter()
        results["kernel_ms"]["primal"].append((t1 - t0) * 1000)
        if primal != expected:
            bad("primal row", {"primal": primal, "expected": expected})
        t0 = time.perf_counter()
        rebuilt = A.rebuild_rows(base, corr)
        delta = [A.row_value(sorted(r.items()), occ) for r in rebuilt]
        t1 = time.perf_counter()
        results["kernel_ms"]["differential"].append((t1 - t0) * 1000)
        if delta != expected:
            bad("differential rows", {"delta": delta, "expected": expected})
        t0 = time.perf_counter()
        counts, visited = parsed.count(occ)
        t1 = time.perf_counter()
        results["kernel_ms"]["dual"].append((t1 - t0) * 1000)
        results["visited"].append(visited)
        results["touched"].append(len(A.occupied_slabs(occ, parsed.slabs)))
        results["occ"].append(len(occ))
        if counts != expected:
            bad("dual plan", {"counts": counts, "expected": expected})
        t0 = time.perf_counter()
        prim = [0] * len(family["versions"])
        for k, v in enumerate(family["versions"]):
            H = halos[k]
            if not H:
                continue
            for s in A.occurrences(v["tokens"], phrase):
                if all(p in H for p in range(s, s + m)) and not any(
                        b <= s and s + m <= b + l for _a, b, l in v["intervals"]):
                    prim[k] += 1
        total = [c + p for c, p in zip(expected, prim)]
        t1 = time.perf_counter()
        results["kernel_ms"]["halo"].append((t1 - t0) * 1000)
        if total != [s + p for s, p in scan]:
            bad("halo primary total", {"total": total,
                                       "scan": [s + p for s, p in scan]})
    return results


# ------------------------------------------------------------------ measures
def measures(family, m):
    rows = [A.endpoint_row(v["intervals"], m) for v in family["versions"]]
    base, corr = A.differential({}, rows)
    plan = A.DualPlan.build(rows, m, len(family["ref_tokens"]))
    literal_tokens = sum(v["n"] - sum(l for _a, _b, l in v["intervals"])
                         for v in family["versions"])
    halo_tokens = sum(len(A.halo(v["intervals"], v["n"], max(m, 4)))
                      for v in family["versions"])
    return {
        "versions": len(family["versions"]),
        "intervals": sum(len(v["intervals"]) for v in family["versions"]),
        "literal_tokens": literal_tokens,
        "halo_tokens": halo_tokens,
        "reference_tokens": len(family["ref_tokens"]),
        "K_row": A.row_nnz(rows),
        "K_delta": A.delta_nnz(base, corr),
        "K_dual": plan.nnz(),
        "slabs": len(plan.slabs) - 1,
        "unique_vectors": len(plan.vectors),
    }


# ------------------------------------------------------------------ dispatch
def dispatch(results, meas, m):
    """Analytical operation estimates against measured kernel times."""
    chosen, oracle, rows = [], [], []
    chosen_name = []
    for i, visited in enumerate(results["visited"]):
        times = {"primal": results["kernel_ms"]["primal"][i],
                 "differential": results["kernel_ms"]["differential"][i],
                 "dual": results["kernel_ms"]["dual"][i]}
        bits = max(1, max(1, meas["slabs"]).bit_length())
        est = {"primal": meas["K_row"],
               "differential": meas["K_delta"],
               "dual": results["touched"][i] * bits + visited + meas["versions"]}
        pick = min(est, key=lambda k: est[k])
        best = min(times, key=lambda k: times[k])
        chosen.append(times[pick])
        chosen_name.append(pick)
        oracle.append(times[best])
        rows.append({"pick": pick, "best": best, "est": est, "ms": times,
                     "visited": visited, "occ": results["occ"][i]})
    ratios = [c / o for c, o in zip(chosen, oracle) if o > 0]
    return {
        "queries": len(rows),
        "chosen_median_ms": statistics.median(chosen) if chosen else 0.0,
        "oracle_median_ms": statistics.median(oracle) if oracle else 0.0,
        "regret_median": statistics.median(ratios) if ratios else 0.0,
        "regret_p95": (statistics.quantiles(ratios, n=20)[18]
                       if len(ratios) > 1 else (ratios[0] if ratios else 0.0)),
        "regret_max": max(ratios) if ratios else 0.0,
        "picks": {k: chosen_name.count(k) for k in ("primal", "differential", "dual")},
        "oracle_counts": {k: sum(1 for r in rows if r["best"] == k)
                          for k in ("primal", "differential", "dual")},
        "median_kernel_ms": {k: statistics.median(v) if v else 0.0
                             for k, v in results["kernel_ms"].items()},
        "rows": rows[:120],
    }
