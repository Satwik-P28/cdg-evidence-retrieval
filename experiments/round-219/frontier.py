"""R221: selective positional coverage under physically measured storage caps.

The controller is R217's: a cap is a fraction of the measured source archive, a
configuration is built, `VACUUM`ed, closed and measured with `os.stat`, and a
configuration whose measured file exceeds the cap is reported as infeasible rather than
quietly reported at a larger premium.

What is selected: terms whose exact position lists are stored (the per-term checkpointed
chain of arm J).  A phrase is answered from positions only when every one of its terms is
covered; otherwise the query falls back to a source scan.  Partial coverage therefore
never produces a count or a ranking.

Policies, all fitted on a *training* half of the frozen queries and evaluated on the other
half:
  df              rarest terms first (a fixed frequency rule)
  stability       terms whose position lists change least first
  greedy-benefit  greedy marginal measured latency saved per measured byte
  greedy-verify   greedy marginal source verifications avoided per measured byte
  local-swap      greedy-benefit followed by improving one-for-one swaps
  exact           exhaustive search over the terms that occur in the small training
                  phrases, on tractable instances only

The frontier is reported per cap as: estimated bytes, measured bytes, feasibility,
coverage of evaluation phrases, end-to-end median/P95 with source fallback, and the
complete archive (source + index) in both separate and integrated layouts.
"""
import argparse
import hashlib
import itertools
import json
import random
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-217"))
sys.path.insert(0, str(HERE.parent / "round-214"))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import accel  # noqa: E402
import bench  # noqa: E402
import cache as K  # noqa: E402
import positions as P  # noqa: E402

CAPS = (0.05, 0.10, 0.20, 0.40, 0.60, 1.00)


def split_instances(frozen, fraction=0.5):
    train, evaluation = [], []
    for inst in frozen["instances"]:
        h = int(hashlib.sha256(inst["qid"].encode()).hexdigest(), 16) % 2
        (train if h == 0 else evaluation).append(inst)
    return train, evaluation


def term_catalog(jpath, corpus):
    """Per-term measured record bytes, df and churn (how often its list changes)."""
    con = sqlite3.connect("file:%s?mode=ro" % Path(jpath).resolve(), uri=True)
    sizes = dict(con.execute("SELECT term, LENGTH(data) FROM chain"))
    tokens = {term: bytes(token) for term, token in con.execute("SELECT term,token FROM dict")}
    df = dict(con.execute("SELECT term, df FROM dict"))
    con.close()
    docs = A.load_corpus(corpus)
    _ids, by_rev, _tok, _tof = P.oracle_positions(docs)
    changes = defaultdict(int)
    seen = defaultdict(int)
    last = {}
    for key in sorted(by_rev):
        for term, positions in by_rev[key].items():
            prev = last.get((key[0], term))
            seen[term] += 1
            if prev is not None and prev != positions:
                changes[term] += 1
            last[(key[0], term)] = positions
    churn = {t: changes[t] / max(1, seen[t]) for t in seen}
    return {t: dict(bytes=sizes.get(t, 0) + len(tokens[t]) + 40, df=df.get(t, 0),
                    token=tokens[t], churn=churn.get(t, 1.0), term=t)
            for t in tokens}


def phrase_terms(phrase, term_of):
    return [term_of.get(t) for t in phrase]


def measure_costs(ar, pos, instances, oracle, truth):
    """Measured per-(cutoff, phrase) source cost and positional cost on training data."""
    costs = {}
    for inst in instances:
        active = bench.fresh_active(ar, inst["cutoff"])
        keys = {(d, s) for d, s, _n in active}
        for phrase in A.parse_query(inst["query"]):
            if (inst["cutoff"], phrase) in costs:
                continue
            t0 = time.perf_counter()
            ar.tf_map(phrase, active, inst["cutoff"], {})
            source_us = (time.perf_counter() - t0) * 1e6
            ids = phrase_terms(phrase, pos.term_of)
            pos_us = None
            if all(i is not None for i in ids):
                t0 = time.perf_counter()
                pos.count_phrase(ids, keys)
                pos_us = (time.perf_counter() - t0) * 1e6
            costs[(inst["cutoff"], phrase)] = dict(
                source_us=source_us, pos_us=pos_us,
                candidates=len(truth.get((inst["cutoff"], phrase), ())))
    return costs


def coverage(phrase_ids, chosen):
    return all(t in chosen for t in phrase_ids)


def benefit(chosen, phrases, mode="latency"):
    total = 0.0
    for phrase, info in phrases.items():
        if not coverage(phrase, chosen):
            continue
        if mode == "latency":
            total += max(0.0, info["source_us"] - (info["pos_us"] or info["source_us"]))
        else:
            total += info["candidates"]
    return total


def choose_terms(policy, catalog, phrases, cap_bytes, seed=221):
    terms = sorted(catalog)
    chosen, used = set(), 0
    if policy == "df":
        order = sorted(terms, key=lambda t: (catalog[t]["df"], catalog[t]["bytes"], t))
        for t in order:
            cost = catalog[t]["bytes"]
            if used + cost > cap_bytes:
                continue
            chosen.add(t)
            used += cost
        return chosen, used
    if policy == "stability":
        order = sorted(terms, key=lambda t: (catalog[t]["churn"], catalog[t]["bytes"], t))
        for t in order:
            cost = catalog[t]["bytes"]
            if used + cost > cap_bytes:
                continue
            chosen.add(t)
            used += cost
        return chosen, used
    mode = "verify" if policy == "greedy-verify" else "latency"
    return greedy(set(), 0, set(terms), catalog, phrases, cap_bytes, mode, policy)


def phrase_index(phrases):
    """term -> phrases containing it, so a marginal gain is cheap to evaluate."""
    out = defaultdict(list)
    for ids in phrases:
        for t in ids:
            out[t].append(ids)
    return out


def phrase_value(ids, phrases, mode):
    info = phrases[ids]
    if mode == "latency":
        return max(0.0, info["source_us"] - (info["pos_us"] or info["source_us"]))
    return float(info["candidates"])


def marginal(chosen, t, phrases, term_phrases, mode):
    """Credit for t: an equal share of the value of each phrase it helps complete.

    A phrase is only answered from positions once *every* term is selected, so counting
    whole-phrase value at the first term would stop greedy immediately (no phrase has one
    term).  Sharing the value across the outstanding terms makes the marginal additive and
    keeps the byte ratio honest.
    """
    total = 0.0
    for ids in term_phrases.get(t, ()):
        if t not in ids:
            continue
        missing = sum(1 for u in ids if u not in chosen and u != t)
        total += phrase_value(ids, phrases, mode) / (missing + 1)
    return total


def greedy(chosen, used, remaining, catalog, phrases, cap_bytes, mode, policy):
    term_phrases = phrase_index(phrases)
    while True:
        best, best_ratio, best_cost, best_gain = None, 0.0, 0, 0.0
        for t in remaining:
            cost = catalog[t]["bytes"]
            if not cost or used + cost > cap_bytes:
                continue
            gain = marginal(chosen, t, phrases, term_phrases, mode)
            if gain / cost > best_ratio:
                best, best_ratio, best_cost, best_gain = t, gain / cost, cost, gain
        if best is None:
            break
        chosen.add(best)
        remaining.discard(best)
        used += best_cost
    if policy == "local-swap":
        # bounded number of one-for-one trials; every accepted swap must improve value
        trials = 0
        current = benefit(chosen, phrases, mode)
        for out in sorted(chosen):
            for inc in sorted(remaining, key=lambda t: -catalog[t]["df"]):
                trials += 1
                if trials > 300:
                    return chosen, used
                if used - catalog[out]["bytes"] + catalog[inc]["bytes"] > cap_bytes:
                    continue
                trial = (chosen - {out}) | {inc}
                value = benefit(trial, phrases, mode)
                if value > current + 1e-9:
                    chosen, used, current = trial, used - catalog[out]["bytes"] + catalog[inc]["bytes"], value
                    remaining = set(catalog) - chosen
                    break
    return chosen, used


def exact_terms(catalog, phrases, cap_bytes, limit_terms=14):
    """Exhaustive search over the terms used by the training phrases."""
    """Exhaustive search over the terms used by training phrases, if tractable."""
    used = sorted({t for phrase in phrases for t in phrase})
    if len(used) > limit_terms:
        terms = sorted(used, key=lambda t: (catalog[t]["df"], t))[:limit_terms]
        exact = False
    else:
        terms, exact = used, True
    best, best_value = set(), 0.0
    for r in range(len(terms) + 1):
        for combo in itertools.combinations(terms, r):
            cost = sum(catalog[t]["bytes"] for t in combo)
            if cost > cap_bytes:
                continue
            value = benefit(set(combo), phrases, "latency")
            if value > best_value:
                best, best_value = set(combo), value
    return best, sum(catalog[t]["bytes"] for t in best), exact


def integrate(source_path, index_path, out_path, arm_key="index_arm"):
    """Copy the source archive and attach the index tables to one file."""
    shutil.copyfile(source_path, out_path)
    dst = sqlite3.connect(out_path)
    src = sqlite3.connect("file:%s?mode=ro" % Path(index_path).resolve(), uri=True)
    src_meta = dict(src.execute("SELECT k,v FROM meta"))
    for table in ("dict", "docs", "chain", "tfvec", "postings", "ckpt", "xform", "exc"):
        row = src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                          (table,)).fetchone()
        if row is None:
            continue
        dst.execute(row[0])
        cols = [r[1] for r in src.execute('PRAGMA table_info("%s")' % table)]
        rows = src.execute('SELECT * FROM "%s"' % table).fetchall()
        if rows:
            dst.executemany('INSERT INTO "%s" VALUES (%s)'
                            % (table, ",".join("?" * len(cols))), rows)
    for key, value in src_meta.items():
        if key == "arm":
            dst.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",
                        (arm_key, value))
        else:
            dst.execute("INSERT OR IGNORE INTO meta VALUES (?,?)", (key, value))
    dst.commit()
    A.finalize(dst)
    src.close()
    return dict(path=str(out_path), bytes=Path(out_path).stat().st_size)


def evaluate(index_path, a, frozen, oracle, truth, instances, cache_bytes=4 << 20):
    arm = accel.SelectiveArm(index_path)
    covered = sum(1 for inst in instances
                  if all(all(t in arm.index.term_of for t in phrase)
                         for phrase in A.parse_query(inst["query"])))
    ar = A.open_archive(a.source)
    subset = dict(frozen, instances=instances)
    got = bench.measure(arm, ar, subset, oracle, truth, 1, cache_bytes)
    arm.close()
    ar.con.close()
    got["coverage_rate"] = covered / len(instances) if instances else 0.0
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="experiments/round-213/out-ap/arm-A.sqlite")
    ap.add_argument("--queries", default="experiments/round-217/frozen/workload-ap.json")
    ap.add_argument("--oracle",
                    default="experiments/round-217/frozen/oracle-workload-ap.json")
    ap.add_argument("--corpus", default="experiments/round-207/corpora/ap.sqlite")
    ap.add_argument("--j", default="experiments/round-219/out-ap/pos-J8.sqlite")
    ap.add_argument("--out", default="experiments/round-219/out-ap/frontier.json")
    ap.add_argument("--train-instances", type=int, default=140)
    ap.add_argument("--eval-instances", type=int, default=140)
    a = ap.parse_args()
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: i["hits"]
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    ar = A.open_archive(a.source)
    truth, _s = bench.truth_table(ar, frozen, "experiments/round-219/out-ap/truth-ap.json")
    pos = P.PosIndex(a.j)
    train, evaluation = split_instances(frozen)
    rng = random.Random(221)
    train = train[:a.train_instances]
    evaluation = evaluation[:a.eval_instances]
    catalog = term_catalog(a.j, a.corpus)
    costs = measure_costs(ar, pos, train, oracle, truth)
    phrase_map = {}
    for (_cutoff, phrase), info in costs.items():
        ids = tuple(pos.term_of.get(t) for t in phrase)
        if all(t is not None for t in ids):
            phrase_map[ids] = info

    source_bytes = Path(a.source).stat().st_size
    pos_compact = Path("experiments/round-214/out-ap/index-pos_compact.sqlite").stat().st_size
    caps = sorted({int(frac * source_bytes) for frac in CAPS} | {pos_compact})
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=frozen["corpus"], source_bytes=source_bytes,
                  pos_compact_bytes=pos_compact, caps=caps,
                  train_instances=len(train), eval_instances=len(evaluation),
                  phrases_in_training=len(phrase_map), policies={}, frontier=[],
                  note=("admission is judged on measured os.stat bytes after VACUUM; a "
                        "configuration over its cap is infeasible, not re-labelled"))
    work = out.parent / "frontier-work"
    work.mkdir(parents=True, exist_ok=True)
    for cap in caps:
        row = dict(cap_bytes=cap, cap_fraction=cap / source_bytes, policies={})
        for policy in ("df", "stability", "greedy-benefit", "greedy-verify",
                       "local-swap", "exact"):
            if policy == "exact":
                chosen, estimate, exact = exact_terms(catalog, phrase_map,
                                                      int(cap * 0.8))
            else:
                chosen, estimate = choose_terms(policy, catalog, phrase_map,
                                                int(cap * 0.8))
                exact = None
            path = work / ("%s-%d.sqlite" % (policy, cap))
            build = accel.build_selective(a.corpus, path, chosen)
            measured = path.stat().st_size
            feasible = measured <= cap
            attempt = 0
            while not feasible and chosen and attempt < 4:
                # drop the most expensive selected term and rebuild; every attempt is kept
                drop = max(chosen, key=lambda t: catalog[t]["bytes"])
                chosen = chosen - {drop}
                build = accel.build_selective(a.corpus, path, chosen)
                measured = path.stat().st_size
                feasible = measured <= cap
                attempt += 1
            entry = dict(estimate_bytes=estimate, measured_bytes=measured,
                         feasible=feasible, terms=len(chosen),
                         attempts=attempt, exact=exact)
            if feasible and evaluation:
                got = evaluate(path, a, frozen, oracle, truth, evaluation)
                entry.update(median_us=got["latency"]["median_us"],
                             p95_us=got["latency"]["p95_us"],
                             p99_us=got["latency"]["p99_us"],
                             coverage_rate=got["coverage_rate"],
                             parity_mismatches=got["parity_mismatches"],
                             false_negatives=got["false_negatives"],
                             verified_median=got["verified_median"],
                             decoded_median=got["decoded_median"])
            entry["separate_complete"] = source_bytes + measured
            integ = integrate(a.source, path, work / ("integrated-%s-%d.sqlite"
                                                      % (policy, cap)))
            entry["integrated_complete"] = integ["bytes"]
            entry["integrated_saving"] = entry["separate_complete"] - integ["bytes"]
            # the integrated file must be queryable by both readers
            ia = A.open_archive(integ["path"])
            ip = P.PosIndex(integ["path"], arm_key="index_arm")
            keys = {(d, s) for d, s, _n in ia.active(0)}
            term = next(iter(ip.token_of))
            ok = ip.positions(term, keys) == pos.positions(term, keys)
            ia.con.close()
            ip.close()
            entry["integrated_query_ok"] = ok
            row["policies"][policy] = entry
            print(cap, policy, measured, feasible, round(entry.get("median_us", -1), 1),
                  entry.get("coverage_rate"), flush=True)
        report["frontier"].append(row)
        report["policies"][cap] = row["policies"]
    (out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    ar.con.close()
    pos.close()
    print("WROTE", out)


if __name__ == "__main__":
    main()
