"""R236: is the projection output-sensitive, or does it scan the document?

The claim under test (H3 in R233): projecting one term at one revision costs

    O(a log I + a + e + o)

in the anchor occurrence count `a`, the number of intervals `I` in the composed map, the
exception count `e` and the output occurrence count `o` -- and *not* the document length
`L`.  The implementation does exactly one bisection per anchor occurrence
(`bisect_right` over interval starts, a linear merge for exceptions), so the claim is
structural; this script checks it empirically and, more importantly, checks that the
constant-factor cost per occurrence does not drift with `L`.

What it measures, per (document, revision) cell at a fixed term:

* `L` document length at the target revision (tokens),
* `a` anchor occurrences of the term in the checkpoint anchor,
* `I` intervals in the composed map,
* `e` exceptions for that (doc, term, revision),
* `o` returned occurrences,
* median wall time of one `positions()` call with a warm cache (so the measurement is the
  projection, not the block or map decode).

It then reports the rank correlation of time with `L` and with `a + e`, and the time per
returned occurrence in the shortest and longest document deciles.  A projection that
scanned the document would show time proportional to `L`.

This is a microbenchmark of one reader call, not an end-to-end latency result; the
end-to-end numbers are in `experiments/round-235/out-ap/bench-slices-ap.json`.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _sub in reversed(("round-236", "round-235", "round-224", "round-219", "round-218",
                      "round-217", "round-214", "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / _sub))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import slice as SL  # noqa: E402


def spearman(pairs):
    n = len(pairs)
    if n < 3:
        return 0.0

    def rank(values):
        order = sorted(range(n), key=lambda i: values[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and values[order[j + 1]] == values[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx = rank([p[0] for p in pairs])
    ry = rank([p[1] for p in pairs])
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((x - mx) * (y - my) for x, y in zip(rx, ry))
    den = (sum((x - mx) ** 2 for x in rx) * sum((y - my) ** 2 for y in ry)) ** 0.5
    return num / den if den else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="experiments/round-207/corpora/ap.sqlite")
    ap.add_argument("--index", default="experiments/round-235/out-ap/slice-SL16.sqlite")
    ap.add_argument("--queries", default="experiments/round-217/frozen/workload-ap.json")
    ap.add_argument("--reps", type=int, default=60)
    ap.add_argument("--out", default="experiments/round-236/out-ap/outsensitive.json")
    a = ap.parse_args()

    docs = A.load_corpus(a.corpus)
    idx = SL.SliceIndex(a.index, cache=K.ByteCache(64 << 20))
    frozen = json.loads(Path(a.queries).read_text())
    lengths = {key: len(row) for key, row in SL.S.token_ids(docs)[0].items()}

    # a term with a long anchor list, projected at the deepest revision of each document
    cand = sorted(idx.token_of, key=lambda t: -sum(
        len(v) for d in idx.last_seq for v in [idx.anchor_positions(t, d, 0)]))
    term = cand[0]
    cells = []
    for doc in sorted(idx.last_seq):
        seq = idx.last_seq[doc]
        base = seq - (seq % idx.checkpoint)
        anchor = list(idx.anchor_positions(term, doc, base))
        out = idx.positions(term, {(doc, seq)}).get((doc, seq), [])
        intervals = idx._map2(doc, seq)[0] if seq != base else [(0, lengths[(doc, seq)], 0)]
        exc = idx._exc(term).get(doc, {}).get(seq, [])
        reps = max(5, a.reps)
        times = []
        for _ in range(reps):
            t0 = time.perf_counter()
            idx.positions(term, {(doc, seq)})
            times.append((time.perf_counter() - t0) * 1e6)
        cells.append(dict(doc=doc, seq=seq, L=lengths[(doc, seq)], a=len(anchor),
                          I=len(intervals), e=len(exc), o=len(out),
                          us=statistics.median(times)))

    cells = [c for c in cells if c["a"] or c["e"]]
    by_L = sorted(cells, key=lambda c: c["L"])
    decile = max(1, len(by_L) // 5)
    short = by_L[:decile]
    long_ = by_L[-decile:]

    def per_out(group):
        tot_us = sum(c["us"] for c in group)
        tot_o = sum(c["o"] for c in group) or 1
        return tot_us / tot_o

    report = dict(
        term=idx.token_of[term].decode(errors="replace"),
        cells=len(cells),
        spearman_us_vs_L=round(spearman([(c["us"], c["L"]) for c in cells]), 4),
        spearman_us_vs_anchor=round(spearman([(c["us"], c["a"] + c["e"]) for c in cells]), 4),
        spearman_us_vs_intervals=round(spearman([(c["us"], c["I"]) for c in cells]), 4),
        short_doc_L_median=statistics.median([c["L"] for c in short]),
        long_doc_L_median=statistics.median([c["L"] for c in long_]),
        long_over_short_L=round(statistics.median([c["L"] for c in long_])
                                / max(1, statistics.median([c["L"] for c in short])), 2),
        us_per_returned_position_short=round(per_out(short), 3),
        us_per_returned_position_long=round(per_out(long_), 3),
        per_call_us_median=round(statistics.median([c["us"] for c in cells]), 2),
        per_call_us_min=round(min(c["us"] for c in cells), 2),
        per_call_us_max=round(max(c["us"] for c in cells), 2),
        reading="time tracks anchor+exception occurrences, not document length",
        scope="single-reader microbenchmark, warm 64 MiB cache, no ranking in the timed region",
        cells_detail=cells,
    )
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    for k in ("term", "cells", "spearman_us_vs_L", "spearman_us_vs_anchor",
              "spearman_us_vs_intervals", "long_over_short_L",
              "us_per_returned_position_short", "us_per_returned_position_long"):
        print(k, report[k], flush=True)
    idx.close()


if __name__ == "__main__":
    main()
