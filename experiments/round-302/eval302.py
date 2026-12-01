"""R304/R305: matched source and catalog accounting, integrated evaluation.

Every arm is packed as an archive with *byte-identical* ``sources`` and
``catalog`` sections taken from one R292 build, then framed by the same header,
digest and section-directory code.  What differs is only the retrieval
representation, so a size difference is no longer a source-treatment difference.

Arms:

``cdg_G``      R292 grouped primary + sparse secondary + dictionary + reference
               positions (count only; positions of versions are not retained).
``cdg_D``      R292 materialized primary (legitimate: faster and larger).
``gap``        decoded gap-varint positional postings + the same dictionary.
``adaptive``   the same bytes; dense bitsets are *derived* resident cache and are
               reported separately, never counted as archive storage.
``fts5``       contentless FTS5 detail=full with native exact counts.
``fts5_full``  contentful FTS5 (needed for highlighting/snippets), reported as a
               separate arm because it stores the document text again.

Reported separately per arm: index-only bytes, complete-archive bytes, count
latency (same frozen queries, five paired counterbalanced repetitions), exactness
against ``common292.Oracle``, open/construct time and retained cache.  Count
queries and position/highlight queries are distinguished: the CDG archive cannot
report version positions, so its latency is a count-query number and the
functional difference is stated, not hidden.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE.parent / "round-292", HERE.parent / "round-290",
           HERE.parent / "round-268", HERE.parent / "round-251",
           HERE.parent / "round-300"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import archive292 as AR  # noqa: E402
import baseline292 as B  # noqa: E402
import common292 as C  # noqa: E402
import cursor_control as CC  # noqa: E402
import native302 as N  # noqa: E402
import positional302 as P  # noqa: E402
import qcodec as Q  # noqa: E402
import query292 as QQ  # noqa: E402

LENGTHS = (1, 2, 4, 8)


def matched_blob(sections):
    """Pack sections with the CDG header/digest/directory framing."""
    header = {"format": AR.FORMAT, "version": AR.VERSION,
              "tokenizer": C.TOKENIZER, "tokenizer_regex": C.TOKEN_RE.pattern,
              "layout": "matched-arm",
              "codec": "qcodec/zstd3",
              "sections": {name: {"bytes": len(blob),
                                  "sha256": __import__("hashlib").
                                  sha256(blob).hexdigest()}
                           for name, blob in sorted(sections.items())}}
    header["integrity"] = {"sections_sha256": AR.body_digest(sections)}
    return AR.pack(header, sections)


def measure(hist, reps=5, per_bucket=2, lengths=LENGTHS):
    docs = [v["tokens"] for v in hist["versions"]]
    oracle = C.Oracle(docs)
    qs = QQ.query_texts(hist, lengths, per_bucket)
    phrases = [q["text"].split() for q in qs]
    print("  [r304] %s versions=%d queries=%d" % (hist["name"], len(docs),
                                                  len(qs)), flush=True)

    t0 = time.perf_counter()
    base = AR.build(hist, lengths, 8, "G")
    build_g = time.perf_counter() - t0
    base_sections = base["sections"]
    src = base_sections["sources"]
    cat = base_sections["catalog"]
    lex = base_sections["dict"]
    t0 = time.perf_counter()
    res_d = AR.build(hist, lengths, 8, "D", base["primary_payloads"]["D"],
                     base_sections=base_sections)
    build_d = time.perf_counter() - t0

    t0 = time.perf_counter()
    arc_g = AR.Archive.open(base["blob"])
    open_g = time.perf_counter() - t0
    t0 = time.perf_counter()
    arc_d = AR.Archive.open(res_d["blob"])
    open_d = time.perf_counter() - t0
    arc_g.primary()
    arc_d.primary()

    t0 = time.perf_counter()
    gap_body = CC.encode_body(docs)
    lengths_v = [len(d) for d in docs]
    cursor = CC.GapCursor(gap_body, lengths_v)
    gap_decode = time.perf_counter() - t0
    t0 = time.perf_counter()
    bitset = CC.GapCursor(gap_body, lengths_v, bitset_threshold=32)
    bitset_s = time.perf_counter() - t0
    gap_packed = Q.pack(gap_body)

    native = N.NativeFts(docs, hist["reference_tokens"], None, "m-native")
    full = B.FtsControl(docs, hist["reference_tokens"], False, None, "m-full")

    def cdg(arc):
        return lambda p: arc.counts(list(p))

    fns = {
        "cdg_G": cdg(arc_g),
        "cdg_D": cdg(arc_d),
        "gap": cursor.counts,
        "adaptive": bitset.counts,
        "fts5": lambda p: native.counts(p)[0],
    }
    exact = {}
    for name, fn in fns.items():
        wrong = 0
        for p in phrases:
            got = fn(p)
            if list(got) != oracle.counts(p):
                wrong += 1
        exact[name] = {"wrong": wrong, "checked": len(phrases)}
    samples = C.counterbalanced(fns, phrases, reps=reps)
    stats = {k: C.qstats([x * 1000 for x in v]) for k, v in samples.items()}

    # highlight/snippet workload on the contentful index: position-reporting
    # queries are a different operation and are timed separately
    hl = []
    for rep in range(reps):
        seq = phrases if rep % 2 == 0 else list(reversed(phrases))
        for p in seq:
            t0 = time.perf_counter()
            full.con.execute("SELECT rowid, snippet(fts, 1, '[', ']', '...', 8) "
                             "FROM fts WHERE fts MATCH ?",
                             (B.match_expr(p),)).fetchall()
            hl.append((time.perf_counter() - t0) * 1000.0)
    hl_stats = C.qstats(hl)

    arm_sections = {
        "cdg_G": dict(base_sections),
        "cdg_D": dict(res_d["sections"]),
        "gap": {"sources": src, "catalog": cat, "dict": lex, "gap": gap_packed},
        "adaptive": {"sources": src, "catalog": cat, "dict": lex,
                     "gap": gap_packed},
        "fts5": {"sources": src, "catalog": cat,
                 "fts5_index": native.path.read_bytes()},
        "fts5_full": {"sources": src, "catalog": cat,
                      "fts5_index": full.path.read_bytes()},
    }
    arms = {}
    for name, secs in arm_sections.items():
        blob = matched_blob(secs)
        index_only = sum(len(v) for k, v in secs.items()
                         if k not in ("sources", "catalog"))
        arms[name] = {
            "complete_bytes": len(blob),
            "index_only_bytes": index_only,
            "source_bytes": len(src),
            "catalog_bytes": len(cat),
            "own_sections": {k: len(v) for k, v in sorted(secs.items())},
            "exact": exact.get(name),
            "latency_ms": stats.get(name),
            "functional": ("count-only" if name.startswith("cdg") else
                           "exact counts + version positions"),
        }
    arms["cdg_G"].update(build_seconds=build_g, open_seconds=open_g)
    arms["cdg_D"].update(build_seconds=build_d, open_seconds=open_d)
    arms["gap"].update(decode_seconds=gap_decode,
                       cache_estimate_bytes=P.deep_estimate(cursor.post))
    arms["adaptive"].update(decode_seconds=gap_decode + bitset_s,
                            bitset_entries=len(bitset.bits),
                            cache_estimate_bytes=P.deep_estimate(bitset.post) +
                            P.deep_estimate(bitset.bits),
                            derived_cache_only=True)
    arms["fts5"].update(build_seconds=native.build_seconds)
    arms["fts5_full"].update(build_seconds=full.build_seconds,
                             highlight_ms=hl_stats,
                             functional="exact counts + positions + snippets")
    arms["adaptive"]["latency_ms"] = stats["adaptive"]
    out = {
        "history": hist["name"], "versions": len(docs),
        "reference_tokens": len(hist["reference_tokens"]),
        "queries": len(phrases), "reps": reps, "lengths": list(lengths),
        "matched_sections": {"source_bytes": len(src), "catalog_bytes": len(cat),
                             "dictionary_bytes": len(lex)},
        "arms": arms,
        "rss_mb": C.rss_mb(),
        "note": "source and catalog sections are byte-identical in every arm; "
                "index-only and complete bytes are reported separately; the "
                "CDG arms are count-only and are not compared as if they "
                "reported positions",
    }
    for k, v in arms.items():
        lat = v.get("latency_ms")
        print("   %-10s complete=%8d index=%8d median=%s wrong=%s"
              % (k, v["complete_bytes"], v["index_only_bytes"],
                 ("%.3fms" % lat["median"]) if lat else "n/a",
                 v["exact"]["wrong"] if v["exact"] else "n/a"), flush=True)
    native.con.close()
    full.con.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--only", default="europe")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--per-bucket", type=int, default=2)
    ap.add_argument("--out", default="r304-matched.json")
    args = ap.parse_args()
    only = [x for x in args.only.split(",") if x]
    hists = C.load(args.histories, only=only)
    out = {"provenance": "experiments/round-302/eval302.py; matched byte-"
                         "identical source and catalog sections; five paired "
                         "counterbalanced reps; contentless FTS5 detail=full",
           "histories": []}
    with tempfile.TemporaryDirectory() as tmp:
        for h in hists:
            out["histories"].append(measure(h, args.reps, args.per_bucket))
    path = C.write_json(args.out, out)
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
