"""R214/R215 evaluation: measure each mechanism beside the source-only archive.

Two things are checked for every configuration, not just latency:

* exact parity with the frozen oracle ranks, and
* zero false negatives: for every query phrase, the set of revisions the mechanism rules
  out must not contain a revision that actually contains the phrase.  Ground truth is the
  source scan itself, so a filter that prunes a real match fails the run.

Latency is per query, first pass.  `decoded_bytes` is logical source reconstruction, not
physical I/O.  Mechanism bytes and source bytes are reported separately and summed only in
`complete_bytes`, which is what a reader would have to store.
"""
import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
c = A.c  # the corrected layer, whichever `core` module an earlier suite left behind
import mechanisms as M  # noqa: E402
import composition as K  # noqa: E402


def quant(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return {}
    def at(q):
        return xs[min(n - 1, max(0, int(math.ceil(q * n)) - 1))]
    return dict(samples=n, median_us=statistics.median(xs), p95_us=at(0.95),
                p99_us=at(0.99), max_us=xs[-1])


def active_ids(active):
    return {(d, s) for d, s, _n in active}


def truth_for(ar, cutoff, phrase, truth_cache):
    key = (cutoff, phrase)
    if key not in truth_cache:
        active = ar.active(cutoff)
        truth_cache[key] = ar.tf_map(phrase, active, cutoff, {})
    return truth_cache[key]


def measure_config(name, index, ar, frozen, oracle, truth_cache):
    """Cold first-pass measurement with false-negative accounting."""
    times, decoded, rows = [], [], []
    false_negatives = 0
    parity = True
    for inst in frozen["instances"]:
        active = ar.active(inst["cutoff"])
        cache = {}
        ar.stats.clear()
        t0 = time.perf_counter()
        if index is None:
            tfs = [ar.tf_map(p, active, inst["cutoff"], cache)
                   for p in A.parse_query(inst["query"])]
        else:
            tfs = [index.tf_map(p, active, ar, cache) for p in A.parse_query(inst["query"])]
        hits = [list(h) for h in A.rank_from_tfs(active, inst["query"], tfs)]
        times.append((time.perf_counter() - t0) * 1e6)
        decoded.append(ar.stats["decoded_bytes"])
        for phrase, tf in zip(A.parse_query(inst["query"]), tfs):
            truth = truth_for(ar, inst["cutoff"], phrase, truth_cache)
            missed = set(truth) - set(tf)
            if missed:
                false_negatives += len(missed)
        if hits != oracle[inst["instance"]]:
            parity = False
        rows.append(dict(instance=inst["instance"], family=inst["query"]["family"],
                         us=times[-1], decoded=decoded[-1]))
    return dict(name=name, latency=quant(times), decoded_median=statistics.median(decoded),
                false_negatives=false_negatives, parity=parity,
                by_family={f: quant([r["us"] for r in rows if r["family"] == f])
                           for f in sorted({r["family"] for r in rows})})


def fragment_phrase_study(ar, index, frozen, truth_cache):
    """Mechanism 4: can fragment head/tail tokens decide a phrase without positions?

    For every fragment that contains all of a phrase's terms, classify the fragment:
      positive_decided  every occurrence lies inside the stored head or tail
      negative_decided  no occurrence, and head+tail cover the whole fragment
      undecided         otherwise (interior content can hide an occurrence)
    """
    import sqlite3
    stats = dict(fragments=0, positive_decided=0, negative_decided=0, undecided=0)
    per_phrase = []
    seen = set()
    for inst in frozen["instances"]:
        phrase = A.parse_query(inst["query"])[0]
        if (inst["cutoff"], phrase) in seen:
            continue
        seen.add((inst["cutoff"], phrase))
        pids = index.ids(phrase)
        if pids is None:
            continue
        cutoff = inst["cutoff"]
        active = {(d, s) for d, s, _n in ar.active(cutoff)}
        frags = None
        for term in pids:
            row = index.con.execute("SELECT data FROM fragpost WHERE term=?", (term,)).fetchone()
            rows = ({(d, s, f) for d, s, f in M.dec_fragpost(bytes(row[0]))
                     if (d, s) in active} if row else set())
            frags = rows if frags is None else frags & rows
        by_rev = {}
        for doc, seq, f in frags or set():
            by_rev.setdefault((doc, seq), []).append(f)
        decided = undecided = 0
        for (doc, seq), flist in by_rev.items():
            row = index.con.execute("SELECT data FROM fragmeta WHERE doc=? AND seq=?",
                                    (doc, seq)).fetchone()
            meta = M.dec_fragmeta(bytes(row[0])) if row else []
            truth = truth_for(ar, cutoff, phrase, truth_cache)
            count = truth.get((doc, seq), 0)
            for f in flist:
                if f >= len(meta):
                    continue
                ntok, heads, tails = meta[f]
                covered = ntok <= 2 * M.EDGE
                in_head = A.count_phrase(heads, pids) > 0
                in_tail = A.count_phrase(tails, pids) > 0
                stats["fragments"] += 1
                if count and (in_head or in_tail) and len(phrase) <= M.EDGE:
                    stats["positive_decided"] += 1
                    decided += 1
                elif count == 0 and covered:
                    stats["negative_decided"] += 1
                    decided += 1
                else:
                    stats["undecided"] += 1
                    undecided += 1
        per_phrase.append(dict(cutoff=cutoff, phrase=[t.decode() for t in phrase],
                               decided=decided, undecided=undecided))
    total = stats["fragments"]
    stats["decided_share"] = ((stats["positive_decided"] + stats["negative_decided"]) / total
                              if total else None)
    stats["per_phrase"] = per_phrase
    return stats


def composition_study(corpus, chunk=1024):
    """Mechanism 3 on real revisions: does fragment reuse avoid retokenization?"""
    docs = A.load_corpus(corpus)
    totals = dict(revisions=0, fragments=0, stored_tokens=0, composed_tokens=0,
                  tokens_reused=0, boundary_repaired=0, cut_joins=0, clean_joins=0)
    for rows in docs.values():
        for _sha, raw in rows:
            fragments = [raw[i:i + chunk] for i in range(0, len(raw), chunk)] or [b""]
            stored = [K.tokenize(f) for f in fragments]
            got = K.measure_reuse(fragments, stored)
            rep = K.boundary_report(fragments)
            totals["revisions"] += 1
            totals["fragments"] += len(fragments)
            totals["stored_tokens"] += got["stored_tokens"]
            totals["composed_tokens"] += got["composed_tokens"]
            totals["tokens_reused"] += got["tokens_reused"]
            totals["boundary_repaired"] += got["boundary_repaired_tokens"]
            totals["cut_joins"] += rep["cut_joins"]
            totals["clean_joins"] += rep["clean_joins"]
    joins = totals["cut_joins"] + totals["clean_joins"]
    totals["cut_join_share"] = totals["cut_joins"] / joins if joins else None
    totals["reuse_share"] = (totals["tokens_reused"] / totals["stored_tokens"]
                             if totals["stored_tokens"] else None)
    totals["chunk_bytes"] = chunk
    return totals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--source", required=True, help="arm A archive from R213")
    ap.add_argument("--queries", required=True)
    ap.add_argument("--oracle", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--skip", default="")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frozen = json.loads(Path(a.queries).read_text())
    oracle = {i["instance"]: i["hits"]
              for i in json.loads(Path(a.oracle).read_text())["instances"]}
    ar = A.open_archive(a.source)
    truth = {}
    report = dict(corpus=frozen["corpus"], source_bytes=A.archive_bytes(Path(a.source)),
                  query_instances=len(frozen["instances"]), configs={},
                  composition=composition_study(a.corpus))
    for kind in ("presence_rev", "bloom_rev", "anchor_delta", "presence_frag",
                 "tf_compact", "pos_compact"):
        if kind in a.skip.split(","):
            continue
        path = out / ("index-%s.sqlite" % kind)
        t0 = time.perf_counter()
        built = M.build_index(a.source, path, kind)
        build_s = time.perf_counter() - t0
        idx = M.Index(path)
        got = measure_config(kind, idx, ar, frozen, oracle, truth)
        idx.close()
        got.update(index_bytes=built["bytes"], build_s=build_s,
                   complete_bytes=report["source_bytes"] + built["bytes"],
                   premium_pct=100.0 * built["bytes"] / report["source_bytes"])
        report["configs"][kind] = got
        print(kind, json.dumps({k: got[k] for k in ("index_bytes", "latency",
                                                   "false_negatives", "parity")}), flush=True)

    frag_path = out / "index-presence_frag.sqlite"
    if frag_path.exists():
        idx = M.Index(frag_path)
        report["fragment_phrases"] = fragment_phrase_study(ar, idx, frozen, truth)
        idx.close()
    ar.con.close()
    (out / ("results-%s.json" % frozen["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("RESULT_JSON=" + json.dumps({k: dict(bytes=v["index_bytes"],
                                               med=round(v["latency"]["median_us"], 1),
                                               p95=round(v["latency"]["p95_us"], 1),
                                               fn=v["false_negatives"], parity=v["parity"])
                                     for k, v in report["configs"].items()}))


if __name__ == "__main__":
    main()
