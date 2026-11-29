"""R216: freeze the mechanisms and validate them outside the AP/Flask development sets.

Corpus: AP NewsEdits (`external/newsedits/ap.db`, sentence-level revisions).  Selection is
deterministic and recorded: entries with 4-8 versions, sorted by `entry_id`, first `--entries`.
Each version becomes one revision; sentences are joined in `sent_idx` order.

Nothing is retuned here.  The same tokenizer, checkpoint rule, BM25, query generator and
mechanism implementations are used; only the corpus changes.  Two measurement passes are
reported so repeated-run variation is visible, and per-query latency is stored for paired
comparison with the development corpus.

Availability of the other suggested corpora was checked: this workspace contains the AP
NewsEdits database and the Clark corpus checkout, but no CPython docs, Django docs or
Bitcoin BIPs revision history.  Those are reported as not run rather than replaced.
"""
import argparse
import json
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-214"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import core as c  # noqa: E402
import evaluate as E  # noqa: E402
import mechanisms as M  # noqa: E402
import oracle  # noqa: E402
import queries as Q  # noqa: E402


def build_corpus(src, out, entries=600, lo=4, hi=8):
    con = sqlite3.connect(str(src))
    counts = {e: n for e, n in con.execute(
        "SELECT entry_id, count(DISTINCT version) FROM split_sentences GROUP BY entry_id")}
    chosen = [e for e in sorted(counts) if lo <= counts[e] <= hi][:entries]
    # one batched read: the corpus has no index on entry_id, so per-entry queries would
    # scan 2.4M rows thousands of times
    by_entry = defaultdict(lambda: defaultdict(list))
    marks = ",".join("?" * min(100, len(chosen)))
    for start in range(0, len(chosen), 100):
        chunk = chosen[start:start + 100]
        q = ("SELECT entry_id, version, sent_idx, sentence FROM split_sentences"
             " WHERE entry_id IN (%s) ORDER BY entry_id, version, sent_idx"
             % ",".join("?" * len(chunk)))
        for entry, version, _idx, sentence in con.execute(q, chunk):
            if sentence is not None:
                by_entry[entry][version].append(sentence)
    rows = []
    for doc, entry in enumerate(chosen):
        versions = sorted(by_entry[entry])
        for seq, version in enumerate(versions):
            raw = "\n".join(by_entry[entry][version]).encode("utf-8")
            rows.append((doc, seq, c.sha(raw), raw))
    con.close()
    if out.exists():
        out.unlink()
    db = sqlite3.connect(str(out))
    db.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
               " PRIMARY KEY(doc,seq))")
    db.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()
    return dict(entries=len(chosen), revisions=len(rows),
                bytes=sum(len(r[3]) for r in rows),
                selection=f"entries with {lo}-{hi} versions, sorted entry_id, first {entries}")


def measure_twice(index, ar, frozen, oracle_hits, truth):
    first = E.measure_config("pass1", index, ar, frozen, oracle_hits, truth)
    second = E.measure_config("pass2", index, ar, frozen, oracle_hits, truth)
    return first, second


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--entries", type=int, default=600)
    ap.add_argument("--instances", type=int, default=24)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    corpus = out / "corpus-newsedits.sqlite"
    info = build_corpus(Path(a.db), corpus, entries=a.entries)
    docs = A.load_corpus(corpus)
    cutoffs = A.cutoffs_for(docs)
    frozen = Q.generate(docs, cutoffs)
    frozen["corpus"] = "newsedits"
    frozen["instances"] = frozen["instances"][:a.instances]
    frozen["frozen_sha256"] = Q.frozen_sha(frozen)
    qpath = out / "queries-newsedits.json"
    qpath.write_text(json.dumps(frozen, indent=1, sort_keys=True) + "\n")
    orc = oracle.run(corpus, qpath)
    oracle_hits = {i["instance"]: i["hits"] for i in orc["instances"]}
    (out / "oracle-newsedits.json").write_text(json.dumps(orc, indent=1) + "\n")

    built = A.build_corpus(corpus, out, arms=("A",))
    source = out / "arm-A.sqlite"
    ar = A.open_archive(source)
    truth = {}
    report = dict(corpus="newsedits", corpus_info=info, cutoffs=cutoffs,
                  instances=len(frozen["instances"]), source_bytes=built["arms"]["A"]["bytes"],
                  frozen_sha256=frozen["frozen_sha256"], configs={})
    for name, factory in (
            ("source", lambda: None),
            ("anchor_delta", lambda: M.Index(_build(M, source, out, "anchor_delta"))),
            ("tf_compact", lambda: M.Index(_build(M, source, out, "tf_compact"))),
            ("pos_compact", lambda: M.Index(_build(M, source, out, "pos_compact")))):
        t0 = time.perf_counter()
        idx = factory()
        build_s = time.perf_counter() - t0
        p1, p2 = measure_twice(idx, ar, frozen, oracle_hits, truth)
        size = 0 if idx is None else A.archive_bytes(out / ("index-%s.sqlite" % name))
        if idx is not None:
            idx.close()
        report["configs"][name] = dict(
            index_bytes=size, complete_bytes=report["source_bytes"] + size,
            premium_pct=100.0 * size / report["source_bytes"], build_s=build_s,
            pass1=p1, pass2=p2,
            median_variation_pct=(100.0 * (p2["latency"]["median_us"] - p1["latency"]["median_us"])
                                  / p1["latency"]["median_us"]))
    ar.con.close()
    (out / "results-newsedits.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: dict(bytes=v["complete_bytes"],
                              med1=round(v["pass1"]["latency"]["median_us"], 1),
                              med2=round(v["pass2"]["latency"]["median_us"], 1),
                              p95=round(v["pass1"]["latency"]["p95_us"], 1),
                              parity=v["pass1"]["parity"], fn=v["pass1"]["false_negatives"])
                      for k, v in report["configs"].items()}, indent=1))


def _build(M, source, out, kind):
    path = out / ("index-%s.sqlite" % kind)
    M.build_index(source, path, kind)
    return path


if __name__ == "__main__":
    main()
