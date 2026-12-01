"""R273/R290/R291: sparse dual execution, primary-context factorization, complete
archive accounting and the native FTS5 control.

Every number produced here is written to ``research/round-290/raw/*.json``.  The
histories are the frozen manifests in that same directory; the query plans are
generated from the reference token stream by a deterministic frequency-bucketed
rule and recorded with the measurements, so no result depends on a hidden draw.

Contracts kept identical across every arm in one comparison:

* source retention: the original bytes of every revision are retained;
* tokenizer: ``cdg-r251-word-lower-v1`` (``corpus251.TOKEN_RE``, lowercased);
* historical identity: ``(commit, blob sha256)`` from the frozen manifest;
* active-document semantics: the last revision of a chain is the active one;
* ranking contract: exact integer counts per historical version.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sqlite3
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-268"))
sys.path.insert(0, str(HERE.parent / "round-251"))

import algebra as A  # noqa: E402
import longchain as L  # noqa: E402
import plan as P268  # noqa: E402
import plan2 as P2  # noqa: E402
import primary as PR  # noqa: E402
import qcodec as Q  # noqa: E402
import sparse as S  # noqa: E402

TOKENIZER = "cdg-r251-word-lower-v1"
RAW = ROOT / "research" / "round-290" / "raw"

REPOS = {"tz": "/tmp/tz.git", "cpython": "/tmp/cpython.git"}
MANIFESTS = {
    "tz-64": (RAW / "manifest-tz-64.json", "tz"),
    "tz-full": (RAW / "manifest-tz-full.json", "tz"),
    "cpython-reference-64": (RAW / "manifest-cpython-reference-64.json", "cpython"),
}
BUCKETS = ("0", "1", "2-3", "4-15", "16-63", "64-255", "256+")


# ------------------------------------------------------------------ histories
def spans_of(raw, tokens):
    """Byte span of every token, derived from the original bytes."""
    text = raw.decode("utf8", "replace")
    spans = []
    for m in L.TOKEN_RE.finditer(text):
        spans.append((m.start(), m.end()))
        if len(spans) > len(tokens):
            break
    if len(spans) != len(tokens):
        raise ValueError("token/span mismatch")
    return spans


def byte_verified(reference_raw, ref_spans, child_raw, child_spans, intervals):
    """Drop any interval whose bytes are not identical in both documents."""
    keep = []
    dropped = 0
    for a, b, l in intervals:
        if a + l > len(ref_spans) or b + l > len(child_spans):
            dropped += 1
            continue
        r0, r1 = ref_spans[a][0], ref_spans[a + l - 1][1]
        c0, c1 = child_spans[b][0], child_spans[b + l - 1][1]
        if child_raw[c0:c1] == reference_raw[r0:r1]:
            keep.append((a, b, l))
        else:
            dropped += 1
    return keep, dropped


def load_histories(manifest_key, only=None, window=0):
    path, repo_key = MANIFESTS[manifest_key]
    manifest = json.loads(Path(path).read_text())
    repo = REPOS[repo_key]
    out = []
    for entry in manifest["histories"]:
        if only and entry["path"] not in only:
            continue
        chain = entry["chain"]
        if window:
            chain = chain[-window:]
        entry = dict(entry, chain=chain)
        raws = L.load_chain(repo, entry)
        tokens = [L.tokenize(r) for r in raws]
        spans = [spans_of(r, t) for r, t in zip(raws, tokens)]
        reference = tokens[0]
        ref_raw = raws[0]
        ref_spans = spans[0]
        versions = []
        dropped = 0
        for k in range(1, len(tokens)):
            ops = __import__("transport").token_opcodes(reference, tokens[k])
            iv = __import__("transport").intervals_from_windows(
                __import__("transport").edit_windows(ops), len(reference), len(tokens[k]))
            iv, drop = byte_verified(ref_raw, ref_spans, raws[k], spans[k], iv)
            dropped += drop
            versions.append({"commit": chain[k]["commit"],
                             "tokens": tokens[k],
                             "intervals": iv,
                             "n": len(tokens[k]),
                             "raw": raws[k]})
        if not versions:
            continue
        out.append({
            "name": f"{manifest['name']}:{entry['path']}",
            "path": entry["path"],
            "reference_tokens": reference,
            "ref_id": hashlib.sha256("\u0001".join(reference).encode()).hexdigest(),
            "ref_raw": ref_raw,
            "versions": versions,
            "byte_dropped_intervals": dropped,
            "first_date": entry["first_date"],
            "last_date": entry["last_date"],
        })
    return out


# ------------------------------------------------------------------ queries
def bucket_of(f):
    if f == 0:
        return "0"
    if f == 1:
        return "1"
    if f <= 3:
        return "2-3"
    if f <= 15:
        return "4-15"
    if f <= 63:
        return "16-63"
    if f <= 255:
        return "64-255"
    return "256+"


def query_plan(reference, m, per_bucket=6, seed=290):
    """Deterministic frequency-bucketed real-text query plan."""
    counts = Counter()
    for s in range(len(reference) - m + 1):
        counts[tuple(reference[s:s + m])] += 1
    buckets = {b: [] for b in BUCKETS}
    order = sorted(counts.items(),
                   key=lambda kv: hashlib.sha256(
                       f"{seed}|{m}|{kv[0]}".encode()).hexdigest())
    for q, f in order:
        b = bucket_of(f)
        if len(buckets[b]) < per_bucket:
            buckets[b].append(dict(phrase=list(q), ref_freq=f))
    # absent phrases: a real window with one token replaced, verified absent
    rng = random.Random(f"{seed}|{m}|absent")
    tries = 0
    while len(buckets["0"]) < per_bucket and tries < 500:
        tries += 1
        s = rng.randrange(0, max(1, len(reference) - m + 1))
        q = list(reference[s:s + m])
        pos = rng.randrange(0, m)
        q[pos] = "zzqabsent%02d" % (tries % 97)
        key = tuple(q)
        if counts.get(key, 0) == 0 and key not in {tuple(x["phrase"]) for x in buckets["0"]}:
            buckets["0"].append(dict(phrase=q, ref_freq=0))
    return buckets


def flat_queries(buckets):
    out = []
    for b in BUCKETS:
        for item in buckets[b]:
            out.append((tuple(item["phrase"]), b, item["ref_freq"]))
    return out


# ------------------------------------------------------------------ controls
class VersionIndex:
    """Independent exact control: occurrence counts per historical version."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = {}
        for i, t in enumerate(tokens):
            self.pos.setdefault(t, []).append(i)

    def count(self, q):
        m = len(q)
        cand = self.pos.get(q[0])
        if not cand:
            return 0
        toks = self.tokens
        n = len(toks)
        return sum(1 for i in cand
                   if i + m <= n and tuple(toks[i:i + m]) == q)


def median_ms(fn, queries, reps=5):
    """Counterbalanced repeats: alternating direction over the query list."""
    times = []
    for rep in range(reps):
        seq = queries if rep % 2 == 0 else list(reversed(queries))
        for item in seq:
            t0 = time.perf_counter()
            fn(item)
            t1 = time.perf_counter()
            times.append((t1 - t0) * 1000.0)
    return times


def qstats(times):
    if not times:
        return {"n": 0}
    s = sorted(times)
    def pct(p):
        k = min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))
        return s[k]
    return {"n": len(s), "median": statistics.median(s),
            "p95": pct(0.95), "p99": pct(0.99), "max": s[-1],
            "mean": statistics.fmean(s)}


# ------------------------------------------------------------------ R273
def stage_sparse(hists, lengths=(1, 2, 4, 8), per_bucket=6, reps=5):
    results = []
    for h in hists:
        n = len(h["reference_tokens"])
        print(f"  [r273] {h['name']} ref_tokens={n} versions={len(h['versions'])}",
              flush=True)
        for m in lengths:
            rows = [A.endpoint_row(v["intervals"], m) for v in h["versions"]]
            plan = A.DualPlan.build(rows, m, n)
            dk = S.DenseKernel.build(plan.slabs, plan.vec_ids, plan.diffs,
                                     plan.n_versions, m, n)
            sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                           plan.n_versions, m, n)
            s_stored, s_body, s_hdr, blocks = P2.bytes_of(sk, h["ref_id"], TOKENIZER)
            parsed, meta = P2.decode(s_stored, expect_tokenizer=TOKENIZER,
                                     expect_ref_id=h["ref_id"])
            dk.vec_bytes = blocks
            d_stored, d_body = P268.bytes_of(plan, h["ref_id"], TOKENIZER)
            buckets = query_plan(h["reference_tokens"], m, per_bucket=per_bucket)
            qs = flat_queries(buckets)
            idx = A.OccIndex(h["reference_tokens"], m)
            vindex = [VersionIndex(v["tokens"]) for v in h["versions"]]
            expect_cache = {}
            for q, _b, _f in qs:
                occ = idx.occ(q)
                expect_cache[q] = [A.copied_count(occ, v["intervals"], m)
                                   for v in h["versions"]]
            # destination-scan control on a subsample
            scan_checked = 0
            scan_bad = 0
            for q, _b, _f in qs[:3]:
                occ = idx.occ(q)
                scan = [A.classify(v["tokens"], q, v["intervals"], v["n"])[0]
                        for v in h["versions"]]
                scan_checked += 1
                if scan != expect_cache[q]:
                    scan_bad += 1
            times_d, times_s = [], []
            wd_sum = Counter()
            ws_sum = Counter()
            mismatches = 0
            total_matches = 0
            for rep in range(reps):
                order = qs if rep % 2 == 0 else list(reversed(qs))
                for q, _b, _f in order:
                    occ = idx.occ(q)
                    expect = expect_cache[q]
                    t0 = time.perf_counter()
                    cd, wd = dk.count(occ)
                    t1 = time.perf_counter()
                    cs, ws = parsed.count(occ)
                    t2 = time.perf_counter()
                    times_d.append((t1 - t0) * 1000.0)
                    times_s.append((t2 - t1) * 1000.0)
                    if cd != expect:
                        mismatches += 1
                    if cs != expect:
                        mismatches += 1
                    total_matches += sum(expect)
                    for k, v in wd.items():
                        wd_sum[k] += v
                    for k, v in ws.items():
                        ws_sum[k] += v
            secondary_total = sum(sum(expect_cache[q]) for q, _b, _f in qs)
            results.append({
                "history": h["name"],
                "m": m,
                "versions": len(h["versions"]),
                "reference_tokens": n,
                "intervals": sum(len(v["intervals"]) for v in h["versions"]),
                "slabs": len(plan.slabs) - 1,
                "unique_vectors": len(plan.vectors),
                "nz_total": sum(parsed.nz_counts()),
                "dense_entries_total": len(parsed.nz_pos) * plan.n_versions,
                "dense_plan_bytes": len(d_stored),
                "dense_body_bytes": d_body,
                "sparse_plan_bytes": len(s_stored),
                "sparse_body_bytes": s_body,
                "sparse_header_bytes": s_hdr,
                "sparse_block_bytes": sum(blocks),
                "queries": len(qs),
                "query_buckets": {b: len(buckets[b]) for b in BUCKETS},
                "ref_freqs": sorted({f for _q, _b, f in qs}),
                "matches": total_matches,
                "secondary_total": secondary_total,
                "mismatches": mismatches,
                "destination_scan_checked": scan_checked,
                "destination_scan_bad": scan_bad,
                "dense_ms": qstats(times_d),
                "sparse_ms": qstats(times_s),
                "dense_work_per_query": {k: v / max(1, reps * len(qs))
                                         for k, v in wd_sum.items()},
                "sparse_work_per_query": {k: v / max(1, reps * len(qs))
                                          for k, v in ws_sum.items()},
            })
            r = results[-1]
            print(f"   m={m} q={r['queries']} bytes {r['dense_plan_bytes']}->"
                  f"{r['sparse_plan_bytes']} median ms {r['dense_ms']['median']:.4f}->"
                  f"{r['sparse_ms']['median']:.4f} mism={mismatches}", flush=True)
    return results


# ------------------------------------------------------------------ R290
def stage_primary(hists, L_list=(4, 8), lengths=(1, 2, 4, 8), per_bucket=4, reps=5,
                  budget_frac=0.5):
    results = []
    for h in hists:
        print(f"  [r290] {h['name']} L={L_list}", flush=True)
        vindex = [VersionIndex(v["tokens"]) for v in h["versions"]]
        for L in L_list:
            plans = {}
            for m in lengths:
                if m > L:
                    continue
                rows = [A.endpoint_row(v["intervals"], m) for v in h["versions"]]
                plan = A.DualPlan.build(rows, m, len(h["reference_tokens"]))
                sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                               plan.n_versions, m, len(h["reference_tokens"]))
                stored, body, hdr, blocks = P2.bytes_of(sk, h["ref_id"], TOKENIZER)
                parsed, _meta = P2.decode(stored, expect_tokenizer=TOKENIZER)
                plans[m] = (parsed, len(stored))
            qs = {}
            for m in plans:
                buckets = query_plan(h["reference_tokens"], m, per_bucket=per_bucket)
                qs[m] = flat_queries(buckets)
            arms = {}
            for key in ("A", "B", "C", "D", "E"):
                t0 = time.perf_counter()
                arms[key] = PR.build_arm(key, h["versions"], list(plans), L)
                arms[key].build_seconds = time.perf_counter() - t0
            # arm F: development/evaluation split inside the same query plan
            dev, ev = {}, {}
            for m in plans:
                half = max(1, len(qs[m]) // 2)
                dev[m] = [q for q, _b, _f in qs[m]][:half]
                ev[m] = qs[m][half:] or qs[m][:half]
            fa = PR.SelectiveMaterialized()
            t0 = time.perf_counter()
            fa.build_with_selection(h["versions"], list(plans), L,
                                    [q for m in dev for q in dev[m]],
                                    max(1024, int(arms["D"].storage()["stored"] * budget_frac)),
                                    rank="frequency")
            fa.build_seconds = time.perf_counter() - t0
            fb = PR.SelectiveMaterialized()
            fb.build_with_selection(h["versions"], list(plans), L,
                                    [q for m in dev for q in dev[m]],
                                    max(1024, int(arms["D"].storage()["stored"] * budget_frac)),
                                    rank="benefit_per_byte")
            arms["F_freq"] = fa
            arms["F_benefit"] = fb
            for key, arm in arms.items():
                mism = 0
                checked = 0
                comp_bad = 0
                times = []
                for m in plans:
                    use = ev[m] if key.startswith("F") else qs[m]
                    parsed, _b = plans[m]
                    for q, _bkt, _f in use:
                        sec, _w = parsed.count(OccIndex_occ(h, m, q))
                        want = [vindex[k].count(q) for k in range(len(h["versions"]))]
                        got = arm.primary_counts(q)
                        checked += len(want)
                        for k in range(len(want)):
                            if got[k] + sec[k] != want[k]:
                                mism += 1
                                if got[k] + sec[k] > want[k]:
                                    comp_bad += 1
                            if got[k] and sec[k]:
                                comp_bad += 1
                        t0 = time.perf_counter()
                        arm.primary_counts(q)
                        times.append((time.perf_counter() - t0) * 1000.0)
                st = arm.storage()
                results.append({
                    "history": h["name"], "L": L, "arm": key,
                    "kind": arm.kind,
                    "records": arm.stats()["records"],
                    "primary_bytes": st["stored"],
                    "primary_body_bytes": st["body"],
                    "build_seconds": getattr(arm, "build_seconds", 0.0),
                    "cases_checked": checked,
                    "compositions_wrong": mism,
                    "overlap_bad": comp_bad,
                    "ms": qstats(times),
                    "selected_prefixes": arm.stats().get("selected_prefixes"),
                })
                r = results[-1]
                print(f"   L={L} {key} bytes={r['primary_bytes']} ms={r['ms']['median']:.4f} "
                      f"wrong={mism} overlap={comp_bad}", flush=True)
    return results


_OCC_CACHE = {}


def OccIndex_occ(h, m, q):
    key = (h["name"], m)
    idx = _OCC_CACHE.get(key)
    if idx is None:
        idx = A.OccIndex(h["reference_tokens"], m)
        _OCC_CACHE[key] = idx
    return idx.occ(q)


# ------------------------------------------------------------------ R291
def stage_complete(hists, lengths=(1, 2, 4, 8), per_bucket=4):
    """Feature-matched complete archive bytes against a native FTS5 control."""
    results = []
    for h in hists:
        print(f"  [r291] {h['name']}", flush=True)
        n = len(h["reference_tokens"])
        source_bytes = 0
        for v in h["versions"]:
            source_bytes += len(Q.pack(v["raw"]))
        source_bytes += len(Q.pack(h["ref_raw"]))
        catalog = json.dumps({"path": h["path"],
                              "ref_id": h["ref_id"],
                              "tokenizer": TOKENIZER,
                              "first": h["first_date"],
                              "last": h["last_date"],
                              "versions": [v["commit"] for v in h["versions"]]},
                             separators=(",", ":")).encode()
        catalog_bytes = len(Q.pack(catalog))
        dual = {}
        for m in lengths:
            rows = [A.endpoint_row(v["intervals"], m) for v in h["versions"]]
            plan = A.DualPlan.build(rows, m, n)
            sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                           plan.n_versions, m, n)
            stored, _b, _hd, _bl = P2.bytes_of(sk, h["ref_id"], TOKENIZER)
            dual[m] = len(stored)
        L = max(lengths)
        arm = PR.build_arm("B", h["versions"], list(lengths), L)
        armD = PR.build_arm("D", h["versions"], list(lengths), L)
        per_arm = {"B": arm.storage()["stored"], "D": armD.storage()["stored"]}

        # native FTS5 control over the same revisions, same tokenizer contract
        tf = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tf.close()
        con = sqlite3.connect(tf.name)
        con.execute('CREATE VIRTUAL TABLE fts USING fts5('
                    'version UNINDEXED, body, tokenize="unicode61 tokenchars \'_\'")')
        texts = []
        for k, v in enumerate(h["versions"]):
            texts.append((" ".join(v["tokens"]), k))
        texts.append((" ".join(h["reference_tokens"]), -1))
        con.executemany("INSERT INTO fts VALUES (?, ?)", [(str(k), t) for t, k in texts])
        con.commit()
        con.execute("INSERT INTO fts(fts) VALUES('optimize')")
        con.commit()
        con.close()
        fts_bytes = Path(tf.name).stat().st_size
        Path(tf.name).unlink()

        # exact counting and df-set agreement with FTS5
        con = sqlite3.connect(":memory:")
        con.execute('CREATE VIRTUAL TABLE fts USING fts5('
                    'version UNINDEXED, body, tokenize="unicode61 tokenchars \'_\'")')
        con.executemany("INSERT INTO fts VALUES (?, ?)", [(str(k), t) for t, k in texts])
        con.commit()
        agree = 0
        checked = 0
        fts_times = []
        vindexes = [VersionIndex(v["tokens"]) for v in h["versions"]]
        for m in (1, 2, 4):
            buckets = query_plan(h["reference_tokens"], m, per_bucket=2)
            for q, _b, _f in flat_queries(buckets):
                phrase = '"' + " ".join(q) + '"'
                t0 = time.perf_counter()
                rows = con.execute(
                    "SELECT version FROM fts WHERE fts MATCH ?", (phrase,)).fetchall()
                fts_times.append((time.perf_counter() - t0) * 1000.0)
                got = {int(r[0]) for r in rows}
                want = {k for k in range(len(vindexes)) if vindexes[k].count(q)}
                checked += 1
                if got == want:
                    agree += 1
        con.close()
        best = min(per_arm, key=lambda k: per_arm[k])
        results.append({
            "history": h["name"],
            "versions": len(h["versions"]),
            "reference_tokens": n,
            "source_bytes": source_bytes,
            "catalog_bytes": catalog_bytes,
            "dual_bytes": dual,
            "dual_total": sum(dual.values()),
            "primary_B": per_arm["B"],
            "primary_D": per_arm["D"],
            "primary_best_arm": best,
            "complete_dual_only": source_bytes + catalog_bytes + sum(dual.values()),
            "complete_dual_plus_B": source_bytes + catalog_bytes + sum(dual.values()) + per_arm["B"],
            "complete_dual_plus_D": source_bytes + catalog_bytes + sum(dual.values()) + per_arm["D"],
            "fts5_bytes": fts_bytes,
            "fts5_complete": source_bytes + fts_bytes,
            "fts5_checked": checked,
            "fts5_agreement": agree,
            "fts5_ms": qstats(fts_times),
        })
        print(f"   src={source_bytes} dual={sum(dual.values())} B={per_arm['B']} "
              f"D={per_arm['D']} fts5={fts_bytes} agree={agree}/{checked}", flush=True)
    return results


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stages", default="r273,r290,r291")
    ap.add_argument("--lengths", default="1,2,4,8")
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--only", default="")
    ap.add_argument("--window", type=int, default=0)
    ap.add_argument("--per-bucket", type=int, default=6)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--L", default="4,8")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    only = [x for x in args.only.split(",") if x]
    hists = load_histories(args.histories, only=only or None, window=args.window)
    print(f"histories={len(hists)} total_versions="
          f"{sum(len(h['versions']) for h in hists)}", flush=True)
    lengths = tuple(int(x) for x in args.lengths.split(","))
    out = {"histories": [{"name": h["name"], "versions": len(h["versions"]),
                          "reference_tokens": len(h["reference_tokens"]),
                          "intervals": sum(len(v["intervals"]) for v in h["versions"]),
                          "byte_dropped_intervals": h["byte_dropped_intervals"]}
                         for h in hists],
           "lengths": list(lengths), "manifest": args.histories,
           "queries_per_bucket": args.per_bucket, "reps": args.reps}
    stages = args.stages.split(",")
    if "r273" in stages:
        out["r273"] = stage_sparse(hists, lengths, args.per_bucket, args.reps)
    if "r290" in stages:
        Ls = tuple(int(x) for x in args.L.split(","))
        out["r290"] = stage_primary(hists, Ls, lengths, max(1, args.per_bucket // 2),
                                    args.reps)
    if "r291" in stages:
        out["r291"] = stage_complete(hists, lengths, max(1, args.per_bucket))
    RAW.mkdir(parents=True, exist_ok=True)
    tag = args.tag or args.histories + ("-w%d" % args.window if args.window else "")
    path = RAW / f"r290-{tag}.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print("wrote", path, path.stat().st_size, "bytes", flush=True)


if __name__ == "__main__":
    main()
