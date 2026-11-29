"""R227/R228 contracts: what one requested position list is allowed to activate.

For every (cutoff, term) of the frozen AP workload this records, per term query:

* compressed bytes activated (every blob read for that term, including the shared document
  checkpoint that the projection must decode to know the anchor positions),
* logical positions returned,
* dependency depth (objects that had to be decoded in order),
* replay steps (map applications),
* the per-query totals, so the additive term is visible.

The contract is reported as `fixed + proportional`: one document checkpoint plus one map
plus one exception blob are enough for arm P, whatever the revision depth, and the decoded
positional volume is bounded by the anchor list plus the term's exception list.  Arm P2
pays `(depth - 1)` maps and exception blobs instead, which is why it is the depth-bounded
alternative rather than the byte-bounded one.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for sub in reversed(("round-224", "round-219", "round-218", "round-217", "round-214",
                     "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / sub))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import proj as R  # noqa: E402


def active_keys(ar, cutoff):
    rows = ar.con.execute(
        "SELECT r.doc, r.seq FROM rev r JOIN doc d ON d.doc=r.doc "
        "WHERE r.seq = (CASE WHEN d.last_seq < ? THEN d.last_seq ELSE ? END) "
        "ORDER BY r.doc", (cutoff, cutoff)).fetchall()
    return {(d, s) for d, s in rows}


def quant(xs):
    xs = sorted(xs)
    if not xs:
        return {}
    n = len(xs)

    def at(q):
        return xs[min(n - 1, max(0, -(-int(q * n)) - 1))]
    return dict(n=n, median=xs[n // 2], p95=at(0.95), max=xs[-1])


def run(index_path, corpus, workload, budgets=(0, 1 << 22)):
    frozen = json.loads(Path(workload).read_text())
    ar = A.open_archive(corpus)
    idx = R.ProjIndex(index_path)
    out = dict(index=Path(index_path).stem, arm=idx.arm, checkpoint=idx.checkpoint,
               budgets={})
    for budget in budgets:
        cache = K.ByteCache(budget)
        idx.cache = cache
        per_term, per_query, depths, positions_out = [], [], set(), []
        for inst in frozen["instances"]:
            keys = active_keys(ar, inst["cutoff"])
            idx.begin_query()
            start_blobs = idx.stats["blobs"]
            total_q = 0
            for phrase in A.parse_query(inst["query"]):
                ids = [idx.term_of.get(t) for t in phrase]
                if any(i is None for i in ids):
                    continue
                before = idx.stats["decoded_bytes"]
                start = idx._call_bytes if hasattr(idx, "_call_bytes") else 0
                if len(ids) == 1:
                    got = idx.positions(ids[0], keys)
                    positions_out.append(sum(len(v) for v in got.values()))
                else:
                    got = idx.count_phrase(ids, keys)
                activated = idx._call_bytes
                per_term.append(activated)
                total_q += activated
            per_query.append(total_q)
            depths.add(idx.stats["dependency_depth"])
        out["budgets"][str(budget)] = dict(
            compressed_bytes_activated=quant(per_term),
            per_query_activated=quant(per_query),
            positions_returned=quant(positions_out),
            blob_reads=idx.stats["blobs"] - start_blobs,
            dependency_depth=max(depths) if depths else 0,
            max_replay=idx.stats["max_replay"],
            replay_steps=idx.stats["replay_steps"],
            cache=cache.stats(),
            bytes_per_position=(sum(per_term) / max(1, sum(positions_out))),
        )
    idx.close()
    ar.con.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True)
    ap.add_argument("--corpus", default="experiments/round-213/out-ap/arm-A.sqlite")
    ap.add_argument("--queries", default="experiments/round-217/frozen/workload-ap.json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    got = run(a.index, a.corpus, a.queries)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    for budget, row in got["budgets"].items():
        print(got["index"], budget, row["compressed_bytes_activated"],
              row["dependency_depth"], round(row["bytes_per_position"], 2), flush=True)


if __name__ == "__main__":
    main()
