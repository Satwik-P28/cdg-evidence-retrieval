"""R220 mechanism C: does a per-revision frequency header let unigrams skip positions?

Two archives are compared on identical data: arm J with `tf_header=True` (a `+tf` archive)
and the same arm with `tf_header=False`.  A unigram is answered from the header on the
first, and from a decoded position list on the second.  Both answers are checked against
the frozen oracle, so the comparison is a latency comparison of two exact paths.
"""
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "round-217", HERE.parent / "round-214",
          HERE.parent / "round-213", HERE.parent / "round-212"):
    sys.path.insert(0, str(p))

import archive as A  # noqa: E402
import bench  # noqa: E402
import positions as P  # noqa: E402

CORPUS = "experiments/round-207/corpora/ap.sqlite"
OUT = HERE / "out-ap"


def quantile(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def main():
    with_header = OUT / "pos-J8.sqlite"
    without = OUT / "pos-J8-nohdr.sqlite"
    if not without.exists():
        P.build(CORPUS, without, "J", checkpoint=8, tf_header=False)
    ar = A.open_archive("experiments/round-213/out-ap/arm-A.sqlite")
    frozen = json.load(open("experiments/round-217/frozen/workload-ap.json"))
    def active(cutoff):
        return ar.con.execute(
            "SELECT r.doc, r.seq, r.ntok FROM rev r JOIN doc d ON d.doc=r.doc "
            "WHERE r.seq = (CASE WHEN d.last_seq < ? THEN d.last_seq ELSE ? END) "
            "ORDER BY r.doc", (cutoff, cutoff)).fetchall()

    truth, snaps = {}, {}
    for inst in frozen["instances"]:
        rows = snaps.setdefault(inst["cutoff"], active(inst["cutoff"]))
        keys = {(d, s) for d, s, _n in rows}
        for phrase in A.parse_query(inst["query"]):
            if len(phrase) != 1 or (inst["cutoff"], phrase) in truth:
                continue
            truth[(inst["cutoff"], phrase)] = ar.tf_map(phrase, rows, inst["cutoff"], {})

    idx_h = P.PosIndex(with_header)
    idx_n = P.PosIndex(without)
    runs = {"header": [], "positions": []}
    mismatches = 0
    checked = 0
    for inst in frozen["instances"]:
        keys = {(d, s) for d, s, _n in snaps.setdefault(inst["cutoff"],
                                                         active(inst["cutoff"]))}
        for phrase in A.parse_query(inst["query"]):
            if len(phrase) != 1:
                continue
            tid = idx_h.term_of.get(phrase[0])
            for name, idx in (("header", idx_h), ("positions", idx_n)):
                t0 = time.perf_counter()
                if name == "header":
                    got = idx.tf_header_map(phrase[0], keys)
                else:
                    got = {k: len(v) for k, v in idx.positions(phrase[0], keys).items()
                           if v}
                runs[name].append((time.perf_counter() - t0) * 1e6)
                want = dict(truth.get((inst["cutoff"], phrase), {}))
                checked += 1
                if got != want:
                    mismatches += 1
    out = dict(corpus="ap", unigram_checks=checked, mismatches=mismatches,
               bytes=dict(header=with_header.stat().st_size,
                          positions=without.stat().st_size),
               header=dict(median_us=statistics.median(runs["header"]),
                           p95_us=quantile(runs["header"], 0.95), n=len(runs["header"])),
               positions=dict(median_us=statistics.median(runs["positions"]),
                              p95_us=quantile(runs["positions"], 0.95),
                              n=len(runs["positions"])))
    out["median_speedup"] = out["positions"]["median_us"] / out["header"]["median_us"]
    out["p95_speedup"] = out["positions"]["p95_us"] / out["header"]["p95_us"]
    (OUT / "tf-header.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
