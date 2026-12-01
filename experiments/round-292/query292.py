"""R292: exact integrated query execution over the archive, and matched timing.

The path under measurement is the one a reader actually runs:

    query text -> tokenizer -> token ids -> reference occurrences
               -> sparse secondary counts -> primary prefix counts
               -> exact frequency vector -> historical selection
               -> ranking statistics -> deterministic results

``counts`` is exact for every phrase length: lengths with a stored dual plan use
``secondary + primary`` and are checked against an independent oracle; longer
phrases use the exact source-scan fallback and are checked the same way.  Nothing
is approximated.

Workload classes are kept separate, because they have different costs: one
historical cutoff, a batch of historical versions, several queries over the same
history, and a complete historical corpus search (all versions ranked).  Batch
sizes 1, 4, 16, 32 and 64 are timed over the *same* query list, and every timing
runs five paired, counterbalanced repetitions.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "round-290", HERE.parent / "round-268",
           HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import baseline292 as B  # noqa: E402
import common292 as C  # noqa: E402
import archive292 as AR  # noqa: E402

ARMS = ("G", "E", "GD", "D")


# ------------------------------------------------------------------ domains
def domains(V):
    return {
        "single_cutoff": list(range(V)),
        "batch_versions": [v for v in (0, 15, 31, 47, V - 1) if v < V],
        "complete_corpus": list(range(V)),
    }


def query_texts(hist, lengths, per_bucket):
    """The same frozen query list for every representation, as query *strings*."""
    seen = set()
    out = []
    for m in lengths:
        for item in C.query_set(hist, m, per_bucket=per_bucket):
            text = " ".join(item["phrase"])
            if text in seen:
                continue
            seen.add(text)
            out.append({"text": text, "m": m, "label": item["label"]})
    return out


# ------------------------------------------------------------------ storage
def storage(hist, lengths, L, arms=ARMS):
    docs = [v["tokens"] for v in hist["versions"]]
    oracle = C.Oracle(docs)
    base = AR.build(hist, lengths, L, "G")
    payloads = base["primary_payloads"]
    reference = hist["reference_tokens"]
    # a fallback phrase longer than any stored plan, exact by source scan
    long_m = max(lengths) + 8
    long_queries = [q["phrase"] for q in C.query_set(hist, long_m, per_bucket=1)][:3]

    rows = []
    for arm in arms:
        res = AR.build(hist, lengths, L, arm, payloads[arm],
                       base_sections=base["sections"])
        arc = AR.Archive.open(res["blob"])
        wrong = checked = 0
        for m in lengths:
            for item in C.query_set(hist, m, per_bucket=2):
                want = oracle.counts(item["phrase"])
                got = arc.counts(item["phrase"])
                checked += 1
                if got != want:
                    wrong += 1
        fb_wrong = fb_checked = 0
        for phrase in long_queries:
            want = oracle.counts(phrase)
            got = arc.counts(phrase)
            fb_checked += 1
            fb_wrong += int(got != want)
        rows.append({
            "arm": arm,
            "total_bytes": res["total_bytes"],
            "primary_bytes": res["section_bytes"]["primary"],
            "sections": res["section_bytes"],
            "open_seconds": arc.open_seconds,
            "open_rss_mb": arc.open_rss_mb,
            "primary_decode_seconds": _decode_seconds(arc),
            "checked": checked,
            "exact_wrong": wrong,
            "fallback_checked": fb_checked,
            "fallback_wrong": fb_wrong,
            "dictionary_tokens": arc.header["dictionary_tokens"],
            "reconstruction": arc.reconstruct_reference_index(),
        })
        print("   %-2s total=%d primary=%d wrong=%d/%d fb=%d/%d open=%.3fs"
              % (arm, res["total_bytes"], res["section_bytes"]["primary"],
                 wrong, checked, fb_wrong, fb_checked, arc.open_seconds),
              flush=True)
    source_bytes = sum(len(v["raw"]) for v in hist["versions"]) + len(hist["ref_raw"])
    return {
        "history": hist["name"],
        "versions": len(docs),
        "reference_tokens": len(reference),
        "source_raw_bytes": source_bytes,
        "arms": rows,
        "base_sections": {k: len(v) for k, v in base["sections"].items()},
        "build_seconds": base["build"],
        "long_m": long_m,
        "long_queries": [" ".join(q) for q in long_queries],
    }


def _decode_seconds(arc):
    t0 = time.perf_counter()
    arc.primary()
    t1 = time.perf_counter()
    if arc.lengths:
        arc.secondary(arc.lengths[0])
    return {"primary": t1 - t0, "dual": time.perf_counter() - t1}


# ------------------------------------------------------------------ timing
def measure_archive(arc, queries, reps=5):
    keys = ("total", "parse", "ref", "secondary", "primary", "combine")
    samples = {k: [] for k in keys}
    per_m = {}
    for rep in range(reps):
        order = queries if rep % 2 == 0 else list(reversed(queries))
        for q in order:
            st = {}
            t0 = time.perf_counter()
            got = arc.counts(q["text"], st)
            dt = time.perf_counter() - t0
            samples["total"].append(dt)
            for k in keys[1:]:
                samples[k].append(st.get(k, 0.0))
            per_m.setdefault(q["m"], []).append(dt)
            if got is None:
                raise RuntimeError("no counts")
    out = {k: C.qstats([x * 1000 for x in v]) for k, v in samples.items()}
    out["by_length"] = {str(m): C.qstats([x * 1000 for x in v])
                        for m, v in sorted(per_m.items())}
    return out


def measure_batches(arc, queries, reps=5, sizes=(1, 4, 16, 32, 64)):
    out = {}
    for size in sizes:
        groups = C.batches(queries, size)
        samples = []
        for rep in range(reps):
            seq = groups if rep % 2 == 0 else list(reversed(groups))
            for grp in seq:
                t0 = time.perf_counter()
                for q in grp:
                    arc.counts(q["text"])
                samples.append((time.perf_counter() - t0) * 1000.0 / len(grp))
        out[str(size)] = C.qstats(samples)
    return out


def measure_ranking(arc, queries, reps=5):
    V = arc.V
    doms = domains(V)
    out = {}
    for name, dom in doms.items():
        samples = []
        for rep in range(reps):
            seq = queries if rep % 2 == 0 else list(reversed(queries))
            for q in seq:
                t0 = time.perf_counter()
                res = arc.rank(q["text"], dom if name != "single_cutoff"
                               else [V - 1])
                samples.append((time.perf_counter() - t0) * 1000.0)
                if any(r["version"] not in (dom if name != "single_cutoff"
                                            else [V - 1]) for r in res):
                    raise AssertionError("ranking returned a version outside "
                                         "the requested domain")
        out[name] = C.qstats(samples)
    return out


def timing(hist, lengths, L, per_bucket=2, reps=5, sizes=(1, 4, 16, 32, 64),
           arms=ARMS):
    queries = query_texts(hist, lengths, per_bucket)
    docs = [v["tokens"] for v in hist["versions"]]
    oracle = C.Oracle(docs)
    base = AR.build(hist, lengths, L, "G")
    payloads = base["primary_payloads"]
    rows = []
    for arm in arms:
        res = AR.build(hist, lengths, L, arm, payloads[arm],
                       base_sections=base["sections"])
        t0 = time.perf_counter()
        arc = AR.Archive.open(res["blob"])
        open_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        arc.primary()
        if arc.lengths:
            arc.secondary(max(arc.lengths))
        reconstruct_s = time.perf_counter() - t0
        # correctness of this arm's vector for every timed query
        wrong = sum(1 for q in queries if arc.counts(q["text"]) != oracle.counts(
            q["text"].split()))
        row = {"arm": arm, "total_bytes": res["total_bytes"],
               "open_seconds": open_s, "reconstruct_seconds": reconstruct_s,
               "wrong": wrong, "queries": len(queries),
               "per_query": measure_archive(arc, queries, reps),
               "batches": measure_batches(arc, queries, reps, sizes),
               "ranking": measure_ranking(arc, queries, reps),
               "rss_mb": C.rss_mb()}
        rows.append(row)
        print("   %-2s wrong=%d median=%.3fms bytes=%d"
              % (arm, wrong, row["per_query"]["total"]["median"],
                 res["total_bytes"]), flush=True)

    # ---------------- baselines on the identical query list
    npos = C.NativePositions(docs)
    gap_bytes = len(C.Q.pack(npos.gap_postings()))
    t0 = time.perf_counter()
    gap_samples = []
    for rep in range(reps):
        seq = queries if rep % 2 == 0 else list(reversed(queries))
        for q in seq:
            t1 = time.perf_counter()
            got = npos.counts(q["text"].split())
            gap_samples.append((time.perf_counter() - t1) * 1000.0)
            if got != oracle.counts(q["text"].split()):
                raise AssertionError("positional baseline mismatch")
    gap = {"bytes": gap_bytes, "bpq_median": C.qstats(gap_samples)["median"],
           "evidence": C.qstats(gap_samples), "kind": "exact counts + positions",
           "includes": "positions for every token of every version"}
    npos.close()

    contentless = B.FtsControl(docs, hist["reference_tokens"], True,
                               tag="q-cl")
    contentful = B.FtsControl(docs, hist["reference_tokens"], False,
                              tag="q-cf")
    pres, cnt, cnt_batch = [], [], {}
    for rep in range(reps):
        seq = queries if rep % 2 == 0 else list(reversed(queries))
        for q in seq:
            t1 = time.perf_counter()
            contentless.presence(q["text"].split())
            pres.append((time.perf_counter() - t1) * 1000.0)
            t1 = time.perf_counter()
            got, _ref = contentful.counts(q["text"].split())
            cnt.append((time.perf_counter() - t1) * 1000.0)
            if got != oracle.counts(q["text"].split()):
                raise AssertionError("contentful FTS5 mismatch")
    for size in sizes:
        groups = C.batches(queries, size)
        ms = []
        for grp in groups:
            t1 = time.perf_counter()
            for q in grp:
                contentful.counts(q["text"].split())
            ms.append((time.perf_counter() - t1) * 1000.0 / len(grp))
        cnt_batch[str(size)] = C.qstats(ms)
    fts = {"contentless_bytes": contentless.bytes, "contentful_bytes": contentful.bytes,
           "presence_only_ms": C.qstats(pres),
           "counts_ms": C.qstats(cnt), "counts_batches": cnt_batch,
           "note": "contentless returns document presence only; exact counts "
                   "require the contentful index (or the source scan)"}
    contentless.con.close()
    contentful.con.close()

    return {"history": hist["name"], "versions": len(docs),
            "reference_tokens": len(hist["reference_tokens"]),
            "lengths": list(lengths), "L": L, "reps": reps,
            "queries": len(queries),
            "query_mix": {str(m): sum(1 for q in queries if q["m"] == m)
                          for m in lengths},
            "labels": {lab: sum(1 for q in queries if q["label"] == lab)
                       for lab in ("plan", "overlap", "repeat", "child_only")},
            "arms": rows, "positional_baseline": gap, "fts5": fts,
           "arms_requested": list(arms),
            "rss_mb": C.rss_mb()}


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="storage")
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--only", default="europe")
    ap.add_argument("--lengths", default="1,2,4,8")
    ap.add_argument("--L", type=int, default=8)
    ap.add_argument("--per-bucket", type=int, default=2)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--arms", default="G,E,GD,D")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    only = [x for x in args.only.split(",") if x]
    lengths = tuple(int(x) for x in args.lengths.split(","))
    arms = tuple(a for a in args.arms.split(",") if a)
    hists = C.load(args.histories, only=only or None)
    out = {"stage": args.stage, "histories": []}
    for h in hists:
        print("  [%s] %s versions=%d" % (args.stage, h["name"],
                                         len(h["versions"])), flush=True)
        if args.stage == "storage":
            out["histories"].append(storage(h, lengths, args.L, arms))
        elif args.stage == "timing":
            out["histories"].append(timing(h, lengths, args.L,
                                           args.per_bucket, args.reps,
                                           arms=arms))
        else:
            raise SystemExit("unknown stage")
    name = args.out or "r292-%s.json" % args.stage
    path = C.write_json(name, out)
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
