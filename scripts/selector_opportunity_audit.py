#!/usr/bin/env python3
"""Development-only kernel selection opportunity audit; no candidate fitting.

Cost scenarios are explicitly modeled sensitivities, not latency measurements.
The oracle uses each row's costs and is a theoretical upper bound on savings.
"""
import argparse
import collections
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import unittest

KERNELS = ("primal", "differential", "dual")
SCENARIOS = {
    "measured_unit_model": (1, 1, 1),
    "primal_half": (.5, 1, 1),
    "primal_double": (2, 1, 1),
    "differential_half": (1, .5, 1),
    "differential_double": (1, 2, 1),
    "dual_half": (1, 1, .5),
    "dual_double": (1, 1, 2),
}

def summarize(rows, unit_ns, fixed_ns, multipliers):
    if not rows:
        raise ValueError("empty development block")
    costs = [[max(1, row["units"][i]) * unit_ns[k] * multipliers[i] + fixed_ns[k]
              for i, k in enumerate(KERNELS)] for row in rows]
    if not all(math.isfinite(c) and c > 0 for row in costs for c in row):
        raise ValueError("invalid cost")
    winner = [min(range(3), key=lambda i: (row[i], i)) for row in costs]
    mean = [statistics.mean(row[i] / min(row) for row in costs) for i in range(3)]
    best = min(range(3), key=lambda i: mean[i])
    regrets = [row[best] / min(row) for row in costs]
    return {
        "n": len(rows),
        "oracle_winner_counts": {k: winner.count(i) for i,k in enumerate(KERNELS)},
        "fixed_kernel_mean_regret": dict(zip(KERNELS,mean)),
        "best_fixed_kernel": KERNELS[best],
        "best_fixed_mean_regret": mean[best],
        "fraction_where_oracle_saves_at_least_10_percent": statistics.mean(r >= 1/0.9 for r in regrets),
        "max_best_fixed_regret": max(regrets),
        "modeled_aggregate_oracle_savings_fraction": 1 - sum(min(row) for row in costs)/sum(row[best] for row in costs),
    }

def analyze(rows, unit_ns, fixed_ns):
    families = collections.defaultdict(list)
    for r in rows:
        families[r["family"]].append(r)
    if not families:
        raise ValueError("missing development families")
    reports = {}
    for name,multipliers in SCENARIOS.items():
        overall = summarize(rows, unit_ns, fixed_ns,multipliers)
        per_family = {k:summarize(v, unit_ns, fixed_ns,multipliers) for k,v in sorted(families.items())}
        overall["families"] = per_family
        overall["equal_family_mean_best_fixed_regret"] = {
            k: statistics.mean(f["fixed_kernel_mean_regret"][k] for f in per_family.values())
            for k in KERNELS}
        reports[name] = overall
    return reports

class Tests(unittest.TestCase):
    def test_dominant_fixed(self):
        rows=[{"family":"a","units":[100,100,1]}]*4
        u=dict.fromkeys(KERNELS,1); f=dict.fromkeys(KERNELS,0)
        x=analyze(rows,u,f)["measured_unit_model"]
        self.assertEqual(x["best_fixed_kernel"],"dual")
        self.assertEqual(x["best_fixed_mean_regret"],1)
        self.assertEqual(x["modeled_aggregate_oracle_savings_fraction"],0)
    def test_crossing_kernels(self):
        rows=[{"family":"a","units":[1,100,100]},{"family":"b","units":[100,100,1]}]
        u=dict.fromkeys(KERNELS,1); f=dict.fromkeys(KERNELS,0)
        x=analyze(rows,u,f)["measured_unit_model"]
        self.assertGreater(x["modeled_aggregate_oracle_savings_fraction"],.9)
        self.assertEqual(x["oracle_winner_counts"],{"primal":1,"differential":0,"dual":1})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    source=a.source.resolve()
    sys.path.insert(0,str(source/"experiments/round-292"))
    import engine
    bench=engine.BENCH/"bench.json.gz"
    with gzip.open(bench,"rt") as stream:
        dev=json.load(stream)["dev"]
    # The sealed holdout file is never opened.
    measured=engine.measure_unit_costs()
    unit={k:measured[k] for k in KERNELS}
    fixed={"primal":40.0,"differential":90.0,"dual":60.0}
    rows,failures=engine.build_instances(dev,unit,fixed)
    if failures or not rows:
        raise ValueError(f"development correctness gate failed: {failures[:5]}")
    data={"scope":"development-only modeled opportunity; not native timing or a prospective result",
          "bench_sha256":hashlib.sha256(bench.read_bytes()).hexdigest(),
          "unit_ns":unit,"fixed_ns":fixed,"instances":len(rows),"kernel_failures":0,
          "scenarios":analyze(rows,unit,fixed),
          "raw_structural_observations":rows}
    a.out.write_text(json.dumps(data,indent=2)+"\n")
    for name,r in data["scenarios"].items():
        print(name,r["best_fixed_kernel"],r["best_fixed_mean_regret"],r["modeled_aggregate_oracle_savings_fraction"])
    return 0
if __name__=="__main__":
    raise SystemExit(main())
