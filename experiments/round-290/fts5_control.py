"""Feature-matched FTS5 control for R291, stored as a durable artifact.

Two variants over the same revisions under the same tokenizer contract:

  content     fts5(version UNINDEXED, body)      -- what R291 compared
  contentless fts5(body, content='')             -- index-only, the storage
                                                    analogue of our plan

For each variant this records the on-disk size after 'optimize' and how often
the returned version set equals the project tokenizer's exact set, split by
phrase length.  Multi-token phrases are expected to disagree because
``unicode61 tokenchars '_'`` is not the project tokenizer even when the
single-token sets agree; that disagreement is reported, not hidden.

Usage: fts5_control.py OUT.json
"""
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import run290 as R

TOKENIZE = "unicode61 tokenchars '_'"


def _create(con, contentless):
    if contentless:
        con.execute("CREATE VIRTUAL TABLE fts USING fts5("
                    f"body, tokenize=\"{TOKENIZE}\", content='')")
    else:
        con.execute("CREATE VIRTUAL TABLE fts USING fts5("
                    f"version UNINDEXED, body, tokenize=\"{TOKENIZE}\")")


def measure(hist, contentless, per_bucket=2, reps=3):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    con = sqlite3.connect(tmp.name)
    _create(con, contentless)
    texts = [(" ".join(v["tokens"]), k) for k, v in enumerate(hist["versions"])]
    texts.append((" ".join(hist["reference_tokens"]), -1))
    if contentless:
        con.executemany("INSERT INTO fts(body) VALUES (?)", [(t,) for t, _ in texts])
    else:
        con.executemany("INSERT INTO fts VALUES (?, ?)",
                        [(str(k), t) for t, k in texts])
    con.commit()
    con.execute("INSERT INTO fts(fts) VALUES('optimize')")
    con.commit()
    con.close()
    size = Path(tmp.name).stat().st_size
    Path(tmp.name).unlink()

    con = sqlite3.connect(":memory:")
    _create(con, contentless)
    if contentless:
        con.executemany("INSERT INTO fts(body) VALUES (?)", [(t,) for t, _ in texts])
    else:
        con.executemany("INSERT INTO fts VALUES (?, ?)",
                        [(str(k), t) for t, k in texts])
    con.commit()

    vindexes = [R.VersionIndex(v["tokens"]) for v in hist["versions"]]
    per_m, times, n_checked, n_agree = {}, [], 0, 0
    for m in (1, 2, 4):
        buckets = R.query_plan(hist["reference_tokens"], m, per_bucket=per_bucket)
        agree = total = 0
        for q, _b, _f in R.flat_queries(buckets):
            phrase = '"' + " ".join(q) + '"'
            if contentless:
                best = None
                for _ in range(reps):
                    t0 = time.perf_counter()
                    rows = con.execute("SELECT rowid FROM fts WHERE fts MATCH ?",
                                       (phrase,)).fetchall()
                    dt = (time.perf_counter() - t0) * 1000.0
                    best = dt if best is None else min(best, dt)
                times.append(best)
                got = {int(r[0]) - 1 for r in rows if int(r[0]) - 1 >= 0}
            else:
                best = None
                for _ in range(reps):
                    t0 = time.perf_counter()
                    rows = con.execute("SELECT version FROM fts WHERE fts MATCH ?",
                                       (phrase,)).fetchall()
                    dt = (time.perf_counter() - t0) * 1000.0
                    best = dt if best is None else min(best, dt)
                times.append(best)
                got = {int(r[0]) for r in rows}
            want = {k for k in range(len(vindexes)) if vindexes[k].count(q)}
            total += 1
            agree += int(got == want)
        per_m[str(m)] = {"checked": total, "agreement": agree}
        n_checked += total
        n_agree += agree
    con.close()
    times.sort()
    return {"bytes": size, "checked": n_checked, "agreement": n_agree,
            "by_length": per_m,
            "median_ms": times[len(times) // 2] if times else None}


def main(out_path):
    out = {"provenance": "experiments/round-290/fts5_control.py; the same 63 "
                         "revisions plus reference per history, 'optimize' "
                         "applied, size = file bytes after close",
           "tokenizer_control": TOKENIZE,
           "histories": []}
    for key, only in (("cpython-reference-64", None),
                      ("tz-64", ["africa", "europe"])):
        for h in R.load_histories(key, only=only):
            row = {"history": h["name"], "versions": len(h["versions"]),
                   "reference_tokens": len(h["reference_tokens"])}
            for name, cl in (("content", False), ("contentless", True)):
                row[name] = measure(h, cl)
            out["histories"].append(row)
            print(f"  {h['name']} content={row['content']['bytes']} "
                  f"contentless={row['contentless']['bytes']} "
                  f"agree={row['contentless']['agreement']}/"
                  f"{row['contentless']['checked']}", flush=True)
    Path(out_path).write_text(json.dumps(out, indent=1) + "\n")
    print("wrote", out_path)


if __name__ == "__main__":
    main(sys.argv[1])
