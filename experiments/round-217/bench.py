"""R217: corrected benchmark of the strong controls on a large frozen workload.

Arms
----
source_cold      source-only scan, fresh cache per query (the R213 baseline)
source_anchored  source-only scan with a bounded cross-query decoded-revision cache
tf_compact       R214 compact term-frequency postings
pos_compact      R214 compact positional postings
anchor_delta     R214 anchor-relative exact membership
tf+pos           TF for unigrams, positions for phrases
temporal-*       the six R218 temporal encodings
fts5_native      native FTS5 bm25 ranking (performance reference, not parity: its idf
                 differs from the contract's, so agreement is reported as a rate)

Every arm is checked against the frozen rankings and, separately, against source ground
truth for false negatives.  Truth is computed once per (cutoff, phrase) and shared, so the
verification cost is not charged to any arm's latency.

Latency is per query, measured with `perf_counter` on a warm OS cache, in separate cold
and repeated passes with shuffled orders.  It is not physical I/O.
"""
import argparse
import json
import math
import random
import resource
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-214"))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))
sys.path.insert(0, str(HERE.parent / "round-218"))

import archive as A  # noqa: E402
import mechanisms as M  # noqa: E402
import temporal as T  # noqa: E402


def quant(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return {}
    def at(q):
        return xs[min(n - 1, max(0, int(math.ceil(q * n)) - 1))]
    return dict(samples=n, median_us=statistics.median(xs), p95_us=at(0.95),
                p99_us=at(0.99), max_us=xs[-1], min_us=xs[0])


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


class Combo:
    def __init__(self, name, single, multi):
        self.name = name
        self.kind = name
        self.single = single
        self.multi = multi

    def tf_map(self, phrase, active, archive, cache=None):
        idx = self.single if len(phrase) == 1 else self.multi
        return idx.tf_map(phrase, active, archive, cache)

    def close(self):
        for idx in {id(self.single): self.single, id(self.multi): self.multi}.values():
            idx.close()


class Anchored:
    """Source scan with a bounded cache of decoded revisions across queries."""

    def __init__(self, archive, cap=4096):
        self.archive = archive
        self.cap = cap
        self.cache = {}
        self.kind = "source_anchored"

    def tf_map(self, phrase, active, _archive, cache=None):
        if len(self.cache) > self.cap:
            self.cache.clear()
        return self.archive.tf_map(phrase, active, None, self.cache)


def truth_table(ar, frozen):
    truth, t0 = {}, time.perf_counter()
    for inst in frozen["instances"]:
        active = ar.active(inst["cutoff"])
        for phrase in A.parse_query(inst["query"]):
            key = (inst["cutoff"], phrase)
            if key not in truth:
                truth[key] = ar.tf_map(phrase, active, inst["cutoff"], {})
    return truth, time.perf_counter() - t0


def measure(name, index, ar, frozen, oracle, truth, passes, seed=217):
    rows, fn = [], 0
    parity = True
    decoded, index_bytes, blocks, candidates = [], [], [], []
    for p in range(passes):
        order = list(frozen["instances"])
        random.Random(seed + p).shuffle(order)
        for inst in order:
            active = ar.active(inst["cutoff"])
            cache = {}
            ar.stats.clear()
            if hasattr(index, "stats"):
                for k in index.stats:
                    index.stats[k] = 0
            t0 = time.perf_counter()
            if index is None:
                tfs = [ar.tf_map(ph, active, inst["cutoff"], cache)
                       for ph in A.parse_query(inst["query"])]
            else:
                tfs = [index.tf_map(ph, active, ar, cache)
                       for ph in A.parse_query(inst["query"])]
            us = (time.perf_counter() - t0) * 1e6
            hits = [list(h) for h in A.rank_from_tfs(active, inst["query"], tfs)]
            if hits != oracle[inst["instance"]]:
                parity = False
            for phrase, tf in zip(A.parse_query(inst["query"]), tfs):
                if set(truth[(inst["cutoff"], phrase)]) - set(tf):
                    fn += 1
            decoded.append(ar.stats["decoded_bytes"])
            index_bytes.append(index.stats["index_bytes"] if index is not None
                               and hasattr(index, "stats") else 0)
            blocks.append(index.stats["blocks"] if index is not None
                          and hasattr(index, "stats") else 0)
            candidates.append(index.stats["candidates"] if index is not None
                              and hasattr(index, "stats") else 0)
            rows.append(dict(instance=inst["instance"], family=inst["family"],
                             cutoff=inst["cutoff"], repeat=inst["repeat"],
                             us=us, pass_=p))
    first = [r["us"] for r in rows if r["pass_"] == 0]
    later = [r["us"] for r in rows if r["pass_"] > 0]
    fam = {}
    for f in sorted({r["family"] for r in rows if r["pass_"] == 0}):
        fam[f] = quant([r["us"] for r in rows if r["pass_"] == 0 and r["family"] == f])
    return dict(name=name, latency=quant(first), latency_later=quant(later),
                by_family=fam, false_negatives=fn, parity=parity,
                decoded_median=statistics.median(decoded),
                index_bytes_median=statistics.median(index_bytes),
                blocks_median=statistics.median(blocks),
                candidates_median=statistics.median(candidates),
                passes=passes, samples=len(first))


def fts5_arm(ar, frozen, oracle, workdir):
    """Native FTS5 ranking: MATCH plus bm25 ordering over an active snapshot.

    Setup (building the index and materialising each snapshot) is charged separately from
    query time.  SQLite's bm25 idf is not the contract's, so this is a performance control,
    not a parity arm; top-10 agreement with the oracle is reported as a rate.
    """
    import sqlite3
    path = Path(workdir) / "fts5-native.sqlite"
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("CREATE VIRTUAL TABLE fts USING fts5(body, tokenize=\"unicode61 "
                "tokenchars '_' remove_diacritics 0\")")
    t0 = time.perf_counter()
    rows = []
    for key in sorted(ar.rows):
        toks = ar.tokens(*key)
        text = b" ".join(t for t in toks if all(b < 128 for b in t))
        rows.append((key[0], key[1], text.decode("ascii", "replace")))
    con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)",
                    [(d * 100000 + s, body) for d, s, body in rows])
    con.execute("CREATE TABLE rid(doc, seq, rid, PRIMARY KEY(doc,seq))")
    con.executemany("INSERT INTO rid VALUES (?,?,?)",
                    [(d, s, d * 100000 + s) for d, s, _b in rows])
    con.commit()
    build_s = time.perf_counter() - t0
    times, agree = [], []
    setup_s = 0.0
    for inst in frozen["instances"]:
        phrases = A.parse_query(inst["query"])
        if len(phrases) != 1 or len(phrases[0]) != 1:
            continue
        term = phrases[0][0].decode()
        active = ar.active(inst["cutoff"])
        t0 = time.perf_counter()
        con.execute("DROP TABLE IF EXISTS snap")
        con.execute("CREATE TEMP TABLE snap(rid INTEGER PRIMARY KEY)")
        con.executemany("INSERT INTO snap VALUES (?)",
                        [(d * 100000 + s,) for d, s, _n in active])
        setup_s += time.perf_counter() - t0
        t0 = time.perf_counter()
        got = [r[0] for r in con.execute(
            "SELECT fts.rowid FROM fts JOIN snap ON snap.rid = fts.rowid "
            "WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT 10", (term,))]
        times.append((time.perf_counter() - t0) * 1e6)
        want = {tuple(h[:2]) for h in oracle[inst["instance"]]}
        got_pairs = {(g // 100000, g % 100000) for g in got}
        agree.append(len(got_pairs & want) / max(1, len(want)))
    con.close()
    return dict(name="fts5_native", index_bytes=path.stat().st_size, build_s=build_s,
                setup_s=setup_s, latency=quant(times), top10_agreement=statistics.median(agree),
                instances=len(times),
                note="bm25() uses SQLite's idf, so ranking parity is not expected")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--oracle", required=True)
    ap.add_argument("--temporal-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--index-dir", default=None)
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--fts", action="store_true")
    ap.add_argument("--selective-json", default=None,
                    help="budget ledger; measures each admitted rare-term configuration")
    ap.add_argument("--arms", default=None,
                    help="comma-separated arm names to measure")
    ap.add_argument("--merge", action="store_true",
                    help="update the existing --out report instead of replacing it")
    a = ap.parse_args()
    out = Path(a.out)
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: i["hits"]
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    ar = A.open_archive(a.source)
    source_bytes = Path(a.source).stat().st_size
    truth, truth_s = truth_table(ar, frozen)
    rss0 = rss_mb()
    previous = (json.loads(out.read_text()) if a.merge and out.exists() else None)
    report = dict(corpus=frozen["corpus"], source_path=a.source, source_bytes=source_bytes,
                  workload_sha256=frozen["frozen_sha256"],
                  query_instances=len(frozen["instances"]), passes=a.passes,
                  truth_setup_s=truth_s, arms={}, rss_start_mb=rss0,
                  latency_basis="perf_counter, warm OS cache, single process, shuffled order")

    arms = [("source_cold", None), ("source_anchored", Anchored(ar))]
    for name, path in (("tf_compact", "index-tf_compact.sqlite"),
                       ("pos_compact", "index-pos_compact.sqlite"),
                       ("anchor_delta", "index-anchor_delta.sqlite")):
        p = Path(a.index_dir) / path if a.index_dir else Path(a.temporal_dir) / path
        if p.exists():
            arms.append((name, M.Index(p)))
    tf_idx = Path(a.index_dir) / "index-tf_compact.sqlite" if a.index_dir else None
    pos_idx = Path(a.index_dir) / "index-pos_compact.sqlite" if a.index_dir else None
    if tf_idx and pos_idx and tf_idx.exists() and pos_idx.exists():
        arms.append(("tf+pos", Combo("tf+pos", M.Index(tf_idx), M.Index(pos_idx))))
    temporal_paths = {}
    for kind in ("independent", "runs", "events", "checkpoints", "adaptive", "shared"):
        p = Path(a.temporal_dir) / ("temporal-%s.sqlite" % kind)
        if p.exists():
            temporal_paths[kind] = p
            arms.append(("temporal-" + kind, T.Temporal(p)))

    wanted = set(a.arms.split(",")) if a.arms else None
    for name, idx in arms:
        if wanted and name not in wanted:
            continue
        got = measure(name, idx, ar, frozen, oracle, truth, a.passes)
        report["arms"][name] = got
        print(name, json.dumps({k: round(v, 1) if isinstance(v, float) else v
                                for k, v in got["latency"].items()}), "fn", got["false_negatives"],
              "parity", got["parity"], flush=True)

    for kind, p in temporal_paths.items():
        name = "temporal-" + kind
        if name not in report["arms"]:
            continue
        report["arms"][name]["index_bytes"] = p.stat().st_size
        report["arms"][name]["complete_bytes"] = source_bytes + p.stat().st_size
        report["arms"][name]["premium_pct"] = 100.0 * p.stat().st_size / source_bytes
    for name in ("tf_compact", "pos_compact", "anchor_delta"):
        p = Path(a.index_dir) / ("index-%s.sqlite" % name) if a.index_dir else None
        if p and p.exists() and name in report["arms"]:
            report["arms"][name]["index_bytes"] = p.stat().st_size
            report["arms"][name]["complete_bytes"] = source_bytes + p.stat().st_size
            report["arms"][name]["premium_pct"] = 100.0 * p.stat().st_size / source_bytes
    if "tf+pos" in report["arms"]:
        size = tf_idx.stat().st_size + pos_idx.stat().st_size
        report["arms"]["tf+pos"]["index_bytes"] = size
        report["arms"]["tf+pos"]["complete_bytes"] = source_bytes + size
        report["arms"]["tf+pos"]["premium_pct"] = 100.0 * size / source_bytes
    for name in ("source_cold", "source_anchored"):
        if name not in report["arms"]:
            continue
        report["arms"][name]["index_bytes"] = 0
        report["arms"][name]["complete_bytes"] = source_bytes
        report["arms"][name]["premium_pct"] = 0.0

    if a.selective_json:
        ledger = json.loads(Path(a.selective_json).read_text())
        workdir = out.parent
        report["selective"] = []
        for entry in ledger["budgets"]:
            if not entry.get("admitted"):
                report["selective"].append(dict(cap_fraction=entry["cap_fraction"],
                                                admitted=False,
                                                cap_bytes=entry["cap_bytes"]))
                continue
            estimate = entry["measured"]["estimate_bytes"]
            name = "selective-%03d" % round(entry["cap_fraction"] * 100)
            path = workdir / (name + ".sqlite")
            M.build_index(a.source, path, "rare_presence", budget_bytes=estimate)
            idx = M.Index(path)
            got = measure(name, idx, ar, frozen, oracle, truth, 1)
            idx.close()
            got["index_bytes"] = path.stat().st_size
            got["complete_bytes"] = source_bytes + got["index_bytes"]
            got["premium_pct"] = 100.0 * got["index_bytes"] / source_bytes
            got["cap_bytes"] = entry["cap_bytes"]
            got["feasible"] = got["index_bytes"] <= entry["cap_bytes"]
            report["arms"][name] = got
            report["selective"].append(dict(name=name, cap_fraction=entry["cap_fraction"],
                                            admitted=True, cap_bytes=entry["cap_bytes"],
                                            index_bytes=got["index_bytes"],
                                            feasible=got["feasible"],
                                            median_us=got["latency"]["median_us"],
                                            p95_us=got["latency"]["p95_us"]))
            print(name, got["index_bytes"], round(got["latency"]["median_us"], 1),
                  round(got["latency"]["p95_us"], 1), got["parity"], flush=True)

    if a.fts:
        report["arms"]["fts5_native"] = fts5_arm(ar, frozen, oracle, out.parent)
        report["arms"]["fts5_native"]["complete_bytes"] = (
            source_bytes + report["arms"]["fts5_native"]["index_bytes"])

    report["rss_end_mb"] = rss_mb()
    ar.con.close()
    for _, idx in arms:
        if hasattr(idx, "close"):
            idx.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    if previous is not None:
        previous["arms"].update(report["arms"])
        previous["rerun"] = dict(arms=sorted(wanted or []), passes=a.passes)
        if "selective" in report:
            previous["selective"] = report["selective"]
        report = previous
    base = report["arms"]["source_cold"]["latency"]
    for name, got in report["arms"].items():
        got["median_ratio_to_source"] = (got["latency"]["median_us"] / base["median_us"]
                                        if base.get("median_us") else None)
        got["p95_ratio_to_source"] = (got["latency"]["p95_us"] / base["p95_us"]
                                      if base.get("p95_us") else None)
    out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("RESULT", json.dumps({k: dict(med=v["latency"].get("median_us"),
                                        p95=v["latency"].get("p95_us"),
                                        p99=v["latency"].get("p99_us"),
                                        bytes=v.get("complete_bytes"),
                                        parity=v.get("parity"))
                                for k, v in report["arms"].items()}))


if __name__ == "__main__":
    main()
