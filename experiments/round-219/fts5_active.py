"""R219A: native FTS5 references that differ only in what they score.

R217 indexed every historical revision in one FTS5 table and filtered MATCH results to
active revision ids.  The candidate set was active, but `bm25()` used statistics from the
whole indexed corpus, so its idf was computed over revisions that are not in the snapshot.

Three references are measured here:

all_history       one FTS5 table over every revision; MATCH then join to active rows.
                  Candidate filter is correct, scoring statistics are not.
snapshot_ondemand a snapshot FTS5 table built for each cutoff from the active rows only,
                  scoring the right population.  Build time and snapshot storage are
                  charged separately from query time.
snapshot_prebuilt the same snapshot table built once during setup, kept on disk, and
                  queried without paying construction: an upper-bound reference for a
                  system that can afford one materialised snapshot per cutoff.

Even the snapshot variants are *performance references*, not parity arms: SQLite's bm25
idf is not the archive contract's, so top-10 agreement with the contract ranking is
reported as a rate.  No claim of ranking parity is made.
"""
import argparse
import json
import sqlite3
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402

RID = 100000


def body_of(tokens):
    return b" ".join(tokens).decode("ascii", "replace")


def build_all(con, ar):
    con.execute("CREATE VIRTUAL TABLE fts_all USING fts5(body,"
                " tokenize=\"unicode61 tokenchars '_' remove_diacritics 0\")")
    rows = []
    for (doc, seq) in sorted(ar.rows):
        rows.append((doc * RID + seq, body_of(ar.tokens(doc, seq))))
    con.executemany("INSERT INTO fts_all(rowid, body) VALUES (?,?)", rows)
    con.commit()


def top10(con, table, extra_join, term):
    # an FTS5 table cannot be aliased in MATCH/bm25, so the table name is used directly
    sql = ("SELECT %s.rowid FROM %s %s WHERE %s MATCH ? ORDER BY bm25(%s) LIMIT 10"
           % (table, table, extra_join, table, table))
    return [r[0] for r in con.execute(sql, (term,))]


def agreement(got, want):
    got_pairs = {(g // RID, g % RID) for g in got}
    if not want:
        return 1.0 if not got_pairs else 0.0
    return len(got_pairs & want) / len(want)


def quant(xs):
    xs = sorted(xs)
    def at(q):
        return xs[min(len(xs) - 1, max(0, int(q * len(xs) + 0.999) - 1))] if xs else 0.0
    return dict(samples=len(xs), median_us=statistics.median(xs) if xs else 0.0,
                p95_us=at(0.95), max_us=xs[-1] if xs else 0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="experiments/round-213/out-ap/arm-A.sqlite")
    ap.add_argument("--queries", default="experiments/round-217/frozen/workload-ap.json")
    ap.add_argument("--oracle",
                    default="experiments/round-217/frozen/oracle-workload-ap.json")
    ap.add_argument("--out", default="experiments/round-219/out-ap/fts5-active.json")
    a = ap.parse_args()
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: {tuple(h[:2]) for h in i["hits"]}
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    ar = A.open_archive(a.source)
    cutoffs = sorted({i["cutoff"] for i in frozen["instances"]})
    unigrams = [i for i in frozen["instances"]
                if len(i["query"]["phrases"]) == 1
                and len(i["query"]["phrases"][0].split()) == 1]

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    path = out.parent / "fts5-active.sqlite"
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    t0 = time.perf_counter()
    build_all(con, ar)
    all_build_s = time.perf_counter() - t0
    all_bytes = path.stat().st_size

    report = dict(corpus=frozen["corpus"], all_history=dict(
        build_s=all_build_s, bytes=all_bytes), cutoffs={},
        scoring_note="SQLite bm25 idf differs from the contract; agreement is a rate")

    # prebuilt snapshots, one per cutoff
    prebuilt = {}
    for cutoff in cutoffs:
        active = {d * RID + s: (d, s) for d, s, _n in ar.active(cutoff)}
        con.execute("CREATE TABLE act_%d(rowid INTEGER PRIMARY KEY)" % cutoff)
        con.executemany("INSERT INTO act_%d VALUES (?)" % cutoff,
                        [(k,) for k in active])
        name = "snap_%d" % cutoff
        con.execute("CREATE VIRTUAL TABLE %s USING fts5(body,"
                    " tokenize=\"unicode61 tokenchars '_' remove_diacritics 0\")" % name)
        before = path.stat().st_size
        t0 = time.perf_counter()
        con.executemany("INSERT INTO %s(rowid, body) VALUES (?,?)" % name,
                        [(k, body_of(ar.tokens(d, s))) for k, (d, s) in active.items()])
        con.commit()
        prebuilt[cutoff] = dict(build_s=time.perf_counter() - t0,
                                bytes=path.stat().st_size - before, active=len(active),
                                table=name)
    con.commit()
    after_prebuilt_bytes = path.stat().st_size

    for cutoff in cutoffs:
        insts = [i for i in unigrams if i["cutoff"] == cutoff]
        entry = dict(instances=len(insts), active=prebuilt[cutoff]["active"])
        # 1. all-history index, filtered to active rows
        times, agree = [], []
        join = "JOIN act_%d a ON a.rowid = fts_all.rowid" % cutoff
        for inst in insts:
            term = inst["query"]["phrases"][0]
            t0 = time.perf_counter()
            got = top10(con, "fts_all", join, term)
            times.append((time.perf_counter() - t0) * 1e6)
            agree.append(agreement(got, oracle[inst["instance"]]))
        entry["all_history"] = dict(latency=quant(times),
                                    top10_agreement=statistics.median(agree))
        # 2. on-demand snapshot
        name = "ondemand"
        con.execute("DROP TABLE IF EXISTS %s" % name)
        con.execute("CREATE VIRTUAL TABLE %s USING fts5(body,"
                    " tokenize=\"unicode61 tokenchars '_' remove_diacritics 0\")" % name)
        before = path.stat().st_size
        t0 = time.perf_counter()
        active = [(d, s) for d, s, _n in ar.active(cutoff)]
        con.executemany("INSERT INTO %s(rowid, body) VALUES (?,?)" % name,
                        [(d * RID + s, body_of(ar.tokens(d, s))) for d, s in active])
        con.commit()
        build_us = (time.perf_counter() - t0) * 1e6
        snap_bytes = path.stat().st_size - before
        times, agree = [], []
        for inst in insts:
            term = inst["query"]["phrases"][0]
            t0 = time.perf_counter()
            got = top10(con, name, "", term)
            times.append((time.perf_counter() - t0) * 1e6)
            agree.append(agreement(got, oracle[inst["instance"]]))
        entry["snapshot_ondemand"] = dict(latency=quant(times),
                                          build_us=build_us, bytes=snap_bytes,
                                          top10_agreement=statistics.median(agree))
        # 3. prebuilt snapshot
        times, agree = [], []
        for inst in insts:
            term = inst["query"]["phrases"][0]
            t0 = time.perf_counter()
            got = top10(con, prebuilt[cutoff]["table"], "", term)
            times.append((time.perf_counter() - t0) * 1e6)
            agree.append(agreement(got, oracle[inst["instance"]]))
        entry["snapshot_prebuilt"] = dict(
            latency=quant(times), bytes=prebuilt[cutoff]["bytes"],
            build_s=prebuilt[cutoff]["build_s"],
            top10_agreement=statistics.median(agree))
        report["cutoffs"][str(cutoff)] = entry
        print(cutoff, json.dumps({k: round(v["latency"]["median_us"], 1)
                                  for k, v in entry.items() if isinstance(v, dict)
                                  and "latency" in v}), flush=True)

    report["all_history"]["bytes"] = all_bytes
    report["prebuilt_total_bytes"] = after_prebuilt_bytes - all_bytes
    report["file_bytes"] = path.stat().st_size
    con.close()
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("WROTE", a.out)


if __name__ == "__main__":
    main()
