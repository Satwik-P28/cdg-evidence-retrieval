"""R271: separating storage repetitiveness from computational repetitiveness.

Four constructed families over a shared reference.  Each is exact (real token
sequences with validated copy/literal decompositions); only the decomposition
differs, so the comparison isolates representation structure from content.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import algebra as A  # noqa: E402
import pipeline as P  # noqa: E402


def make_family(name, ref, versions, article):
    return {"article": article, "ref": "r", "ref_tokens": list(ref),
            "ref_id": name, "versions": versions}


def vdict(tokens, intervals):
    return {"cid": f"c{abs(hash((tuple(tokens), tuple(intervals)))) % 10**8}",
            "ordinal": 0, "tokens": list(tokens), "intervals": list(intervals),
            "n": len(tokens)}


def cases(seed=268):
    N = 32
    ref = [f"t{i}" for i in range(N)]           # all tokens distinct
    out = []

    # R0: one full-document copy per version -- smallest source, one vector
    out.append(make_family("uniform-full-copy", ref,
                           [vdict(ref, [(0, 0, N)]) for _ in range(8)], "uniform"))
    # R1: the same storage (one interval per version) but staggered coordinates
    out.append(make_family("staggered-one-copy", ref,
                           [vdict(ref[i:], [(i, 0, N - i)]) for i in range(8)],
                           "staggered"))
    # R2: many tiny intervals per version, but identical coverage across versions
    frag = [(i, i, 1) for i in range(0, N, 2)]
    out.append(make_family("fragmented-identical", ref,
                           [vdict(ref, list(frag)) for _ in range(8)], "fragmented"))
    # R3: the same fragmentation, one interval per version shifted -> distinct vectors
    out.append(make_family("fragmented-shifted", ref,
                           [vdict(ref, [(i, i, 1) for i in range(v, N, 2)][:8])
                            for v in range(8)], "fragmented-shift"))

    # R4/R5: identical edit distance, different fragmentation
    a = [f"t{i}" for i in range(10)]
    b_mid = a[:4] + a[5:]          # one deletion in the middle
    b_end = a[:9]                 # one deletion at the end
    out.append(make_family("edit-mid", a, [vdict(b_mid, [(0, 0, 4), (5, 4, 5)])], "mid"))
    out.append(make_family("edit-end", a, [vdict(b_end, [(0, 0, 9)])], "end"))

    # R6/R7: two valid alignments of the same pair
    a2 = ["x", "y", "z"]
    b2 = ["x", "x", "y", "z"]
    out.append(make_family("align-two-intervals", a2,
                           [vdict(b2, [(0, 0, 1), (0, 1, 3)])], "a2i"))
    out.append(make_family("align-one-literal", a2,
                           [vdict(b2, [(0, 1, 3)])], "a1l"))
    return out


def measure(family, m, phrases):
    bnd = P.bundle(family, m)
    res = P.verify_family(family, m, phrases, bnd)
    meas = P.measures(family, m)
    meas.update({
        "stored_bytes": len(bnd["stored"]),
        "body_bytes": bnd["body"],
        "median_ms": {k: (statistics.median(v) if v else 0.0)
                      for k, v in res["kernel_ms"].items()},
        "visited_median": statistics.median(res["visited"]) if res["visited"] else 0,
        "touched_median": statistics.median(res["touched"]) if res["touched"] else 0,
        "failures": res["failures"],
        "queries": res["queries"],
    })
    return meas


def main():
    out = {"round": 271, "cases": []}
    for fam in cases():
        row = {"case": fam["article"]}
        strict = []
        for m in (1, 2):
            ref = fam["ref_tokens"]
            phrases = []
            for i in range(0, max(1, len(ref) - m + 1)):
                phrases.append(tuple(ref[i:i + m]))
            phrases = phrases[:6] + [tuple(["zzabsent"] * m)]
            row[f"m{m}"] = measure(fam, m, phrases)
            strict.extend(row[f"m{m}"]["failures"])
        row["failures"] = strict
        out["cases"].append(row)
    return out
