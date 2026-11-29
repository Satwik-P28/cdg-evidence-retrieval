"""R219A: the corrected benchmark -- full serving path, equal byte budgets, isolated RSS.

Corrections over R217
---------------------
1. The timer no longer stops before ranking: `stages.STAGES` covers snapshot preparation,
   parsing, lookup, decompression, filtering, source verification, historical statistics,
   BM25 scoring, top-k and the end-to-end total, with one boundary set for every arm.
2. Every arm runs under the *same* byte-bounded LRU (`cache.ByteCache`).  A zero budget
   refuses every object, so "no cross-query cache" is really empty; index arms may not
   keep unbounded side dictionaries while the source arm is capped.
3. Each arm+budget runs in its own process and reports measured peak RSS, so the cache's
   estimated payload can be compared with the process that actually held it.
4. Oracle comparison happens after the timer stops, and every arm is additionally checked
   for false negatives against source ground truth computed once, before timing.
5. The split scorer is checked against `archive.rank_from_tfs` for every instance; an arm
   with a scorer mismatch is marked, never silently reported.

Arms: source scans, R214 compact postings and positions, R218 temporal encodings (behind
the bounded reader), and the R219 positional encodings A-I.
"""
import argparse
import json
import math
import os
import random
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for sub in ("round-219", "round-218", "round-217", "round-214", "round-213", "round-212"):
    sys.path.insert(0, str(HERE.parent / sub))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import mechanisms as M  # noqa: E402
import positions as P  # noqa: E402
import scoring as SC  # noqa: E402
import stages as ST  # noqa: E402
from temporal_arm import TemporalArm  # noqa: E402

MIB = 1 << 20


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def fresh_active(ar, cutoff):
    """Active snapshot rows, read fresh so snapshot cost is measured, not memoised."""
    rows = ar.con.execute(
        "SELECT r.doc, r.seq, r.ntok FROM rev r JOIN doc d ON d.doc=r.doc "
        "WHERE r.seq = (CASE WHEN d.last_seq < ? THEN d.last_seq ELSE ? END) "
        "ORDER BY r.doc", (cutoff, cutoff)).fetchall()
    return rows


# ---------------------------------------------------------------- arms
class Arm:
    name = "arm"
    index_bytes = 0

    def prepare(self, args):
        pass

    def snapshot(self, ar, cutoff):
        return fresh_active(ar, cutoff)

    def begin(self, ar, inst):
        """Per-query reset hook (intra-query workspace, never retained across queries)."""

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        raise NotImplementedError

    def stats(self):
        return {}

    def close(self):
        pass


class SourceArm(Arm):
    def __init__(self, name, cacheable):
        self.name = name
        self.cacheable = cacheable

    def _tokens(self, ar, doc, seq, cache, timer):
        if not self.cacheable:
            return ar.tokens(doc, seq, None)
        key = ("tok", doc, seq)
        got = cache.get(key)
        if got is not None:
            if ar.timer is not None:
                ar.timer.mark("lookup")
            return got
        toks = ar.tokens(doc, seq, None)
        cache.put(key, toks, K.charge_tokens(toks, {
            "ntok": len(toks), "raw_bytes": sum(len(t) for t in toks)}))
        return toks

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        out = {}
        for doc, seq, _ntok in active:
            n = A.count_phrase(self._tokens(ar, doc, seq, cache, timer), phrase)
            if n:
                out[(doc, seq)] = n
        return out


class CompactArm(Arm):
    """R214 compact postings/positions, with decoded lists charged to the shared cache."""

    def __init__(self, name, path, kind):
        self.name = name
        self.kind = kind
        self.index = M.Index(path)
        self.index_bytes = Path(path).stat().st_size
        self.stats_ = dict(blobs=0, decoded_bytes=0, blocks=0, replay_steps=0,
                           max_replay=0, candidates=0, verified=0)

    def _postings(self, term, cache):
        key = ("post", term)
        got = cache.get(key)
        if got is not None:
            return got
        rows = self.index.postings(term)
        cache.put(key, rows, K.charge_postings(rows, {"blob_bytes": 0, "rows": len(rows)}))
        return rows

    def _positions(self, term, cache):
        key = ("pos", term)
        got = cache.get(key)
        if got is not None:
            return got
        rows = self.index.positions(term)
        cache.put(key, rows, K.charge_positions(rows, {
            "positions": sum(len(r[2]) for r in rows), "lists": len(rows)}))
        return rows

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer = timer
        ids = [self.index.term_of.get(t) for t in phrase]
        active_set = {(d, s) for d, s, _n in active}
        if any(i is None for i in ids):
            return {}
        if self.kind in ("tf", "tf+pos") and len(ids) == 1:
            return {(d, s): tf for d, s, tf in self._postings(ids[0], cache)
                    if (d, s) in active_set}
        if self.kind in ("pos", "tf+pos"):
            maps = []
            for term in ids:
                maps.append({(d, s): pos for d, s, pos in self._positions(term, cache)
                             if (d, s) in active_set})
            out = {}
            for key, positions in maps[0].items():
                if any(key not in m for m in maps[1:]):
                    continue
                others = [m[key] for m in maps[1:]]
                n = 0
                for p in positions:
                    if all((p + i + 1) in set(others[i]) for i in range(len(others))):
                        n += 1
                if n:
                    out[key] = n
            return out
        sets = [{(d, s) for d, s, _tf in self._postings(i, cache)
                 if (d, s) in active_set} for i in ids]
        cand = set(sets[0])
        for s in sets[1:]:
            cand &= s
        out = {}
        for key in cand:
            n = A.count_phrase(ar.tokens(*key, cache=None), phrase)
            if n:
                out[key] = n
        return out

    def stats(self):
        return dict(self.stats_)

    def close(self):
        self.index.close()


class PosArm(Arm):
    def __init__(self, name, path):
        self.name = name
        self.index = P.PosIndex(path)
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
        if len(ids) == 1 and self.index.tf_header:
            return self.index.tf_header_map(ids[0], keys)
        return self.index.count_phrase(ids, keys)

    def stats(self):
        return dict(self.index.stats)

    def close(self):
        self.index.close()


class TemporalArmAdapter(Arm):
    def __init__(self, name, path):
        self.name = name
        self.index = TemporalArm(path)
        self.index_bytes = Path(path).stat().st_size

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer = timer
        self.index.cache = cache
        return self.index.tf_map(phrase, active, ar, cache)

    def stats(self):
        return dict(self.index.stats)

    def close(self):
        self.index.close()


def build_arm(name, a):
    if name == "source_cold":
        return SourceArm(name, cacheable=False)
    if name == "source_lru":
        return SourceArm(name, cacheable=True)
    base = Path(a.index_dir)
    if name in ("tf_compact", "pos_compact"):
        kind = "tf" if name == "tf_compact" else "pos"
        return CompactArm(name, base / ("index-%s.sqlite" % name), kind)
    if name == "tf+pos":
        return CompactArm(name, base / "index-tf_compact.sqlite", "tf+pos")
    if name.startswith("temporal-"):
        return TemporalArmAdapter(name, Path(a.temporal_dir) /
                                  ("temporal-%s.sqlite" % name[9:]))
    if name.startswith("pos-"):
        return PosArm(name, Path(a.pos_dir) / ("pos-%s.sqlite" % name[4:]))
    if name.startswith("accel-"):
        import accel
        return accel.build(name, a)
    raise SystemExit("unknown arm %s" % name)


# ---------------------------------------------------------------- measurement
def truth_key(cutoff, phrase):
    return "%d|%s" % (cutoff, "/".join(t.decode() for t in phrase))


def truth_table(ar, frozen, path=None):
    """Source ground truth for every (cutoff, phrase), computed once per corpus.

    It is cached as key sets so a per-arm process does not repeat ~600 source scans just
    to check for false negatives; the computation itself is never inside a timed query.
    """
    if path and Path(path).exists():
        raw = json.loads(Path(path).read_text())
        return {tuple((int(k.split("|")[0]), tuple(t.encode() for t in k.split("|")[1].split("/")))):
                {(d, s) for d, s in v} for k, v in raw.items()}, 0.0
    truth, t0 = {}, time.perf_counter()
    cache = {}
    for inst in frozen["instances"]:
        active = fresh_active(ar, inst["cutoff"])
        for phrase in A.parse_query(inst["query"]):
            key = (inst["cutoff"], phrase)
            if key not in truth:
                truth[key] = ar.tf_map(phrase, active, inst["cutoff"], cache)
    elapsed = time.perf_counter() - t0
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(
            {truth_key(c, p): sorted(list(k) for k in v) for (c, p), v in truth.items()}))
    return truth, elapsed


def measure(arm, ar, frozen, oracle, truth, passes, budget, seed=219):
    rows, false_neg, parity_bad = [], 0, 0
    decoded, index_bytes, blocks, replay, cands, verified = [], [], [], [], [], []
    cache = K.ByteCache(budget)
    for p in range(passes):
        order = list(frozen["instances"])
        random.Random(seed + p).shuffle(order)
        for inst in order:
            ar.stats.clear()
            ar.timer = None
            inner = getattr(arm, "index", None)
            st = getattr(inner, "stats", None)
            if isinstance(st, dict):
                for k in st:
                    st[k] = 0
            timer = ST.Timer()
            ar.timer = timer
            arm.begin(ar, inst)
            active = arm.snapshot(ar, inst["cutoff"])
            timer.mark("snapshot")
            phrases = A.parse_query(inst["query"])
            timer.mark("parse")
            tfs = [arm.lookup(ph, active, inst["cutoff"], cache, timer, ar)
                   for ph in phrases]
            n, avgdl, dl = SC.population(active)
            timer.mark("stats")
            weights = SC.weights(n, [len(t) for t in tfs])
            timer.mark("stats")
            keys = SC.keys_for(inst["query"]["op"], tfs)
            timer.mark("filter")
            hits = SC.score(keys, tfs, weights, dl, avgdl)
            timer.mark("score")
            ranked = SC.topk(hits)
            timer.mark("topk")
            us = timer.finish()
            if [list(h) for h in ranked] != oracle[inst["instance"]]:
                parity_bad += 1
            if not SC.parity_check(active, inst["query"], tfs):
                parity_bad += 1
            for phrase, tf in zip(phrases, tfs):
                if set(truth[(inst["cutoff"], phrase)]) - set(tf):
                    false_neg += 1
            st = arm.stats()
            decoded.append(ar.stats["decoded_bytes"] + st.get("decoded_bytes", 0))
            index_bytes.append(st.get("index_bytes", 0))
            blocks.append(st.get("blocks", 0))
            replay.append(st.get("max_replay", 0))
            cands.append(st.get("candidates", 0) + st.get("candidates", 0))
            verified.append(st.get("verified", 0) + st.get("verified", 0))
            rows.append(dict(us, instance=inst["instance"], family=inst["family"],
                             repeat=inst["repeat"], pass_=p))
    first = [r for r in rows if r["pass_"] == 0]
    fam = {}
    for f in sorted({r["family"] for r in first}):
        fam[f] = {k: v for k, v in ST.quant(
            [r["total"] for r in first if r["family"] == f]).items()}
    return dict(name=arm.name, cache_bytes=budget, passes=passes,
                latency=ST.quant([r["total"] for r in first]),
                latency_later=ST.quant([r["total"] for r in rows if r["pass_"] > 0]),
                stages=ST.summarize(first), by_family=fam,
                parity_mismatches=parity_bad, false_negatives=false_neg,
                decoded_median=statistics.median(decoded) if decoded else 0,
                index_bytes_median=statistics.median(index_bytes) if index_bytes else 0,
                blocks_median=statistics.median(blocks) if blocks else 0,
                max_replay=max(replay) if replay else 0,
                candidates_median=statistics.median(cands) if cands else 0,
                verified_median=statistics.median(verified) if verified else 0,
                cache=cache.stats(), samples=len(first),
                rss_start_mb=None, rss_end_mb=None)


def run_one(a):
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: i["hits"]
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    ar = A.open_archive(a.source)
    truth, truth_s = truth_table(ar, frozen, a.truth_path)
    if a.truth_out:
        Path(a.truth_out).write_text(json.dumps(
            {truth_key(c, p): len(v) for (c, p), v in truth.items()}, indent=0))
    budget = None if a.cache_mib == "inf" else int(a.cache_mib) * MIB
    arm = build_arm(a.arm, a)
    start = rss_mb()
    got = measure(arm, ar, frozen, oracle, truth, a.passes, budget)
    got["rss_start_mb"] = start
    got["rss_end_mb"] = rss_mb()
    got["index_bytes"] = arm.index_bytes
    got["complete_bytes"] = Path(a.source).stat().st_size + arm.index_bytes
    got["source_bytes"] = Path(a.source).stat().st_size
    got["premium_pct"] = 100.0 * arm.index_bytes / got["source_bytes"]
    got["workload_sha256"] = frozen["frozen_sha256"]
    got["corpus"] = frozen["corpus"]
    got["latency_basis"] = "perf_counter, warm OS cache, isolated process, shuffled order"
    got["truth_setup_s"] = truth_s
    arm.close()
    ar.con.close()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print("ARM", got["name"], got["cache_bytes"], got["latency"]["median_us"],
          got["latency"]["p95_us"], got["parity_mismatches"], got["false_negatives"],
          flush=True)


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
                cmd = [sys.executable, str(HERE / "bench.py"), "--arm", arm,
                       "--cache-mib", budget, "--source", a.source,
                       "--queries", a.queries, "--oracle", a.oracle,
                       "--index-dir", a.index_dir, "--pos-dir", a.pos_dir,
                       "--temporal-dir", a.temporal_dir,
                       "--truth-path", a.truth_path,
                       "--passes", str(a.passes), "--out", str(part)]
                subprocess.run(cmd, check=True)
            got = json.loads(part.read_text())
            report["arms"][name] = got
            report["corpus"] = got["corpus"]
            print("PART", name, round(got["latency"]["median_us"], 1),
                  round(got["latency"]["p95_us"], 1), flush=True)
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
    ap.add_argument("--pos-dir", default="experiments/round-219/out-ap")
    ap.add_argument("--arm", default=None)
    ap.add_argument("--cache-mib", default="0")
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--out", default="experiments/round-219/out-ap/bench-one.json")
    ap.add_argument("--truth-out", default=None)
    ap.add_argument("--truth-path", default=None,
                    help="cache of source ground truth shared by every arm process")
    ap.add_argument("--driver", action="store_true")
    ap.add_argument("--arms", default="source_cold,source_lru,tf_compact,pos_compact,tf+pos")
    ap.add_argument("--budgets", default="0,1,4,16,64,inf")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.arm:
        run_one(a)
    elif a.driver:
        driver(a)
    else:
        raise SystemExit("pass --arm or --driver")


if __name__ == "__main__":
    main()
