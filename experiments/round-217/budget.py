"""R217: a physical storage budget controller.

R214/R215 admitted index terms by *estimated* posting payload and then reported the real
file size afterwards, so a nominal +5% budget became +24.8% of physical storage.  This
module makes the budget physical:

* the cap is a fraction of the measured source-only archive;
* a candidate index is built to a real database, `VACUUM`ed, closed, and measured with
  `os.stat`;
* a configuration that exceeds its cap is infeasible and is never reported as a budget
  point;
* if even the smallest non-empty index exceeds the cap, the budget is reported as
  infeasible with the minimum measured size, not silently replaced by an empty index.

The controller also separates the three numbers that were previously conflated: payload
bytes (sum of stored blobs), page overhead (file size minus payload), and the complete
archive (source file + index file).
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-214"))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import mechanisms as M  # noqa: E402


def file_bytes(path):
    return os.stat(path).st_size


def payload_bytes(path):
    """Sum of the bytes actually stored in the index's blob columns."""
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
    total = 0
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
    for table in tables:
        cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
        blob_cols = [c for c in cols if c in ("data", "bits", "token", "hash")]
        if not blob_cols:
            continue
        for col in blob_cols:
            row = con.execute('SELECT COALESCE(SUM(LENGTH("%s")),0) FROM "%s"'
                              % (col, table)).fetchone()
            total += row[0] or 0
    con.close()
    return total


def regions(path):
    """Physical regions of one finalized database."""
    size = file_bytes(path)
    payload = payload_bytes(path)
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
    page_size = con.execute("PRAGMA page_size").fetchone()[0]
    page_count = con.execute("PRAGMA page_count").fetchone()[0]
    con.close()
    return dict(file_bytes=size, payload_bytes=payload,
                page_overhead=size - payload, page_size=page_size,
                page_count=page_count, page_count_bytes=page_size * page_count,
                pages_match=(page_size * page_count) == size)


class Budget:
    """Build a candidate index and admit it only if its actual size fits the cap."""

    def __init__(self, source_path, cap_fraction):
        self.source_path = Path(source_path)
        self.source_bytes = file_bytes(self.source_path)
        self.cap_fraction = cap_fraction
        self.cap_bytes = int(self.cap_fraction * self.source_bytes)

    def admit(self, path, region="index"):
        """Measure a built database and decide feasibility against this cap."""
        size = file_bytes(path)
        info = regions(path)
        info.update(path=str(path), region=region, cap_bytes=self.cap_bytes,
                    cap_fraction=self.cap_fraction,
                    feasible=size <= self.cap_bytes,
                    premium_pct=100.0 * size / self.source_bytes)
        return info


def build_under_cap(source_path, out_path, kind, cap_fraction, term_budget=0):
    """Build the largest admitted index for one mechanism under a physical cap.

    The mechanism's own admission parameter is its estimated term budget.  We search it
    downward until the *measured* file fits, and record every attempt so the gap between
    the estimate and the physical size is visible.
    """
    budget = Budget(source_path, cap_fraction)
    attempts = []
    best = None
    # The mechanism admits terms up to a payload estimate.  Scaling that estimate down
    # multiplicatively from a huge value never crosses the vocabulary cost, so bisect on
    # the estimate instead and keep the largest *measured* file that fits.
    lo, hi = 0, budget.cap_bytes
    for _ in range(8):
        if hi - lo < 2048:
            break
        estimate = (lo + hi) // 2
        M.build_index(source_path, out_path, kind,
                      budget_bytes=estimate if kind == "rare_presence" else None)
        measured = budget.admit(out_path)
        measured.update(estimate_bytes=estimate)
        attempts.append(dict(estimate_bytes=estimate, bytes=measured["file_bytes"],
                             feasible=measured["feasible"]))
        if measured["feasible"]:
            best = measured
            lo = estimate
        else:
            hi = estimate
    if not attempts:
        # the cap is smaller than the bisection resolution: measure the smallest index
        # this schema can build, so the infeasibility is reported with a real number
        M.build_index(source_path, out_path, kind, budget_bytes=0)
        measured = budget.admit(out_path)
        measured.update(estimate_bytes=0)
        attempts.append(dict(estimate_bytes=0, bytes=measured["file_bytes"],
                             feasible=measured["feasible"]))
    return dict(kind=kind, cap_fraction=cap_fraction, cap_bytes=budget.cap_bytes,
                source_bytes=budget.source_bytes, attempts=attempts,
                admitted=best is not None, measured=best, attempts_used=len(attempts),
                note=("infeasible: the smallest measured non-empty index exceeds the cap"
                      if best is None else "largest measured index under the cap"))


def minimum_nonempty_index(source_path, out_path):
    """Smallest non-empty index this mechanism can build: does any budget fit it?"""
    info = M.build_index(source_path, out_path, "rare_presence", budget_bytes=1)
    return dict(bytes=file_bytes(out_path), detail=regions(out_path),
                payload=info["bytes"])


def integrated_vs_separate(source_path, out_path, kind, workdir):
    """Separate index file vs the same index tables inside a copy of the source archive.

    Page overhead is per database, so an integrated archive should save one header, one
    freelist and one set of directory pages.  If the floor for a non-empty index is caused
    by page overhead, the integrated build should have a smaller floor.
    """
    import shutil
    import sqlite3
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    sep_path = workdir / ("separate-%s.sqlite" % kind)
    M.build_index(source_path, sep_path, kind)
    integ_path = workdir / ("integrated-%s.sqlite" % kind)
    shutil.copyfile(source_path, integ_path)
    scratch = workdir / ("scratch-%s.sqlite" % kind)
    if scratch.exists():
        scratch.unlink()
    M.build_index(source_path, scratch, kind)
    src = sqlite3.connect(scratch)
    dst = sqlite3.connect(integ_path)
    tables = [r[0] for r in src.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name != 'meta'")]
    for table in tables:
        exists = dst.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                             (table,)).fetchone()
        if exists:
            # doc/rev are the source archive's own (empty in the index build); keep the
            # source rows and only merge the index's own tables
            continue
        ddl = src.execute("SELECT sql FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
        dst.execute(ddl)
        cols = [r[1] for r in src.execute('PRAGMA table_info("%s")' % table)]
        rows = src.execute('SELECT * FROM "%s"' % table).fetchall()
        dst.executemany('INSERT INTO "%s" VALUES (%s)' % (table, ",".join("?" * len(cols))),
                        rows)
    dst.commit()
    A.finalize(dst)
    src.close()
    dst.close()
    scratch.unlink()
    sep = regions(sep_path)
    integ = dict(regions(integ_path))
    source_bytes = file_bytes(source_path)
    sep_complete = source_bytes + sep["file_bytes"]
    integ_complete = integ["file_bytes"]
    return dict(kind=kind, separate=sep, integrated=integ,
                separate_total=sep["file_bytes"], integrated_total=integ_complete,
                separate_complete=sep_complete, integrated_complete=integ_complete,
                integrated_saving=sep_complete - integ_complete,
                source_bytes=source_bytes,
                floor_share_separate=100.0 * sep["page_overhead"] / sep["file_bytes"],
                floor_share_integrated=100.0 * integ["page_overhead"] / integ_complete)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="source-only archive (arm A)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--budgets", default="0.05,0.10,0.20,0.40,0.60,1.00")
    a = ap.parse_args()
    out = Path(a.out).parent
    out.mkdir(parents=True, exist_ok=True)
    report = dict(source=a.source, source_bytes=file_bytes(a.source), budgets=[],
                  floor=minimum_nonempty_index(a.source, out / "floor.sqlite"),
                  integrated=integrated_vs_separate(a.source, out / "sep.sqlite",
                                                     "rare_presence", out / "work"))
    for frac in [float(x) for x in a.budgets.split(",")]:
        item = build_under_cap(a.source, out / ("budget-%03d.sqlite" % round(frac * 100)),
                               "rare_presence", frac, term_budget=int(1e9))
        report["budgets"].append(item)
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"source": report["source_bytes"],
                      "floor": report["floor"]["bytes"],
                      "integrated": report["integrated"]["separate_total"]
                      - report["integrated"]["integrated_total"],
                      "budgets": [(b["cap_fraction"], b["cap_bytes"],
                                   [t["bytes"] for t in b["attempts"]],
                                   b["admitted"]) for b in report["budgets"]]}, indent=1))


if __name__ == "__main__":
    main()
