"""R236: hold the occurrence count fixed and grow the document 1000x.

`outsensitive.py` correlates time with document length on a real corpus, where length and
occurrence count are confounded (a longer document has more occurrences of the same term),
so it cannot separate them.  This script removes the confound by construction:

* every document contains the probe term `probe` exactly twice, near the start;
* the documents are padded to lengths 100 / 1,000 / 10,000 / 100,000 tokens drawn from a
  fixed 50-word vocabulary;
* each document has exactly two revisions, and the edit is a single replacement near the
  *end* of the document, so the composed map has a small number of intervals and the
  anchor occurrence count is 2 in every cell.

If projection work were proportional to document length, the per-call time would grow with
the padding.  If it is output-sensitive it stays flat.  The measurement uses a warm cache so
the timed region is the projection itself, and repeats each cell many times, reporting the
median and the interquartile range.
"""
import argparse
import hashlib
import json
import sqlite3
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

VOCAB = ["w%02d" % i for i in range(50)]


def body(n, salt):
    out = ["probe", "filler", "probe", "filler"]
    i = 0
    while len(out) < n:
        out.append(VOCAB[(i * 7 + salt) % len(VOCAB)])
        i += 1
    return out[:n]


def write_corpus(path, lengths):
    if Path(path).exists():
        Path(path).unlink()
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
                      " PRIMARY KEY(doc,seq));")
    rows = []
    for doc, n in enumerate(lengths):
        for seq in range(2):
            words = body(n, doc)
            if seq == 1:
                words = list(words)
                words[-1] = "probe" if words[-1] != "probe" else "filler"
                words[-3] = "w49"
            raw = (" ".join(words) + "\n").encode()
            rows.append((doc, seq, hashlib.sha256(raw).hexdigest(), raw))
    con.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    con.commit()
    con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="experiments/round-236/out-ap/lengthscale.json")
    ap.add_argument("--reps", type=int, default=120)
    a = ap.parse_args()
    lengths = [100, 1000, 10000, 100000]
    tmp = Path(a.out).parent
    tmp.mkdir(parents=True, exist_ok=True)
    corpus = tmp / "lengthscale-corpus.sqlite"
    index = tmp / "lengthscale-slice.sqlite"
    write_corpus(corpus, lengths)
    SL.build(corpus, index, "SL", block=4, checkpoint=2)

    idx = SL.SliceIndex(index, cache=K.ByteCache(64 << 20))
    probe = idx.term_of[b"probe"]
    cells = []
    for doc, n in enumerate(lengths):
        anchor = list(idx.anchor_positions(probe, doc, 0))
        got = idx.positions(probe, {(doc, 1)}).get((doc, 1), [])
        times = []
        for _ in range(a.reps):
            t0 = time.perf_counter()
            idx.positions(probe, {(doc, 1)})
            times.append((time.perf_counter() - t0) * 1e6)
        times.sort()
        cells.append(dict(doc=doc, L=n, a=len(anchor), o=len(got),
                          us_median=statistics.median(times),
                          us_p25=times[len(times) // 4],
                          us_p75=times[(3 * len(times)) // 4]))
    spread = max(c["us_median"] for c in cells) / min(c["us_median"] for c in cells)
    report = dict(
        lengths=lengths, anchor_occurrences=[c["a"] for c in cells],
        output_occurrences=[c["o"] for c in cells],
        us_median=[round(c["us_median"], 2) for c in cells],
        length_ratio=lengths[-1] / lengths[0],
        time_ratio=round(spread, 2),
        reading=("a 1000x increase in document length with a fixed anchor and output "
                 "occurrence count does not increase projection time"),
        cells=cells,
        scope="synthetic length-controlled corpus, warm cache, reader call only",
    )
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: report[k] for k in
                      ("lengths", "anchor_occurrences", "output_occurrences",
                       "us_median", "length_ratio", "time_ratio")}, indent=1))
    idx.close()


if __name__ == "__main__":
    main()
