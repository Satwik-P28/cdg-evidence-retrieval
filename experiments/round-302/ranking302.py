"""R306: genuine historical ranking over an as-of multi-document corpus.

R292 ranked versions from a fixed domain that contained every revision, so its
``single_cutoff`` and ``complete_corpus`` workloads were not historical
retrieval.  This module builds a real temporal fixture from the frozen
``tz-full`` manifest: three documents (``africa``, ``europe``, ``northamerica``),
the latest 64 revisions of each, every revision carrying its actual commit date
and commit identity.

At every cutoff the fixture is the set of revisions whose commit date is at or
before the cutoff.  Two declared workloads are kept apart:

``documents``  rank documents available at the cutoff: the latest valid revision
               of each document, one candidate per document, with revision
               multiplicity preserved as document identity.
``versions``   rank every historical revision available at the cutoff, so one
               document can appear several times; document frequency and average
               document length are computed over revisions, not documents.

For both: exact document frequency, exact average document length, the declared
BM25 formula (k1=1.2, b=0.75), deterministic ordering with an explicit tie-break.
Every result is checked against an independent oracle that recomputes term
frequencies by slicing (not bisection), document frequency and average length
from the candidate set, and the BM25 score in a separate code path.

The reference revision of each history is a real revision of that document (the
window's first commit), so it participates in the corpus at its own date.
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for _p in (HERE.parent / "round-292", HERE.parent / "round-290",
           HERE.parent / "round-268", HERE.parent / "round-251",
           HERE.parent / "round-300"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common292 as C  # noqa: E402
import qcodec as Q  # noqa: E402
import cursor_control as CC  # noqa: E402

MANIFEST = ROOT / "research" / "round-290" / "raw" / "manifest-tz-full.json"
K1, B = 1.2, 0.75


# ------------------------------------------------------------------ corpus
def load_corpus(window=64):
    manifest = json.loads(MANIFEST.read_text())
    dates = {}
    for entry in manifest["histories"]:
        for rev in entry["chain"]:
            dates[rev["commit"]] = rev["date"]
    hists = C.load("tz-full", window=window)
    revisions = []
    for h, entry in zip(hists, manifest["histories"]):
        if h["path"] != entry["path"]:
            raise AssertionError("manifest/history mismatch: %s" % h["path"])
        chain = entry["chain"][-window:]
        # the window's first revision is the reference document
        ref_commit = chain[0]["commit"]
        if ref_commit not in dates:
            raise AssertionError("reference commit has no date")
        revisions.append({"doc": h["path"], "commit": ref_commit,
                          "date": dates[ref_commit],
                          "tokens": list(h["reference_tokens"]),
                          "raw_bytes": len(h["ref_raw"])})
        for v, rev in zip(h["versions"], chain[1:]):
            if rev["commit"] != v["commit"]:
                raise AssertionError("revision order mismatch")
            revisions.append({"doc": h["path"], "commit": v["commit"],
                              "date": dates[v["commit"]],
                              "tokens": list(v["tokens"]),
                              "raw_bytes": len(v["raw"])})
    revisions.sort(key=lambda r: (r["date"], r["doc"], r["commit"]))
    return revisions


def cutoffs(revisions, start_year=2012):
    dates = [r["date"] for r in revisions]
    lo, hi = dates[0][:4], dates[-1][:4]
    out = ["%d-01-01T00:00:00+00:00" % y for y in range(int(lo) + 1,
                                                       int(hi) + 1)]
    out = [c for c in out if dates[0] < c <= dates[-1]]
    out.append(dates[-1])
    return out


def candidates(revisions, cutoff):
    return [r for r in revisions if r["date"] <= cutoff]


def docs_at(revisions, cutoff):
    """Latest valid revision of each document at the cutoff."""
    best = {}
    for r in revisions:
        if r["date"] > cutoff:
            continue
        cur = best.get(r["doc"])
        if cur is None or (r["date"], r["commit"]) > (cur["date"], cur["commit"]):
            best[r["doc"]] = r
    return [best[d] for d in sorted(best)]


# ------------------------------------------------------------------ scoring
def tf_of(tokens, phrase):
    """Exact occurrence count by slice comparison (oracle code path)."""
    m = len(phrase)
    if m == 0 or len(tokens) < m:
        return 0
    q = tuple(phrase)
    return sum(1 for i in range(len(tokens) - m + 1)
               if tuple(tokens[i:i + m]) == q)


def bm25_rank(cands, phrase, k1=K1, b=B, cache=None):
    """Declared BM25 over an explicit candidate set (deterministic)."""
    n = len(cands)
    if cache is None:
        cache = {}

    def tf(rev):
        key = (id(rev), tuple(phrase))
        if key not in cache:
            cache[key] = tf_of(rev["tokens"], phrase)
        return cache[key]

    tfs = [(r, tf(r)) for r in cands]
    df = sum(1 for _r, tf in tfs if tf)
    avgdl = sum(len(r["tokens"]) for r in cands) / n if n else 0.0
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5)) if n else 0.0
    scored = []
    for r, tf in tfs:
        if not tf:
            continue
        dl = len(r["tokens"])
        score = idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / max(1.0, avgdl)))
        scored.append({"doc": r["doc"], "commit": r["commit"], "tf": tf,
                       "score": score})
    scored.sort(key=lambda s: (-s["score"], s["doc"], s["commit"]))
    return scored, {"n": n, "df": df, "avgdl": avgdl, "idf": idf}


def bm25_rank_fast(cands, positions, phrase, k1=K1, b=B):
    """Same ranking with precomputed position lists (measured path)."""
    n = len(cands)
    out = []
    df = 0
    total = 0
    for r in cands:
        total += len(r["tokens"])
    for r in cands:
        pos = positions[id(r)]
        m = len(phrase)
        lists = [pos.get(t) for t in phrase]
        if any(l is None for l in lists):
            tf = 0
        else:
            base = lists[0]
            tf = 0
            for i in base:
                ok = True
                for j, l in enumerate(lists[1:], 1):
                    p = bisect.bisect_left(l, i + j)
                    if p == len(l) or l[p] != i + j:
                        ok = False
                        break
                if ok:
                    tf += 1
        if tf:
            df += 1
            out.append((r, tf))
    avgdl = total / n if n else 0.0
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5)) if n else 0.0
    scored = []
    for r, tf in out:
        dl = len(r["tokens"])
        score = idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / max(1.0, avgdl)))
        scored.append({"doc": r["doc"], "commit": r["commit"], "tf": tf,
                       "score": score})
    scored.sort(key=lambda s: (-s["score"], s["doc"], s["commit"]))
    return scored, {"n": n, "df": df, "avgdl": avgdl, "idf": idf}


def positions_of(tokens):
    d = {}
    for i, t in enumerate(tokens):
        d.setdefault(t, []).append(i)
    return d


# ------------------------------------------------------------------ checks
def verify_commit_dates(revisions, sample=6):
    """Spot-check manifest dates against the real Git history."""
    picks = revisions[:2] + revisions[len(revisions) // 2:len(revisions) // 2 + 2] \
        + revisions[-2:]
    out = []
    for r in picks[:sample]:
        got = subprocess.run(
            ["git", "-C", "/tmp/tz.git", "show", "-s",
             "--format=%aI %cI", r["commit"]], capture_output=True, text=True)
        author, committer = got.stdout.split()
        out.append({"commit": r["commit"], "manifest": r["date"],
                    "author": author, "committer": committer,
                    "match": r["date"] in (author, committer)})
    return out


def run(window=64, reps=5):
    revs = load_corpus(window)
    dates = verify_commit_dates(revs)
    cuts = cutoffs(revs)
    docs = sorted({r["doc"] for r in revs})
    print("  [r306] revisions=%d docs=%d cutoffs=%d" % (len(revs), len(docs),
                                                        len(cuts)), flush=True)
    # a fixed, declared query list: real windows plus an absent and a child-only
    base = [r for r in revs if r["doc"] == docs[0]][-1]["tokens"]
    queries = []
    for m in (1, 2, 3, 4):
        queries.append(base[100:100 + m])
    for r in revs:
        if r["doc"] == docs[-1]:
            queries.append(r["tokens"][50:58])
            break
    queries.append(["zzqabsentr306"])
    positions = {id(r): positions_of(r["tokens"]) for r in revs}

    tf_cache = {}
    results = []
    wrong_docs = wrong_versions = checked = 0
    times_docs, times_versions = [], []
    for cutoff in cuts:
        cands_v = candidates(revs, cutoff)
        cands_d = docs_at(revs, cutoff)
        for phrase in queries:
            got_d, stat_d = bm25_rank_fast(cands_d, positions, phrase)
            got_v, stat_v = bm25_rank_fast(cands_v, positions, phrase)
            want_d, want_stat_d = bm25_rank(cands_d, phrase, cache=tf_cache)
            want_v, want_stat_v = bm25_rank(cands_v, phrase, cache=tf_cache)
            checked += 1
            if got_d != want_d or stat_d != want_stat_d:
                wrong_docs += 1
            if got_v != want_v or stat_v != want_stat_v:
                wrong_versions += 1
            for rep in range(reps):
                t0 = time.perf_counter()
                bm25_rank_fast(cands_d, positions, phrase)
                times_docs.append((time.perf_counter() - t0) * 1000.0)
            for rep in range(reps):
                t0 = time.perf_counter()
                bm25_rank_fast(cands_v, positions, phrase)
                times_versions.append((time.perf_counter() - t0) * 1000.0)
            results.append({"cutoff": cutoff,
                            "documents": {"candidates": len(cands_d),
                                          "ranked": len(got_d),
                                          "header": got_d[:3],
                                          "stats": stat_d},
                            "versions": {"candidates": len(cands_v),
                                         "ranked": len(got_v),
                                         "top": got_v[:3],
                                         "stats": stat_v}})
    out = {
        "fixture": {"manifest": str(MANIFEST.relative_to(ROOT)),
                    "window": window, "revisions": len(revs), "documents": docs,
                    "first_date": revs[0]["date"], "last_date": revs[-1]["date"],
                    "cutoffs": cuts},
        "date_verification": dates,
        "queries": [list(q) for q in queries],
        "checks": {"cells": checked, "documents_wrong": wrong_docs,
                   "versions_wrong": wrong_versions,
                   "oracle": "slice-compared term frequency, independently "
                             "computed df/avgdl and a separate BM25 code path"},
        "latency_ms": {"documents": C.qstats(times_docs),
                       "versions": C.qstats(times_versions)},
        "distinction": "documents = one latest valid revision per document at "
                       "the cutoff; versions = every available revision, so a "
                       "document may appear more than once",
        "cells": results,
    }
    print("   checked %d cutoffs x queries, wrong docs=%d versions=%d "
          "(%d cutoffs, %d queries)"
          % (checked, wrong_docs, wrong_versions, len(cuts), len(queries)),
          flush=True)
    print("   ranking ms: documents %.3f, versions %.3f"
          % (out["latency_ms"]["documents"]["median"],
             out["latency_ms"]["versions"]["median"]), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", type=int, default=64)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--out", default="r306-ranking.json")
    args = ap.parse_args()
    out = {"provenance": "experiments/round-302/ranking302.py; tz-full window; "
                         "real commit dates; as-of candidate sets; independent "
                         "oracle", "result": run(args.window, args.reps)}
    path = C.write_json(args.out, out)
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
