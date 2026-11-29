"""R226/R227 measurement: projection arms in the R219 equal-budget harness.

The R219 harness is reused unchanged in its accounting: same workload, same oracle, same
`ByteCache`, same stage boundaries, same isolated-process RSS.  Two additions:

* `proj-P`/`proj-P2` from `proj.py`.
* `pos_compact_fast`: the R214 compact positional control with an efficient phrase
  intersection.  R219's `CompactArm.lookup` rebuilt `set(other_list)` inside the loop over
  candidate positions, which charges the baseline for an avoidable Python cost.  Giving
  the control its best implementation is required before claiming a projection win.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for sub in reversed(("round-224", "round-219", "round-218", "round-217",
                     "round-214", "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / sub))

import archive as A  # noqa: E402
import bench as B  # noqa: E402
import mechanisms as M  # noqa: E402
import proj as R  # noqa: E402


class ProjArm(B.Arm):
    def __init__(self, name, path):
        self.name = name
        self.index = R.ProjIndex(path)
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


class FastCompactArm(B.CompactArm):
    """R214 compact positions with the phrase intersection done once per candidate."""

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer = timer
        ids = [self.index.term_of.get(t) for t in phrase]
        active_set = {(d, s) for d, s, _n in active}
        if any(i is None for i in ids):
            return {}
        if self.kind in ("tf", "tf+pos") and len(ids) == 1:
            return {(d, s): tf for d, s, tf in self._postings(ids[0], cache)
                    if (d, s) in active_set}
        maps = []
        for term in ids:
            maps.append({(d, s): pos for d, s, pos in self._positions(term, cache)
                         if (d, s) in active_set})
        out = {}
        for key, positions in maps[0].items():
            if any(key not in m for m in maps[1:]):
                continue
            others = [set(m[key]) for m in maps[1:]]
            n = 0
            for p in positions:
                if all((p + i + 1) in others[i] for i in range(len(others))):
                    n += 1
            if n:
                out[key] = n
        return out


_ORIGINAL = B.build_arm


def build_arm(name, a):
    if name.startswith("proj-"):
        return ProjArm(name, Path(a.pos_dir) / ("proj-%s.sqlite" % name[5:]))
    if name == "pos_compact_fast":
        return FastCompactArm(
            name, Path(a.index_dir) / "index-pos_compact.sqlite", "pos")
    return _ORIGINAL(name, a)


B.build_arm = build_arm


def driver(a):
    arms = a.arms.split(",")
    budgets = a.budgets.split(",")
    outdir = Path(a.out).parent / (Path(a.out).stem + "-parts")
    outdir.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=None, arms={}, budgets=budgets, passes=a.passes)
    for arm in arms:
        for budget in budgets:
            name = "%s@c%s" % (arm, budget)
            part = outdir / ("%s.json" % name.replace("/", "_"))
            if not part.exists() or a.force:
                cmd = [sys.executable, str(HERE / "bench_proj.py"), "--arm", arm,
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
                  round(got["latency"]["p95_us"], 1), got["parity_mismatches"],
                  got["false_negatives"], flush=True)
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
    ap.add_argument("--pos-dir", default="experiments/round-224/out-ap")
    ap.add_argument("--arm", default=None)
    ap.add_argument("--cache-mib", default="0")
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--out", default="experiments/round-224/out-ap/bench-one.json")
    ap.add_argument("--truth-path",
                    default="experiments/round-219/out-ap/truth-ap.json")
    ap.add_argument("--truth-out", default=None)
    ap.add_argument("--driver", action="store_true")
    ap.add_argument("--arms", default="pos_compact_fast,proj-P,proj-P2")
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
