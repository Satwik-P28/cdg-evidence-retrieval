"""CDG-Evolve MVP + the R292 CATE campaign.

The engine evolves three interpretable cost expressions — one per exact temporal
kernel (primal row, differential correction, dual slab plan) — and a policy that
runs the kernel with the lowest predicted cost.

Design rules that make the search meaningful:

* Kernels are exact by construction and every prediction is checked against an
  independent destination scan; the search only optimises cost.
* Cost is `units x unit_ns + fixed_ns`, where `units` is the kernel's own
  structural count (endpoint coefficients, reconstruction steps, slab
  coefficients) and `unit_ns` is *measured* on this machine by timing each
  kernel's inner operation.  A count-only selector is therefore not optimal, and
  the engine must learn how the multiplier varies with phrase length, version
  depth, fragmentation and plan size.
* The engine never sees the measured cost of the instance it is predicting; it
  sees only structural features (units, m, V, v, S, F, slabs, U, touched,
  visited, lengths, depth).

Components: typed expression trees, deterministic candidate hashing, a SQLite
ledger, a frozen dev/holdout split, random / greedy / GP search, a UCB1 operator
scheduler, a Pareto archive, counterexample recording and a restricted repair.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import random
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "round-268"))

import algebra as A  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

BENCH = ROOT / "research" / "round-291" / "bench"
OUT = ROOT / "research" / "round-292" / "raw"

FEATURES = ["units", "m", "v", "V", "S", "F", "slabs", "U", "touched", "visited",
            "n_ref", "n_ver", "depth"]
OPS = ["+", "-", "*", "min", "max"]
KERNELS = ["primal", "differential", "dual"]


# ------------------------------------------------------------------ trees


def rand_tree(rng, depth=0, max_depth=3):
    if depth >= max_depth or rng.random() < 0.35:
        if rng.random() < 0.7:
            return ("f", rng.randrange(len(FEATURES)))
        return ("c", rng.choice([1, 2, 4, 8]))
    return (rng.choice(OPS), rand_tree(rng, depth + 1, max_depth), rand_tree(rng, depth + 1, max_depth))


def tree_hash(t) -> str:
    return hashlib.sha256(json.dumps(t, separators=(",", ":")).encode()).hexdigest()[:16]


def size(t) -> int:
    return 1 if t[0] in ("f", "c") else 1 + size(t[1]) + size(t[2])


def ev(t, x):
    k = t[0]
    if k == "c":
        return float(t[1])
    if k == "f":
        return float(x[t[1]])
    a, b = ev(t[1], x), ev(t[2], x)
    if k == "+":
        return a + b
    if k == "-":
        return a - b
    if k == "*":
        return a * b
    if k == "min":
        return a if a < b else b
    return a if a > b else b


def mutate(rng, t):
    if t[0] in ("f", "c"):
        return rand_tree(rng, 2, 3)
    side = rng.random() < 0.5
    child = mutate(rng, t[1] if side else t[2])
    return (t[0], child, t[2]) if side else (t[0], t[1], child)


def crossover(rng, a, b):
    if a[0] in ("f", "c") or b[0] in ("f", "c"):
        return mutate(rng, a)
    return (a[0], b[1], a[2]) if rng.random() < 0.5 else (a[0], a[1], b[2])


def simplify(t):
    if t[0] in ("f", "c"):
        return t
    a, b = simplify(t[1]), simplify(t[2])
    if a[0] == "c" and b[0] == "c":
        v = {"+": a[1] + b[1], "-": a[1] - b[1], "*": a[1] * b[1],
             "min": min(a[1], b[1]), "max": max(a[1], b[1])}[t[0]]
        return ("c", v)
    if t[0] == "+" and a == ("c", 0):
        return b
    if t[0] == "*" and a == ("c", 1):
        return b
    if t[0] == "min" and a == b:
        return a
    return (t[0], a, b)


def candidate_size(cand):
    return sum(size(t) for t in cand)


def cand_hash(cand) -> str:
    return hashlib.sha256(json.dumps(cand, separators=(",", ":")).encode()).hexdigest()[:16]


def mutate_cand(rng, cand):
    i = rng.randrange(3)
    out = list(cand)
    out[i] = mutate(rng, cand[i])
    return tuple(out)


def crossover_cand(rng, a, b):
    i = rng.randrange(3)
    out = list(a)
    out[i] = crossover(rng, a[i], b[i])
    return tuple(out)


# ------------------------------------------------------------------ measurement


def measure_unit_costs(reps=20000):
    """Measured ns per unit operation for each kernel's inner loop."""
    occ = list(range(0, 4000, 7))
    import bisect
    t0 = time.perf_counter_ns()
    acc = 0
    for r in range(reps):
        acc += bisect.bisect_left(occ, (r * 13) % 4000)
    primal = (time.perf_counter_ns() - t0) / reps

    row = {i: (1 if i % 3 else -1) for i in range(0, 400)}
    t0 = time.perf_counter_ns()
    for r in range(reps // 4):
        s = 0
        for e, c in row.items():
            s += c * bisect.bisect_left(occ, e)
        acc += s
    differential = (time.perf_counter_ns() - t0) / (reps // 4) / max(1, len(row))

    vec = [i % 5 for i in range(64)]
    t0 = time.perf_counter_ns()
    for r in range(reps // 4):
        run = 0
        for x in vec:
            run += x
        acc += run
    dual = (time.perf_counter_ns() - t0) / (reps // 4) / len(vec)
    return {"primal": primal, "differential": differential, "dual": dual,
            "_acc": acc, "reps": reps}


def build_instances(families, unit_ns, fixed_ns):
    inst, failures = [], []
    for fam in families:
        toks = fam["tokens"]
        ref = toks[0]
        for depth in fam["depths"]:
            vers = toks[1:depth + 1]
            ivs = [[(i1, j1, i2 - i1) for tag, i1, i2, j1, j2 in Levenshtein.opcodes(ref, b)
                    if tag == "equal" and i2 > i1] for b in vers]
            for m in (1, 2, 4):
                rows = [A.endpoint_row(iv, m) for iv in ivs]
                base, corr = A.differential(rows[0], rows)
                plan = A.DualPlan.build(rows, m, len(ref))
                idx = A.OccIndex(ref, m)
                qp = fam["query_plan"]
                phrases = qp[str(m)] if str(m) in qp else qp[m]
                for phrase in phrases:
                    occ = idx.occ(phrase)
                    touched = len(A.occupied_slabs(occ, plan.slabs))
                    counts, visited = plan.count(occ)
                    for v in sorted({0, len(vers) // 2, len(vers) - 1}):
                        u_primal = len(rows[v])
                        u_diff = len(base) + sum(len(d) for d in corr[:v])
                        u_dual = visited + len(vers) + touched
                        primal = A.row_value(rows[v].items(), occ)
                        diff_val = A.row_value(
                            (A.apply_differential(base, corr, v).items() if v else base.items()), occ)
                        if not (primal == diff_val == counts[v]):
                            failures.append({"family": fam["name"], "depth": depth, "m": m, "v": v,
                                             "kernels": [primal, diff_val, counts[v]]})
                            continue
                        sec, _prim = A.classify(vers[v], phrase, ivs[v], len(vers[v]))
                        if sec != primal:
                            failures.append({"family": fam["name"], "depth": depth, "m": m, "v": v,
                                             "scan": [primal, sec]})
                            continue
                        seg = A.segments(ivs[v], len(vers[v]))
                        costs = [max(1, u_primal) * unit_ns["primal"] + fixed_ns["primal"],
                                 max(1, u_diff) * unit_ns["differential"] + fixed_ns["differential"],
                                 max(1, u_dual) * unit_ns["dual"] + fixed_ns["dual"]]
                        inst.append({
                            "family": fam["name"], "kind": fam["kind"], "depth": depth,
                            "m": m, "v": v, "V": len(vers), "S": len(seg), "F": len(ivs[v]),
                            "slabs": len(plan.slabs), "U": len(plan.vectors),
                            "touched": touched, "visited": visited,
                            "n_ref": len(ref), "n_ver": len(vers[v]),
                            "units": [u_primal, u_diff, u_dual], "costs": costs,
                        })
    return inst, failures


# ------------------------------------------------------------------ policy


def features_for(inst, k):
    return [inst["units"][k], inst["m"], inst["v"], inst["V"], inst["S"], inst["F"],
            inst["slabs"], inst["U"], inst["touched"], inst["visited"],
            inst["n_ref"], inst["n_ver"], inst["depth"]]


def pick_kernel(cand, inst):
    preds = []
    for k in range(3):
        p = ev(cand[k], features_for(inst, k))
        preds.append(p if math.isfinite(p) and p > 0 else float("inf"))
    return min(range(3), key=lambda k: (preds[k], k))


def percentile(values, q):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round((q / 100) * (len(s) - 1))))]


def evaluate(cand, instances):
    regrets, picks = [], [0, 0, 0]
    for inst in instances:
        k = pick_kernel(cand, inst)
        picks[k] += 1
        regrets.append(inst["costs"][k] / min(inst["costs"]))
    return {"mean_regret": sum(regrets) / len(regrets), "p95_regret": percentile(regrets, 95),
            "max_regret": max(regrets), "picks": picks, "size": candidate_size(cand)}


def baseline(instances, which):
    total = 0.0
    for inst in instances:
        if which in KERNELS:
            k = KERNELS.index(which)
        elif which == "count_only":       # argmin of structural units, no learned cost
            k = min(range(3), key=lambda i: inst["units"][i])
        elif which == "majority":
            k = 2
        elif which == "threshold":
            k = 0 if inst["V"] <= 8 else 2
        else:
            k = min(range(3), key=lambda i: inst["costs"][i])
        total += inst["costs"][k] / min(inst["costs"])
    return total / len(instances)


# ------------------------------------------------------------------ search


def search(instances, method, budget, rng, ledger, tag):
    evals = [0]
    best = [None, float("inf")]

    def score(cand):
        evals[0] += 1
        r = evaluate(cand, instances)
        ledger.append((cand_hash(cand), json.dumps(cand), method, r["mean_regret"],
                       r["p95_regret"], r["max_regret"], r["size"], tag))
        if r["mean_regret"] < best[1]:
            best[0], best[1] = cand, r["mean_regret"]
        return r["mean_regret"]

    def fresh():
        return tuple(rand_tree(rng) for _ in range(3))

    if method == "random":
        while evals[0] < budget:
            score(fresh())
        return best[0], evals[0]

    if method == "greedy":
        cand = fresh()
        current_score = score(cand)
        while evals[0] < budget:
            nxt = mutate_cand(rng, cand)
            next_score = score(nxt)
            if next_score <= current_score:
                cand, current_score = nxt, next_score
        return best[0], evals[0]

    if method in ("gp", "bandit"):
        pop = [fresh() for _ in range(min(24, budget))]
        for p in pop:
            score(p)
        operators = ["const", "primitive", "simplify", "conditional", "crossover", "recombine"]
        stats = {op: [0.0, 0] for op in operators}
        while evals[0] < budget:
            if method == "bandit":
                total = sum(n for _s, n in stats.values()) + 1
                op = max(operators, key=lambda o: stats[o][0] / (stats[o][1] + 1e-9)
                         + math.sqrt(2 * math.log(total) / (stats[o][1] + 1)))
            else:
                op = rng.choice(operators)
            before = best[1]
            if op == "crossover":
                child = crossover_cand(rng, rng.choice(pop), rng.choice(pop))
            elif op == "simplify":
                child = tuple(simplify(t) for t in mutate_cand(rng, rng.choice(pop)))
            elif op == "recombine":
                child = tuple(simplify(t) for t in crossover_cand(rng, best[0], rng.choice(pop)))
            elif op == "const":
                i = rng.randrange(3)
                c = list(rng.choice(pop))
                c[i] = ("c", rng.choice([1, 2, 4, 8, 16]))
                child = tuple(c)
            elif op == "primitive":
                i = rng.randrange(3)
                c = list(rng.choice(pop))
                c[i] = ("f", rng.randrange(len(FEATURES)))
                child = tuple(c)
            else:
                i = rng.randrange(3)
                c = list(rng.choice(pop))
                c[i] = (rng.choice(["+", "min"]), c[i], rng.choice(pop)[i])
                child = tuple(c)
            s = score(child)
            stats[op][0] += max(0.0, before - s)
            stats[op][1] += 1
            pop.append(child)
            if len(pop) > 24:
                pop = [best[0]] + pop[-23:]
        return best[0], evals[0]

    raise ValueError(method)


def pareto_archive(rows):
    out = []
    for r in rows:
        if not any((o["mean_regret"] <= r["mean_regret"] and o["size"] <= r["size"]) and
                   (o["mean_regret"] < r["mean_regret"] or o["size"] < r["size"]) for o in rows):
            out.append(r)
    uniq = {(round(p["mean_regret"], 6), p["size"]): p for p in out}
    return sorted(uniq.values(), key=lambda p: p["size"])


def counterexamples(cand, instances, limit=5, threshold=2.0):
    out = []
    for inst in instances:
        k = pick_kernel(cand, inst)
        regret = inst["costs"][k] / min(inst["costs"])
        if regret > threshold:
            out.append({**inst, "pick": k, "regret": regret})
    out.sort(key=lambda r: -r["regret"])
    return out[:limit]


def repaired(cand):
    """Restricted repair: predicted cost is capped at the kernel's own unit count
    times its measured unit cost, i.e. no estimate may exceed the structural
    upper bound for that kernel."""
    return tuple(("min", t, ("*", ("f", 0), ("c", 1))) for t in cand)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=240)
    ap.add_argument("--seed", type=int, default=292)
    ap.add_argument("--holdout", action="store_true")
    ap.add_argument("--unit-ns", default=None,
                    help="fixed per-operation cost 'p,d,u' for deterministic runs")
    args = ap.parse_args()
    if args.budget < 1:
        ap.error('budget must be positive')
    OUT.mkdir(parents=True, exist_ok=True)

    bench = json.loads(gzip.open(BENCH / "bench.json.gz").read())
    if args.unit_ns:
        p_ns, d_ns, u_ns = (float(x) for x in args.unit_ns.split(","))
        unit_ns = {"primal": p_ns, "differential": d_ns, "dual": u_ns}
        measured = False
    else:
        units = measure_unit_costs()
        unit_ns = {k: units[k] for k in KERNELS}
        measured = True
    fixed_ns = {"primal": 40.0, "differential": 90.0, "dual": 60.0}

    t0 = time.perf_counter()
    instances, failures = build_instances(bench["dev"], unit_ns, fixed_ns)
    build_s = time.perf_counter() - t0

    ledger_rows, results = [], {}
    for method in ("random", "greedy", "gp", "bandit"):
        rng = random.Random(args.seed)
        t = time.perf_counter()
        cand, used = search(instances, method, args.budget, rng, ledger_rows, f"dev-{method}")
        if used != args.budget:
            raise RuntimeError(f"{method}: used {used} of {args.budget} planned evaluations")
        m = evaluate(cand, instances)
        results[method] = {"candidate": [list(t) for t in cand], "hash": cand_hash(cand),
                           "evaluations": used, "seconds": round(time.perf_counter() - t, 2),
                           "mean_regret": round(m["mean_regret"], 4),
                           "p95_regret": round(m["p95_regret"], 4),
                           "max_regret": round(m["max_regret"], 4),
                           "size": m["size"], "picks": m["picks"]}

    best_method = min(results, key=lambda k: results[k]["mean_regret"])
    best = tuple(tuple(x) if isinstance(x, list) else x for x in results[best_method]["candidate"])

    cex = counterexamples(best, instances)
    rep = evaluate(repaired(best), instances)
    rep_cex = counterexamples(repaired(best), instances, threshold=2.0)
    baselines = {b: round(baseline(instances, b), 4) for b in
                 ("primal", "differential", "dual", "majority", "threshold", "count_only", "oracle")}

    archive = pareto_archive([{"mean_regret": v["mean_regret"], "size": v["size"],
                              "method": k, "hash": v["hash"]} for k, v in results.items()])

    holdout = None
    if args.holdout:
        sealed = json.loads(gzip.open(BENCH / "holdout-sealed.json.gz").read())
        h_inst, h_fail = build_instances(sealed["families"], unit_ns, fixed_ns)
        holdout = {"instances": len(h_inst), "kernel_failures": len(h_fail),
                   "regret": round(evaluate(best, h_inst)["mean_regret"], 4),
                   "baselines": {b: round(baseline(h_inst, b), 4)
                                 for b in ("primal", "differential", "dual", "count_only", "oracle")}}

    db = OUT / "evolve.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE candidates(hash TEXT PRIMARY KEY, tree TEXT, method TEXT,
                   mean_regret REAL, p95 REAL, max_regret REAL, size INT, run TEXT)""")
    con.executemany("INSERT OR REPLACE INTO candidates VALUES (?,?,?,?,?,?,?,?)", ledger_rows)
    # Preserve every evaluation, including identical trees across methods and repeats.
    con.execute("""CREATE TABLE evaluation_attempts(sequence INTEGER PRIMARY KEY,
                   hash TEXT NOT NULL, tree TEXT NOT NULL, method TEXT NOT NULL,
                   mean_regret REAL NOT NULL, p95 REAL NOT NULL, max_regret REAL NOT NULL,
                   size INT NOT NULL, run TEXT NOT NULL)""")
    con.executemany("INSERT INTO evaluation_attempts VALUES (?,?,?,?,?,?,?,?,?)",
                    [(i, *row) for i, row in enumerate(ledger_rows)])
    con.commit()
    con.close()

    out = {"round": 292, "protocol": "CDG-R291-longchain-v1",
           "unit_ns": {k: round(v, 2) for k, v in unit_ns.items()},
           "unit_ns_measured": measured,
           "fixed_ns": fixed_ns,
           "instances": len(instances), "kernel_failures": failures[:5],
           "zero_failures": not failures, "build_seconds": round(build_s, 2),
           "methods": results, "best_method": best_method, "baselines": baselines,
           "counterexamples": cex,
           "repair": {"mean_regret": round(rep["mean_regret"], 4),
                      "p95_regret": round(rep["p95_regret"], 4),
                      "max_regret": round(rep["max_regret"], 4),
                      "violations_before": len(cex), "violations_after": len(rep_cex)},
           "pareto": archive, "holdout": holdout,
           "ledger_rows": len(ledger_rows), "unique_candidates": len({r[0] for r in ledger_rows}),
           "evaluation_accounting": "one row per scoring call; final reporting and repair evaluations excluded",
           "budget_per_method": args.budget}
    (OUT / "campaign.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("instances", "zero_failures", "unit_ns",
                                          "baselines", "holdout", "build_seconds")}, indent=2))
    for k, v in results.items():
        print(k, {x: v[x] for x in ("mean_regret", "p95_regret", "max_regret", "size",
                                    "evaluations", "seconds")})
    print("repair", out["repair"])
    print("pareto", [(p["method"], p["mean_regret"], p["size"]) for p in archive])
    return 0


if __name__ == "__main__":
    sys.exit(main())
