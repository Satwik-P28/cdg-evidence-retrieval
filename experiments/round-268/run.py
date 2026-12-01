"""Campaign runner for the R270-R272 stages and the R271 regime table."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-251"))

import corpus251 as CL  # noqa: E402
import pipeline as P  # noqa: E402
import regimes as R  # noqa: E402

RAW = HERE.parent.parent / "research" / "round-268" / "raw"


def build_corpus(revisions, limit):
    t0 = time.time()
    corpus = CL.load_ap("corpora/ap/ap.db", revisions)
    load_s = time.time() - t0
    t0 = time.time()
    fams = P.build_families(corpus, limit=limit)
    align_s = time.time() - t0
    # independent byte check of every copied interval
    checked = 0
    bad = []
    for fam in fams:
        ref = fam["ref"]
        rspans = corpus.spans(ref)
        for v in fam["versions"]:
            cspans = corpus.spans(v["cid"])
            for a, b, l in v["intervals"]:
                if l <= 0 or a + l > len(rspans) or b + l > len(cspans):
                    bad.append((fam["article"], v["cid"], a, b, l))
                    continue
                pb = corpus.raw[ref][rspans[a][0]:rspans[a + l - 1][1]]
                cb = corpus.raw[v["cid"]][cspans[b][0]:cspans[b + l - 1][1]]
                if pb != cb:
                    bad.append((fam["article"], v["cid"], a, b, l))
                checked += 1
    meta = {
        "corpus": "AP split_sentences, 1000 revisions",
        "revisions": revisions,
        "families": len(fams),
        "versions": sum(len(f["versions"]) for f in fams),
        "intervals": sum(len(v["intervals"]) for f in fams for v in f["versions"]),
        "intervals_byte_verified": checked,
        "interval_byte_failures": bad[:10],
        "load_seconds": load_s,
        "align_seconds": align_s,
        "reference_tokens": sum(len(f["ref_tokens"]) for f in fams),
    }
    return corpus, fams, meta


def quantile(xs, q):
    if not xs:
        return 0.0
    if len(xs) == 1:
        return xs[0]
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[k]


def bucket(f):
    if f == 0:
        return "absent"
    if f == 1:
        return "f=1"
    if f <= 4:
        return "f=2-4"
    if f <= 16:
        return "f=5-16"
    return "f>16"


def stage_r270(fams, lengths, per_class):
    out = {"round": 270, "lengths": list(lengths), "per_class": per_class, "m": {}}
    for m in lengths:
        t0 = time.time()
        queries = checks = 0
        failures = []
        ms = {"primal": [], "differential": [], "dual": [], "halo": []}
        by_bucket = {}
        disp = []
        meas_tot = {"versions": 0, "intervals": 0, "literal_tokens": 0,
                    "halo_tokens": 0, "reference_tokens": 0, "K_row": 0,
                    "K_delta": 0, "K_dual": 0, "slabs": 0, "unique_vectors": 0}
        stored = body = 0
        for fam in fams:
            bnd = P.bundle(fam, m)
            phrases = P.phrase_pool(fam, m, per_class)
            res = P.verify_family(fam, m, phrases, bnd)
            meas = P.measures(fam, m)
            stored += len(bnd["stored"])
            body += bnd["body"]
            queries += res["queries"]
            checks += res["checks"]
            failures.extend(res["failures"])
            for k in ms:
                ms[k].extend(res["kernel_ms"][k])
            for k in meas_tot:
                meas_tot[k] += meas[k]
            for i, f in enumerate(res["occ"]):
                row = {"freq": f,
                       "ms": {k: res["kernel_ms"][k][i] for k in ("primal", "differential", "dual")},
                       "visited": res["visited"][i], "touched": res["touched"][i]}
                by_bucket.setdefault(bucket(f), []).append(row)
            rows = P.dispatch(res, meas, m)["rows"]
            for r in rows:
                r["freq"] = None
            disp.extend(rows)
        chosen = [r["ms"][r["pick"]] for r in disp]
        oracle = [min(r["ms"].values()) for r in disp]
        ratios = [c / o for c, o in zip(chosen, oracle) if o > 0]
        buckets = {}
        for name, rows in sorted(by_bucket.items()):
            ratios_b = []
            for r in rows:
                best = min(r["ms"].values())
                pick = min(r["ms"], key=lambda k: r["ms"][k])
                if best > 0:
                    ratios_b.append(r["ms"][pick] / best)
            buckets[name] = {
                "queries": len(rows),
                "median_ms": {k: statistics.median([r["ms"][k] for r in rows])
                              for k in ("primal", "differential", "dual")},
                "median_occurrences": statistics.median([r["freq"] for r in rows]),
                "median_visited": statistics.median([r["visited"] for r in rows]),
                "oracle_regret": statistics.median(ratios_b) if ratios_b else 0.0,
            }
        out["m"][str(m)] = {
            "queries": queries,
            "checks": checks,
            "failures": failures[:20],
            "failure_count": len(failures),
            "seconds": time.time() - t0,
            "stored_plan_bytes": stored,
            "plan_body_bytes": body,
            "measures": meas_tot,
            "median_kernel_ms": {k: statistics.median(v) if v else 0.0
                                 for k, v in ms.items()},
            "selector": {
                "queries": len(disp),
                "picks": {k: sum(1 for r in disp if r["pick"] == k)
                          for k in ("primal", "differential", "dual")},
                "oracle_counts": {k: sum(1 for r in disp
                                         if min(r["ms"], key=lambda x: r["ms"][x]) == k)
                                  for k in ("primal", "differential", "dual")},
                "chosen_median_ms": statistics.median(chosen) if chosen else 0.0,
                "oracle_median_ms": statistics.median(oracle) if oracle else 0.0,
                "regret_median": statistics.median(ratios) if ratios else 0.0,
                "regret_p95": quantile(ratios, 0.95),
                "regret_max": max(ratios) if ratios else 0.0,
            },
            "by_frequency": buckets,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stages", default="r270,r271")
    ap.add_argument("--revisions", type=int, default=1000)
    ap.add_argument("--families", type=int, default=0)
    ap.add_argument("--lengths", default="1,2,4")
    ap.add_argument("--per-class", type=int, default=3)
    args = ap.parse_args()
    lengths = tuple(int(x) for x in args.lengths.split(",") if x)
    stages = set(args.stages.split(","))
    RAW.mkdir(parents=True, exist_ok=True)

    corpus, fams, meta = build_corpus(args.revisions, args.families or None)
    print(json.dumps({k: meta[k] for k in ("families", "versions", "intervals",
                                           "intervals_byte_verified", "load_seconds",
                                           "align_seconds")}), flush=True)
    if meta["interval_byte_failures"]:
        print("INTERVAL BYTE FAILURES", meta["interval_byte_failures"], flush=True)

    if "r270" in stages:
        out = stage_r270(fams, lengths, args.per_class)
        out["corpus"] = meta
        (RAW / "r270-kernels.json").write_text(json.dumps(out, indent=2) + "\n")
        for m in lengths:
            s = out["m"][str(m)]
            print(f"m={m} q={s['queries']} checks={s['checks']} "
                  f"fail={s['failure_count']} med_ms={s['median_kernel_ms']} "
                  f"regret={s['selector']['regret_median']:.3f}", flush=True)

    if "r271" in stages:
        t0 = time.time()
        reg = R.main()
        reg["seconds"] = time.time() - t0
        (RAW / "r271-regimes.json").write_text(json.dumps(reg, indent=2) + "\n")
        for c in reg["cases"]:
            m1 = c["m1"]
            print(f'{c["case"]:>22} F={m1["intervals"]:>3} S={m1["slabs"]:>3} '
                  f'U={m1["unique_vectors"]:>3} Krow={m1["K_row"]:>5} '
                  f'Kdelta={m1["K_delta"]:>5} Kdual={m1["K_dual"]:>5} '
                  f'bytes={m1["stored_bytes"]:>5} '
                  f'ms={m1["median_ms"]["primal"]:.3f}/{m1["median_ms"]["differential"]:.3f}/'
                  f'{m1["median_ms"]["dual"]:.3f}', flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
