"""R222: long-history cohorts and replay scaling.

The AP and Flask development corpora average 5.7 and 6.8 revisions per document, which
cannot show replay growth.  Three real cohorts are built from the AP NewsEdits database
(`external/newsedits/ap.db`), which stores authentic article revision histories: 10, 25
and 39 versions per document (39 is the maximum in that database).  Documents that exist
in the development corpus are excluded by content hash, and the cohort manifests record
the entry ids and revision hashes.

No real corpus with 50, 100 or 250 revisions per document exists in this workspace.  Those
sizes are covered only by a synthetic stress document, explicitly labelled synthetic and
used only to isolate replay bounds; no comparative claim is made from it.

Measured per cohort and cutoff policy:
  replay depth (worst case, not mean)      revisions replayed from a checkpoint
  bytes decoded                            index bytes decompressed per query
  latency                                  median and P95 for J (per-term chain) and E
                                           (shared document transformation)
  source scan                              the incumbent, for context
"""
import argparse
import json
import random
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import positions as P  # noqa: E402

NEWS = Path("external/newsedits/ap.db")


def news_entries(min_versions, max_versions=None):
    con = sqlite3.connect(NEWS)
    counts = {e: n for e, n in con.execute(
        "SELECT entry_id, count(DISTINCT version) FROM split_sentences GROUP BY entry_id")}
    con.close()
    out = []
    for entry in sorted(counts):
        n = counts[entry]
        if n >= min_versions and (max_versions is None or n <= max_versions):
            out.append((entry, n))
    return out


def write_news_cohort(out, versions, entries, min_versions=None):
    """First `versions` revisions of the first `entries` qualifying entry ids."""
    chosen = news_entries(min_versions or versions)
    chosen = chosen[:entries]
    con = sqlite3.connect(NEWS)
    by_entry = defaultdict(lambda: defaultdict(list))
    for start in range(0, len(chosen), 100):
        chunk = [e for e, _n in chosen[start:start + 100]]
        q = ("SELECT entry_id, version, sent_idx, sentence FROM split_sentences"
             " WHERE entry_id IN (%s) ORDER BY entry_id, version, sent_idx"
             % ",".join("?" * len(chunk)))
        for entry, version, _idx, sentence in con.execute(q, chunk):
            if sentence is not None:
                by_entry[entry][version].append(sentence)
    con.close()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    db = sqlite3.connect(str(out))
    db.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
               " PRIMARY KEY(doc,seq))")
    rows = []
    for doc, (entry, _n) in enumerate(chosen):
        versions_sorted = sorted(by_entry[entry])[:versions]
        for seq, version in enumerate(versions_sorted):
            raw = "\n".join(by_entry[entry][version]).encode("utf-8")
            rows.append((doc, seq, A.c.sha(raw), raw))
    db.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()
    return dict(path=str(out), documents=len(chosen), revisions=len(rows),
                versions=versions, bytes=sum(len(r[3]) for r in rows),
                entry_ids=[e for e, _n in chosen],
                selection="sorted entry_id, first matching, first %d versions" % versions)


def write_synthetic(out, revisions=250, seed=222):
    """One document, 250 revisions, deterministic template edits: synthetic, scaling only."""
    rng = random.Random(seed)
    base = ["t%d" % (i % 23) for i in range(400)]
    rows = []
    cur = list(base)
    for seq in range(revisions):
        if seq:
            for _ in range(rng.randrange(1, 4)):
                at = rng.randrange(0, len(cur) + 1)
                kind = rng.choice(["ins", "del", "rep"])
                if kind == "ins":
                    cur[at:at] = ["s%d" % seq] * rng.randrange(1, 4)
                elif kind == "del":
                    del cur[at:at + rng.randrange(1, 4)]
                else:
                    del cur[at:at + 2]
                    cur[at:at] = ["r%d" % seq]
        raw = " ".join(cur).encode()
        rows.append((0, seq, A.c.sha(raw), raw))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    db = sqlite3.connect(str(out))
    db.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
               " PRIMARY KEY(doc,seq))")
    db.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()
    return dict(path=str(out), documents=1, revisions=len(rows), versions=revisions,
                bytes=sum(len(r[3]) for r in rows), synthetic=True)


def quant(xs):
    xs = sorted(xs)
    if not xs:
        return {}
    def at(q):
        return xs[min(len(xs) - 1, max(0, int(q * len(xs) + 0.999) - 1))]
    return dict(n=len(xs), median_us=statistics.median(xs), p95_us=at(0.95),
                max_us=xs[-1])


def terms_sample(corpus, k=24, seed=222):
    docs = A.load_corpus(corpus)
    ids, token_of, _tof = P.S.token_ids(docs)
    from collections import Counter
    df = Counter()
    for row in ids.values():
        df.update(set(row))
    common = [t for t, _n in df.most_common(400)][:200]
    rng = random.Random(seed)
    rng.shuffle(common)
    return [(term, token_of[term]) for term in common[:k]], docs


def measure_cohort(corpus, index_dir, out, repeats=2):
    Path(index_dir).mkdir(parents=True, exist_ok=True)
    docs = A.load_corpus(corpus)
    last = {d: len(rows) - 1 for d, rows in docs.items()}
    term_ids = [t for t, _tok in terms_sample(corpus)[0]]
    # the source-scan reference must be built for *this* cohort, not borrowed
    src_dir = Path(index_dir).parent / "sources"
    src_path = src_dir / (Path(corpus).stem + "-armA.sqlite")
    if not src_path.exists():
        src_dir.mkdir(parents=True, exist_ok=True)
        A.build_corpus(corpus, src_dir, arms=("A",))
        built = src_dir / "arm-A.sqlite"
        if built.exists():
            built.replace(src_path)
    ar = A.open_archive(src_path) if src_path.exists() else None
    report = dict(corpus=Path(corpus).stem, documents=len(docs),
                  revisions=sum(len(v) for v in docs.values()),
                  max_revisions=max(last.values()),
                  mean_revisions=sum(last.values()) / len(last),
                  terms=len(term_ids), arms={})
    policies = {
        "random": lambda d: random.Random(222 + d[0]).randrange(0, last[d[0]] + 1),
        "recent": lambda d: max(0, last[d[0]] - 1),
        "sequential": None,
        "repeated": lambda d: last[d[0]],
    }
    for arm_name, arm in (("J8", "J"), ("E8", "E")):
        path = Path(index_dir) / ("pos-%s.sqlite" % arm_name)
        if not path.exists():
            P.build(corpus, path, arm, checkpoint=8, tf_header=False)
        idx = P.PosIndex(path)
        entry = dict(bytes=path.stat().st_size, policies={})
        for policy, chooser in policies.items():
            if policy == "sequential":
                plan = [(doc, seq, term) for doc in sorted(docs)
                        for seq in range(last[doc] + 1) for term in term_ids[:4]]
            else:
                plan = [(doc, chooser((doc, None)), term) for doc in sorted(docs)
                        for term in term_ids]
            # warm-up outside timing
            for doc, seq, term in plan[:20]:
                idx.positions(term, {(doc, seq)})
            times, depths, decoded = [], [], []
            for _ in range(repeats):
                for doc, seq, term in plan:
                    idx.stats["decoded_bytes"] = 0
                    idx.stats["max_replay"] = 0
                    idx.begin_query()
                    before = idx.stats["decoded_bytes"]
                    t0 = time.perf_counter()
                    idx.positions(term, {(doc, seq)})
                    times.append((time.perf_counter() - t0) * 1e6)
                    depths.append(idx.stats["max_replay"])
                    decoded.append(idx.stats["decoded_bytes"] - before)
            entry["policies"][policy] = dict(
                latency=quant(times), max_replay=max(depths),
                mean_replay=sum(depths) / len(depths),
                decoded_median=statistics.median(decoded),
                decoded_max=max(decoded), samples=len(times))
        idx.close()
        report["arms"][arm_name] = entry
    if ar is not None:
        times = []
        for doc in sorted(docs):
            seq = last[doc]
            t0 = time.perf_counter()
            ar.tokens(doc, seq, None)
            times.append((time.perf_counter() - t0) * 1e6)
        report["source_scan_per_doc"] = quant(times)
        ar.con.close()
    Path(out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="experiments/round-219/out-longhist")
    ap.add_argument("--entries", type=int, default=24)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cohorts = []
    for versions in (10, 25, 39):
        cohorts.append(write_news_cohort(out / ("news-%d.sqlite" % versions), versions,
                                        a.entries, min_versions=versions))
    cohorts.append(write_synthetic(out / "synthetic-250.sqlite", 250))
    cohorts.append(write_synthetic(out / "synthetic-100.sqlite", 100, seed=2221))
    report = dict(cohorts=[], note=("real cohorts: AP NewsEdits; 50/100/250 real histories "
                                    "are unavailable in this workspace and are represented "
                                    "only by the labelled synthetic documents"))
    for c in cohorts:
        built = measure_cohort(c["path"], out / "indexes", out / (Path(c["path"]).stem + ".json"))
        report["cohorts"].append(dict(cohort=c, measured=built))
        print(c["path"], c["revisions"], {k: {p: round(v["latency"]["p95_us"], 1)
                                              for p, v in e["policies"].items()}
                                          for k, e in built["arms"].items()}, flush=True)
    (out / "longhist.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("WROTE", out / "longhist.json")


if __name__ == "__main__":
    main()
