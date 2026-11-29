"""R215: combine the mechanisms, sweep the storage budget, and measure the frontier.

Configurations
--------------
1. source only (R213 arm A)                      bounded source, no index
2. term-presence filter (presence_rev)           rejection without reconstruction
3. adjacency / positions (pos_compact)           exact phrase counts
4. anchor summaries + exact corrections           anchor_delta
5. compact TF postings                            tf_compact
6. hybrids at 5/10/20/40% storage budgets         tf postings for the highest-df terms,
                                                  presence for the rest, source fallback
7. full positional archive                        R213 arm E

Frontiers are computed, never asserted: a point is on a frontier only when no measured
point stores fewer bytes at no higher latency.  The 40% budget is a *ceiling*, so a
configuration may use less than its budget; the real size is always reported.
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-214"))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import evaluate as E  # noqa: E402
import mechanisms as M  # noqa: E402


class Combo:
    """Route a phrase to the cheapest structure that can answer it exactly."""

    def __init__(self, name, single, multi):
        self.name = name
        self.kind = name
        self.single = single
        self.multi = multi

    def tf_map(self, phrase, active, archive, cache=None):
        idx = self.single if len(phrase) == 1 else self.multi
        return idx.tf_map(phrase, active, archive, cache)


def pareto(points, y):
    out = []
    for p in points:
        if p.get(y) is None:
            continue
        dominated = any(q.get(y) is not None and q["complete_bytes"] <= p["complete_bytes"]
                        and q[y] <= p[y]
                        and (q["complete_bytes"] < p["complete_bytes"] or q[y] < p[y])
                        for q in points if q is not p)
        if not dominated:
            out.append(p)
    out.sort(key=lambda p: (p["complete_bytes"], p[y]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--oracle", required=True)
    ap.add_argument("--r213", required=True, help="R213 results json for this corpus")
    ap.add_argument("--r214", required=True, help="R214 results json for this corpus")
    ap.add_argument("--index-dir", required=True, help="R214 directory holding index blobs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--budgets", default="0.05,0.10,0.20,0.40")
    a = ap.parse_args()
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: i["hits"]
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    r213 = json.loads(Path(a.r213).read_text())
    r214 = json.loads(Path(a.r214).read_text())
    source_bytes = r213["arms"]["A"]["bytes"]
    ar = A.open_archive(a.source)
    truth = {}
    report = dict(corpus=frozen["corpus"], source_bytes=source_bytes,
                  full_positional_bytes=r213["arms"]["E"]["bytes"],
                  budgets=[float(b) for b in a.budgets.split(",")], configs=[])

    def add(name, got, index_bytes, family, build_s=0.0):
        report["configs"].append(dict(
            name=name, family=family, index_bytes=index_bytes,
            complete_bytes=source_bytes + index_bytes,
            premium_pct=100.0 * index_bytes / source_bytes,
            budget_used_pct=(100.0 * index_bytes / source_bytes) if family == "hybrid" else None,
            latency_median_us=got["latency"]["median_us"],
            latency_p95_us=got["latency"]["p95_us"],
            latency_p99_us=got["latency"]["p99_us"],
            decoded_median=got["decoded_median"], false_negatives=got["false_negatives"],
            parity=got["parity"], build_s=build_s,
            by_family={k: dict(median_us=v["median_us"], p95_us=v["p95_us"])
                       for k, v in got["by_family"].items()}))

    # reference arms measured in R213
    for arm, family in (("A", "source_only"), ("D", "row_store_tf"), ("E", "full_positional")):
        cell = r213["arms"][arm]
        report["configs"].append(dict(
            name="r213-" + arm, family=family, index_bytes=cell["bytes"] - source_bytes,
            complete_bytes=cell["bytes"],
            premium_pct=100.0 * (cell["bytes"] - source_bytes) / source_bytes,
            latency_median_us=cell["latency_first"]["median_us"],
            latency_p95_us=cell["latency_first"]["p95_us"],
            latency_p99_us=cell["latency_first"]["p99_us"],
            decoded_median=cell["decoded_bytes_per_query"], false_negatives=0,
            parity=cell["parity"], build_s=cell["build_s"], by_family=None))

    # individual mechanisms measured in R214
    for kind, cell in r214["configs"].items():
        add(kind, cell, cell["index_bytes"], "mechanism", cell["build_s"])

    out = Path(a.out).parent
    out.mkdir(parents=True, exist_ok=True)

    # budgeted selective acceleration: rare-term presence postings under each ceiling.
    # Terms are admitted by ascending document frequency (query-independent), and a
    # phrase containing any unindexed term falls back to the source scan, so pruning is
    # never unsound.
    report["selective_points"] = []
    for budget in report["budgets"]:
        ceiling = int(budget * source_bytes)
        path = out / ("rare-%d.sqlite" % ceiling)
        info = M.build_index(a.source, path, "rare_presence", budget_bytes=ceiling)
        idx = M.Index(path)
        got = E.measure_config("rare-budget-%02d" % round(budget * 100), idx, ar,
                               frozen, oracle, truth)
        idx.close()
        add("rare-budget-%02d" % round(budget * 100), got, info["bytes"], "selective")
        report["selective_points"].append(dict(budget=budget, ceiling_bytes=ceiling,
                                               index_bytes=info["bytes"],
                                               complete_bytes=source_bytes + info["bytes"]))

    # hybrid coverage endpoints: how much the tf/presence split buys, unbudgeted
    candidates = [0, 200, 800, 2000, 6000, 12000]
    built = []
    for k in candidates:
        path = out / ("hybrid-%d.sqlite" % k)
        info = M.build_index(a.source, path, "hybrid", top_terms=k)
        idx = M.Index(path)
        got = E.measure_config("hybrid-%d" % k, idx, ar, frozen, oracle, truth)
        idx.close()
        built.append((k, info["bytes"], got, info))
        add("hybrid-k%d" % k, got, info["bytes"], "hybrid")
    hybrid_points = [dict(k=k, index_bytes=size, complete_bytes=source_bytes + size,
                          median_us=got["latency"]["median_us"],
                          p95_us=got["latency"]["p95_us"])
                     for k, size, got, _info in built]

    # combinations: TF for unigrams, positions for phrases (exact, no reconstruction)
    idx_dir = Path(a.index_dir)
    tf_idx = M.Index(idx_dir / "index-tf_compact.sqlite")
    pos_idx = M.Index(idx_dir / "index-pos_compact.sqlite")
    anchor_idx = M.Index(idx_dir / "index-anchor_delta.sqlite")
    for name, single, multi, size in (
            ("anchor+pos", anchor_idx, pos_idx,
             (idx_dir / "index-anchor_delta.sqlite").stat().st_size
             + (idx_dir / "index-pos_compact.sqlite").stat().st_size),
            ("tf+pos", tf_idx, pos_idx,
             (idx_dir / "index-tf_compact.sqlite").stat().st_size
             + (idx_dir / "index-pos_compact.sqlite").stat().st_size)):
        combo = Combo(name, single, multi)
        got = E.measure_config(name, combo, ar, frozen, oracle, truth)
        add(name, got, size, "combination")
    for idx in (tf_idx, pos_idx, anchor_idx):
        idx.close()
    ar.con.close()

    for y in ("latency_median_us", "latency_p95_us"):
        report["pareto_" + y] = [dict(name=p["name"], complete_bytes=p["complete_bytes"],
                                      y=p[y], family=p["family"])
                                 for p in pareto(report["configs"], y)]
    report["hybrid_points"] = hybrid_points
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({p["name"]: dict(bytes=p["complete_bytes"],
                                      med=round(p["latency_median_us"], 1),
                                      p95=round(p["latency_p95_us"], 1),
                                      parity=p["parity"], fn=p["false_negatives"])
                      for p in report["configs"]}, indent=1))
    print("frontier_median", [p["name"] for p in report["pareto_latency_median_us"]])
    print("frontier_p95", [p["name"] for p in report["pareto_latency_p95_us"]])


if __name__ == "__main__":
    main()
