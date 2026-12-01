"""R303: strong positional controls on the frozen R292 workload.

Arms (all exact, all on the identical 61 frozen Europe queries):

``sql_join``    R292 ``NativePositions``: an unindexed SQLite table joined on
                token positions.  Historical measurement, re-run here with one
                repetition because it costs ~0.4 s per query.
``gap``         ``experiments/round-300/cursor_control.GapCursor``: decoded
                gap-varint postings, rarest-list/bisect intersection, no SQL.
``adaptive``    the same cursor with dense integer bitsets materialized for every
                posting list with at least ``BITSET_MIN`` positions.
``fts5``        contentless FTS5 ``detail=full`` with native ``xInstCount``
                counts (R302).
``cdg_G``/``cdg_D``  the R292 archive, rebuilt from its own bytes.

The gap body is the one R292's positional baseline already produced
(``NativePositions.gap_postings`` before qcodec framing); byte equality between
the two encoders is asserted here and in ``test_round302.py``.

Five paired, counterbalanced repetitions for every resident arm, the same query
order for every arm, per-query and p95/p99 latency, index construction, decode,
archive open, RSS and retained-cache estimates reported separately.  A dense
result is never compared with an optimized resident representation and called
algorithmic superiority: the SQL arm is untuned by construction and is labeled so.
"""

from __future__ import annotations

import argparse
import importlib.util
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
import native302 as N  # noqa: E402

BITSET_MIN = 32


def fixture_equality(hist):
    """Byte equality of the two gap encoders on a small fixture."""
    fixture = [tuple(v["tokens"][:400]) for v in hist["versions"][:3]]
    fixture.append(tuple(hist["reference_tokens"][:400]))
    npos = C.NativePositions(fixture)
    old = npos.gap_postings()
    new = CC.encode_body(fixture)
    npos.close()
    return {"fixture_docs": len(fixture), "bytes": len(old),
            "byte_equal": old == new}


def load_europe(key="tz-64", only=("europe",)):
    return C.load(key, only=list(only))[0]


def queries_for(hist, lengths=(1, 2, 4, 8), per_bucket=2):
    import query292 as QQ
    qs = QQ.query_texts(hist, lengths, per_bucket)
    return qs


def deep_estimate(obj, seen=None):
    """Lower-bound Python object size for a decoded posting/cache structure."""
    if seen is None:
        seen = set()
    if id(obj) in seen:
        return 0
    seen.add(id(obj))
    n = sys.getsizeof(obj)
    if isinstance(obj, dict):
        for k, v in obj.items():
            n += deep_estimate(k, seen) + deep_estimate(v, seen)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for x in obj:
            n += deep_estimate(x, seen)
    return n


def build_gap(hist):
    docs = [v["tokens"] for v in hist["versions"]]
    lengths = [len(d) for d in docs]
    t0 = time.perf_counter()
    body = CC.encode_body(docs)
    build_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    packed = Q.pack(body)
    pack_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    cursor = CC.GapCursor(body, lengths)
    decode_s = time.perf_counter() - t0
    return {"cursor": cursor, "body": body, "packed": packed,
            "lengths": lengths, "build_seconds": build_s, "pack_seconds": pack_s,
            "decode_seconds": decode_s,
            "cache_estimate": deep_estimate(cursor.post)}


def measure(hist, reps=5, bitset_min=BITSET_MIN, run_sql=True):
    docs = [v["tokens"] for v in hist["versions"]]
    oracle = C.Oracle(docs)
    qs = queries_for(hist)
    phrases = [q["text"].split() for q in qs]
    print("  [r303] %s versions=%d queries=%d" % (hist["name"], len(docs),
                                                  len(qs)), flush=True)

    eq = fixture_equality(hist)
    print("   encoder byte equality:", eq["byte_equal"], eq["bytes"], flush=True)

    gap = build_gap(hist)
    t0 = time.perf_counter()
    adaptive = CC.GapCursor(gap["body"], gap["lengths"], bitset_threshold=bitset_min)
    adaptive_s = time.perf_counter() - t0
    print("   gap body=%d packed=%d decode=%.3fs adaptive=%.3fs"
          % (len(gap["body"]), len(gap["packed"]), gap["decode_seconds"],
             adaptive_s), flush=True)

    native = N.NativeFts(docs, hist["reference_tokens"], None, "p-native")
    print("   fts5 contentless detail=full bytes=%d build=%.3fs"
          % (native.bytes, native.build_seconds), flush=True)

    import archive292 as AR
    t0 = time.perf_counter()
    base = AR.build(hist, (1, 2, 4, 8), 8, "G")
    build_g = time.perf_counter() - t0
    t0 = time.perf_counter()
    arc_g = AR.Archive.open(base["blob"])
    open_g = time.perf_counter() - t0
    t0 = time.perf_counter()
    res_d = AR.build(hist, (1, 2, 4, 8), 8, "D", base["primary_payloads"]["D"],
                     base_sections=base["sections"])
    build_d = time.perf_counter() - t0
    t0 = time.perf_counter()
    arc_d = AR.Archive.open(res_d["blob"])
    open_d = time.perf_counter() - t0
    arc_g.primary()
    arc_d.primary()

    fns = {
        "gap": lambda p: gap["cursor"].counts(p),
        "adaptive": lambda p: adaptive.counts(p),
        "fts5": lambda p: native.counts(p),
        "cdg_G": lambda p: arc_g.counts(list(p)),
        "cdg_D": lambda p: arc_d.counts(list(p)),
    }
    # exactness on every timed query, one pass per arm
    exact = {}
    for name, fn in fns.items():
        wrong = 0
        for p in phrases:
            got = fn(p)
            if isinstance(got, tuple):
                got = got[0]
            if list(got) != oracle.counts(list(p)):
                wrong += 1
        exact[name] = {"wrong": wrong, "checked": len(phrases)}

    samples = C.counterbalanced(fns, phrases, reps=reps)
    stats = {k: C.qstats([x * 1000 for x in v]) for k, v in samples.items()}

    sql = None
    if run_sql:
        npos = C.NativePositions(docs)
        t0 = time.perf_counter()
        wrong = 0
        for p in phrases:
            if npos.counts(list(p)) != oracle.counts(list(p)):
                wrong += 1
        sql_s = time.perf_counter() - t0
        npos.close()
        sql = {"queries": len(phrases), "reps": 1,
               "median_ms": sql_s * 1000.0 / len(phrases),
               "total_seconds": sql_s, "wrong": wrong,
               "kind": "unindexed SQLite positional self-join (untuned)"}

    out = {
        "history": hist["name"], "versions": len(docs),
        "reference_tokens": len(hist["reference_tokens"]),
        "queries": len(phrases), "reps": reps,
        "encoder_equality": eq,
        "arms": {
            "gap": {"body_bytes": len(gap["body"]),
                    "packed_bytes": len(gap["packed"]),
                    "decode_seconds": gap["decode_seconds"],
                    "build_seconds": gap["build_seconds"],
                    "pack_seconds": gap["pack_seconds"],
                    "cache_estimate_bytes": gap["cache_estimate"],
                    "exact": exact["gap"], "latency_ms": stats["gap"]},
            "adaptive": {"packed_bytes": len(gap["packed"]),
                         "bitset_min": bitset_min,
                         "build_seconds": adaptive_s,
                         "bitset_entries": len(adaptive.bits),
                         "cache_estimate_bytes": deep_estimate(adaptive.post) +
                         deep_estimate(adaptive.bits),
                         "exact": exact["adaptive"],
                         "latency_ms": stats["adaptive"]},
            "fts5": {"contentless_full_bytes": native.bytes,
                     "build_seconds": native.build_seconds,
                     "exact": exact["fts5"], "latency_ms": stats["fts5"]},
            "cdg_G": {"total_bytes": base["total_bytes"],
                      "sections": base["section_bytes"],
                      "build_seconds": build_g, "open_seconds": open_g,
                      "exact": exact["cdg_G"], "latency_ms": stats["cdg_G"]},
            "cdg_D": {"total_bytes": res_d["total_bytes"],
                      "sections": res_d["section_bytes"],
                      "build_seconds": build_d, "open_seconds": open_d,
                      "exact": exact["cdg_D"], "latency_ms": stats["cdg_D"]},
        },
        "sql_join": sql,
        "rss_mb": C.rss_mb(),
    }
    for k, v in out["arms"].items():
        print("   %-9s %8.3f ms p95 %8.3f bytes %d wrong %d"
              % (k, v["latency_ms"]["median"], v["latency_ms"]["p95"],
                 v.get("total_bytes") or v.get("packed_bytes") or
                 v.get("contentless_full_bytes"), v["exact"]["wrong"]),
              flush=True)
    if sql:
        print("   sql_join  %8.3f ms/query (1 rep, untuned)" % sql["median_ms"],
              flush=True)
    native.con.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="europe")
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--no-sql", action="store_true")
    ap.add_argument("--out", default="r303-positional.json")
    args = ap.parse_args()
    only = [x for x in args.only.split(",") if x]
    hists = C.load(args.histories, only=only)
    out = {"provenance": "experiments/round-302/positional302.py; gap body byte-"
                         "identical to NativePositions.gap_postings; five paired "
                         "counterbalanced repetitions; SQL arm is untuned",
           "histories": []}
    for h in hists:
        out["histories"].append(measure(h, args.reps, run_sql=not args.no_sql))
    path = C.write_json(args.out, out)
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
