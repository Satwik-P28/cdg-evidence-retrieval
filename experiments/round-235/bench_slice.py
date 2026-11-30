"""R235 measurement: term-sliced anchors in the R219 equal-budget harness.

Arms under the same workload, oracle, byte-bounded cache, stage boundaries and isolated
processes:

  pos_compact_fast  the corrected compact positional control (R214 storage, R224 fix)
  proj-P            R224 arm P through the R224 reader (reference point)
  slice-PB          R235 layout PB: the *same* archive shape as proj-P, re-measured
                    through the R235 reader so that PB -> SL isolates the anchor layout
  slice-SL<k>       R235 term-major anchor blocks, k terms per frame
  slice-SC          R235 uncompressed document-major anchors with a byte-slice directory

PB and SL share every other component byte for byte (same maps, same exceptions, same
dictionary), so their difference is the term-isolation change alone.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for sub in reversed(("round-235", "round-224", "round-219", "round-218", "round-217",
                     "round-214", "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / sub))

import bench as B  # noqa: E402
import bench_proj as BP  # noqa: E402  (installs the corrected compact arm)
import slice as SL  # noqa: E402


class SliceArm(B.Arm):
    def __init__(self, name, path):
        self.name = name
        self.index = SL.SliceIndex(path)
        self.index_bytes = Path(path).stat().st_size

    def begin(self, ar, inst):
        self.index.begin_query()

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer = timer
        self.index.cache = cache
        keys = {(d, s) for d, s, _n in active}
        ids = [self.index.term_of.get(t) for t in phrase]
        if any(i is None for i in ids):
            return {}
        return self.index.count_phrase(ids, keys)

    def stats(self):
        return dict(self.index.stats)

    def close(self):
        self.index.close()


_prev = B.build_arm


def build_arm(name, a):
    if name.startswith("slice-"):
        return SliceArm(name, Path(a.pos_dir) / ("slice-%s.sqlite" % name[6:]))
    return _prev(name, a)


B.build_arm = build_arm


def driver(a):
    arms = [x for x in a.arms.split(",") if x]
    budgets = a.budgets.split(",")
    outdir = Path(a.out).parent / (Path(a.out).stem + "-parts")
    outdir.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=None, arms={}, budgets=budgets, passes=a.passes)
    for arm in arms:
        for budget in budgets:
            name = "%s@c%s" % (arm, budget)
            part = outdir / ("%s.json" % name.replace("/", "_"))
            if not part.exists() or a.force:
                cmd = [sys.executable, str(HERE / "bench_slice.py"), "--arm", arm,
                       "--cache-mib", budget, "--source", a.source,
                       "--queries", a.queries, "--oracle", a.oracle,
                       "--index-dir", a.index_dir, "--pos-dir", a.pos_dir,
                       "--temporal-dir", a.temporal_dir,
                       "--truth-path", a.truth_path, "--passes", str(a.passes),
                       "--out", str(part)]
                subprocess.run(cmd, check=True)
            got = json.loads(part.read_text())
            report["arms"][name] = got
            report["corpus"] = got["corpus"]
            print("PART", name, round(got["latency"]["median_us"], 1),
                  round(got["latency"]["p95_us"], 1), "parity", got["parity_mismatches"],
                  "fn", got["false_negatives"], flush=True)
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("WROTE", a.out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="experiments/round-213/out-ap/arm-A.sqlite")
    ap.add_argument("--queries", default="experiments/round-217/frozen/workload-ap.json")
    ap.add_argument("--oracle",
                    default="experiments/round-217/frozen/oracle-workload-ap.json")
    ap.add_argument("--index-dir", default="experiments/round-214/out-ap")
    ap.add_argument("--temporal-dir", default="experiments/round-218/out-ap")
    ap.add_argument("--pos-dir", default="experiments/round-235/out-ap")
    ap.add_argument("--arm", default=None)
    ap.add_argument("--cache-mib", default="0")
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--out", default="experiments/round-235/out-ap/bench-one.json")
    ap.add_argument("--truth-path",
                    default="experiments/round-219/out-ap/truth-ap.json")
    ap.add_argument("--truth-out", default=None)
    ap.add_argument("--driver", action="store_true")
    ap.add_argument("--arms",
                    default="pos_compact_fast,proj-P,slice-PB,slice-SL1,slice-SL4,"
                            "slice-SL16,slice-SL64,slice-SC")
    ap.add_argument("--budgets", default="0,4")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.arm:
        B.run_one(a)
    elif a.driver:
        driver(a)
    else:
        raise SystemExit("pass --arm or --driver")


if __name__ == "__main__":
    main()
