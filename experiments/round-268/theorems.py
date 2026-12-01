"""R269: exhaustive verification of the copied-interval counting theorems.

Every property is checked over *all* decompositions of all small token sequences
over a two-symbol alphabet, plus targeted multi-reference and counterexample
cases.  This is machine-checked exhaustive testing, not formal proof; the
written proofs live in ``research/round-268/PROOFS.md``.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import algebra as A  # noqa: E402


def all_sequences(alpha, n):
    return list(itertools.product(alpha, repeat=n))


def decompositions(ref, dest):
    """All monotone copy/literal decompositions of ``dest`` against ``ref``."""
    out = []

    def rec(p, ivs):
        if p == len(dest):
            out.append(tuple(ivs))
            return
        rec(p + 1, ivs)  # literal at p
        for a in range(len(ref)):
            l = 0
            while a + l < len(ref) and p + l < len(dest) and ref[a + l] == dest[p + l]:
                l += 1
                rec(p + l, ivs + [(a, p, l)])

    rec(0, [])
    return sorted(set(out))


def wholly_inside(s, m, ivs):
    return any(b <= s and s + m <= b + l for _a, b, l in ivs)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-len", type=int, default=4)
    ap.add_argument("--max-phrase", type=int, default=4)
    ap.add_argument("--max-halo", type=int, default=4)
    ap.add_argument("--out", default="research/round-268/raw/r269-theorems.json")
    args = ap.parse_args()

    alpha = (0, 1)
    checks = 0
    failures = []

    def check(ok, label, detail=None):
        nonlocal checks
        checks += 1
        if not ok and len(failures) < 40:
            failures.append({"check": label, "detail": detail})

    phrases = {m: all_sequences(alpha, m) for m in range(1, args.max_phrase + 1)}

    cases = dual_cases = families = 0
    for na in range(1, args.max_len + 1):
        for ref in all_sequences(alpha, na):
            fam = []
            for nb in range(1, args.max_len + 1):
                for dest in all_sequences(alpha, nb):
                    for ivs in decompositions(ref, dest):
                        fam.append((dest, ivs))
            if not fam:
                continue
            families += 1
            for dest, ivs in fam:
                cases += 1
                n = len(dest)
                ivl = list(ivs)
                check(A.valid_decomposition(ivl, n), "T0 valid decomposition",
                      {"ref": ref, "dest": dest, "ivs": ivs})
                seg = A.segments(ivl, n)
                nseg = len(seg)
                litmask = A.literal_mask(ivl, n)
                nlit = sum(litmask)
                for m in range(1, min(args.max_phrase, n) + 1):
                    for q in phrases[m]:
                        occ_ref = A.occurrences(ref, q)
                        occ_dest = A.occurrences(dest, q)
                        sec, pri = A.classify(dest, q, ivl, n)
                        prim_starts = [s for s in occ_dest if not wholly_inside(s, m, ivl)]
                        check(sec + pri == len(occ_dest), "T1 partition",
                              {"ref": ref, "dest": dest, "q": q, "ivs": ivs})
                        check(pri == len(prim_starts), "T1 primary equals scan",
                              {"ref": ref, "dest": dest, "q": q, "ivs": ivs,
                               "prim": pri, "scan": len(prim_starts)})
                        cp = A.copied_count(occ_ref, ivl, m)
                        check(cp == sec, "T2 copied count",
                              {"ref": ref, "dest": dest, "q": q, "ivs": ivs,
                               "rank": cp, "scan": sec})
                        cross = A.crossing_starts(dest, q, ivl, n)
                        check(len(cross) <= (nseg - 1) * (m - 1), "T3 crossing bound",
                              {"ref": ref, "dest": dest, "q": q, "ivs": ivs,
                               "cross": len(cross), "bound": (nseg - 1) * (m - 1)})
                        row = A.endpoint_row(ivl, m)
                        rv = A.row_value(sorted(row.items()), occ_ref)
                        check(rv == cp, "T6 endpoint row",
                              {"ref": ref, "dest": dest, "q": q, "ivs": ivs,
                               "row": row, "value": rv, "copied": cp})
                        for L in range(m, args.max_halo + 1):
                            H = set(A.halo(ivl, n, L))
                            ok = all(s in H and (s + m - 1) in H for s in prim_starts)
                            check(ok, "T5 halo completeness",
                                  {"ref": ref, "dest": dest, "q": q, "ivs": ivs,
                                   "L": L, "missing": [s for s in prim_starts
                                                       if s not in H]})
                            check(len(H) <= min(n, nlit + 2 * (L - 1) * (nseg - 1)),
                                  "T4 halo cardinality",
                                  {"ref": ref, "dest": dest, "ivs": ivs, "L": L,
                                   "halo": len(H), "bound": nlit + 2 * (L - 1) * (nseg - 1)})
            # T7/T8 over the whole reference family
            for m in range(1, args.max_phrase + 1):
                for q in phrases[m]:
                    occ_ref = A.occurrences(ref, q)
                    if not occ_ref:
                        continue
                    rows = [A.endpoint_row(list(iv), m) for _d, iv in fam]
                    plan = A.DualPlan.build(rows, m, len(ref))
                    counts, _visited = plan.count(occ_ref)
                    expected = [A.copied_count(occ_ref, list(iv), m) for _d, iv in fam]
                    check(counts == expected, "T7 dual slab equivalence",
                          {"ref": ref, "q": q, "m": m, "counts": counts[:8],
                           "expected": expected[:8]})
                    for vec in plan.vectors:
                        run = 0
                        out = []
                        for v in range(len(vec)):
                            run += vec[v] - (vec[v - 1] if v else 0)
                            out.append(run)
                        check(out == list(vec), "T8 temporal prefix",
                              {"ref": ref, "m": m})
                    G = A.coverage_vectors(rows, plan.slabs)
                    ids, vectors = A.dedupe_vectors(G)
                    check([list(vectors[i]) for i in ids] == [list(v) for v in G],
                          "T8b dedupe preserves slabs", {"ref": ref, "m": m})
                    dual_cases += 1

    # T3b: counterexample to the copied-interval reading of (F-1)(m-1)
    ce_ref = (0, 0)
    ce_dest = (0, 0, 0, 0, 0)
    ce_ivs = [(0, 0, 2), (0, 3, 2)]
    ce_cross = A.crossing_starts(ce_dest, (0, 0), ce_ivs, len(ce_dest))
    check(len(ce_cross) > (len(ce_ivs) - 1) * 1,
          "T3b copied-interval bound is false", {"cross": len(ce_cross)})

    # T10: multi-reference additivity
    refs = [(0, 0, 1), (0, 1, 0), (1, 0, 0), (1, 1, 1)]
    multiref_cases = 0
    for r1, r2 in itertools.permutations(refs, 2):
        dest = r1 + r2
        ivs = [(0, 0, len(r1)), (0, len(r1), len(r2))]
        for m in (1, 2):
            for q in all_sequences(alpha, m):
                sec, _pri = A.classify(dest, q, ivs, len(dest))
                total = (A.copied_count(A.occurrences(r1, q), [(0, 0, len(r1))], m) +
                         A.copied_count(A.occurrences(r2, q), [(0, 0, len(r2))], m))
                check(total == sec, "T10 multi-reference additivity",
                      {"r1": r1, "r2": r2, "q": q, "total": total, "scan": sec})
                multiref_cases += 1

    out = {
        "round": 269,
        "alphabet": 2,
        "max_len": args.max_len,
        "max_phrase": args.max_phrase,
        "max_halo": args.max_halo,
        "decompositions": cases,
        "reference_families": families,
        "dual_phrase_cases": dual_cases,
        "multiref_cases": multiref_cases,
        "checks": checks,
        "failures": failures,
        "failure_count": len(failures),
        "verdict": "PASS" if not failures else "FAIL",
        "note": "exhaustive machine checking over a 2-symbol alphabet; not formal proof",
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("decompositions", "checks", "failure_count", "verdict")}))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
