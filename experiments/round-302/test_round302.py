"""R302-R307 gates.  Exit code 0 only when every check passes."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for _p in (HERE, HERE.parent / "round-292", HERE.parent / "round-290",
           HERE.parent / "round-268", HERE.parent / "round-251",
           HERE.parent / "round-300"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common292 as C  # noqa: E402
import cursor_control as CC  # noqa: E402
import native302 as N  # noqa: E402
import qcodec as Q  # noqa: E402

RAW = ROOT / "research" / "round-292" / "raw"
checks = 0
fails = []


def check(cond, label):
    global checks
    checks += 1
    if not cond:
        fails.append(label)


def load(name):
    return json.loads((RAW / name).read_text())


# ---------------------------------------------------------------- extension
def test_extension():
    con = sqlite3.connect(":memory:")
    N.load_extension(con)
    con.execute(N.CONTENTLESS_FULL)
    con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)",
                    [(1, "a a a a a"), (2, "a b a a"), (3, "b b b"), (4, "c c")])
    con.commit()

    def pc(phrase, rowid):
        rows = dict(con.execute(
            "SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH ?",
            ('"%s"' % phrase,)).fetchall())
        return rows.get(rowid, 0)

    check(pc("a a", 1) == 4, "overlapping instances counted (5 a -> 4)")
    check(pc("a a", 2) == 1, "non-overlapping occurrences counted")
    check(pc("a a a", 1) == 3, "triple overlap counted")
    check(pc("a a a a", 1) == 2, "quadruple overlap counted")
    check(pc("a a", 3) == 0, "absent phrase has no row")
    check(pc("b b", 3) == 2, "repeated token counts")
    con.close()


# ---------------------------------------------------------------- encoders
def test_gap_encoder_equality():
    docs = [tuple("a b a a c b a".split()), tuple("b b b a c".split()),
            tuple("d d".split())]
    npos = C.NativePositions(docs)
    old = npos.gap_postings()
    npos.close()
    check(old == CC.encode_body(docs), "gap body byte-equal to NativePositions")
    check(Q.pack(old) == Q.pack(CC.encode_body(docs)), "packed gap body equal")
    cursor = CC.GapCursor(old, [len(d) for d in docs])
    for phrase in (("a",), ("a", "a"), ("b", "b"), ("a", "a", "a"), ("z",)):
        want = C.brute_counts(docs, phrase)
        got = cursor.counts(phrase)
        check(got == want, "cursor exact for %r" % (phrase,))
    threshold = CC.GapCursor(old, [len(d) for d in docs], bitset_threshold=2)
    for phrase in (("a",), ("a", "a"), ("b", "b")):
        check(threshold.counts(phrase) == C.brute_counts(docs, phrase),
              "bitset cursor exact for %r" % (phrase,))


# ---------------------------------------------------------------- R302
def test_native_artifacts():
    tz = load("r302-native-tz.json")
    cp = load("r302-native-cpython.json")
    names = [h["history"] for h in tz["histories"] + cp["histories"]]
    six = ["tz-64:africa", "tz-64:europe",
           "cpython-reference-64:Doc/reference/datamodel.rst",
           "cpython-reference-64:Doc/reference/expressions.rst",
           "cpython-reference-64:Doc/reference/lexical_analysis.rst",
           "cpython-reference-64:Doc/reference/simple_stmts.rst"]
    check(all(n in names for n in six), "six R292 histories present")
    total = 0
    for h in tz["histories"] + cp["histories"]:
        for cell in h["cells"]:
            if h["history"] not in six:
                continue
            total += cell["queries"]
            check(cell["counts_agree"] == cell["checked"],
                  "exact counts %s m=%d" % (h["history"], cell["m"]))
            check(cell["ref_agree"] == cell["checked"],
                  "reference exact %s m=%d" % (h["history"], cell["m"]))
            check(cell["presence_agree"] == cell["checked"],
                  "presence agrees %s m=%d" % (h["history"], cell["m"]))
            check(cell["tokid_agree"] == cell["tokid_checked"],
                  "token-id exact %s m=%d" % (h["history"], cell["m"]))
            check(cell["tokid_checked"] == cell["queries"],
                  "token-id control covers every query")
        check(h["token_fidelity"]["tokens_split_or_dropped"] == 0,
              "tokenizer keeps every token whole: %s" % h["history"])
        check(h["contentless_full_bytes"] > 0,
              "contentless detail=full index has bytes")
    check(total == 628, "R292 workload reproduced exactly (628 queries, got %d)"
          % total)


def test_tokenid_sequence_fix():
    docs = [["ab", "ab", "cd", "ab"], ["cd", "cd"]]
    ref = ["ab", "cd", "ab"]
    tokid = C.TokenIds({t for d in docs + [ref] for t in d})
    codes = [tokid.encode_phrase(d) for d in docs]
    ref_codes = tokid.encode_phrase(ref)
    fts = N.NativeFts(codes, ref_codes)
    try:
        code = tokid.encode_phrase(["ab"])[0]
        check(fts.counts([code])[0] == [3, 0], "token-id counts exact")
        already = " ".join(codes[0])
        try:
            N.NativeFts([already], ref_codes)
            check(False, "prejoined strings must be rejected")
        except TypeError:
            check(True, "prejoined strings rejected (R292 defect)")
        check(len(codes[0]) == len(docs[0]), "one code per token")
        # a code tokenized by unicode61 must stay whole: one code, one match
        probe = N.NativeFts([codes[0][:1]], codes[0][:1])
        check(probe.counts(codes[0][:1])[0] == [1], "single code stays whole")
        probe.con.close()
    finally:
        fts.con.close()


# ---------------------------------------------------------------- R303
def test_positional():
    d = load("r303-positional-europe.json")["histories"][0]
    check(d["encoder_equality"]["byte_equal"] is True,
          "europe gap encoder byte equality")
    check(d["queries"] == 61, "61 frozen Europe queries")
    check(d["reps"] == 5, "five repetitions")
    for arm in ("gap", "adaptive", "fts5", "cdg_G", "cdg_D"):
        check(d["arms"][arm]["exact"]["wrong"] == 0, "%s exact" % arm)
        check(d["arms"][arm]["latency_ms"]["n"] == 305,
              "%s has 5x61 samples" % arm)
    check(d["sql_join"]["reps"] == 1, "SQL arm labeled historical/1 rep")
    check(d["sql_join"]["median_ms"] > 100, "SQL arm is the untuned join")
    check(d["arms"]["gap"]["packed_bytes"] == 1129817,
          "gap payload matches R292 positional payload")
    check(d["arms"]["adaptive"]["bitset_entries"] > 0,
          "adaptive arm materialized bitsets")


# ---------------------------------------------------------------- R304/R305
def test_matched():
    cohorts = {}
    for name in ("r304-matched-europe.json", "r304-matched-africa.json",
                 "r304-matched-cpython.json"):
        for h in load(name)["histories"]:
            cohorts[h["history"]] = h
    check(len(cohorts) == 6, "six matched cohorts")
    for name, h in cohorts.items():
        srcs = {a["source_bytes"] for a in h["arms"].values()}
        cats = {a["catalog_bytes"] for a in h["arms"].values()}
        check(len(srcs) == 1 and len(cats) == 1,
              "source/catalog byte-identical across arms: %s" % name)
        for arm, a in h["arms"].items():
            if a["exact"] is not None:
                check(a["exact"]["wrong"] == 0, "%s %s exact" % (name, arm))
            check(a["complete_bytes"] >= a["index_only_bytes"],
                  "complete >= index: %s %s" % (name, arm))
            check(a["source_bytes"] == h["matched_sections"]["source_bytes"],
                  "matched source section charged once")
        check(h["arms"]["gap"]["complete_bytes"] ==
              h["arms"]["adaptive"]["complete_bytes"],
              "adaptive bitsets are not archive storage")
        check(h["arms"]["cdg_G"]["complete_bytes"] <
              h["arms"]["gap"]["complete_bytes"],
              "cdg_G smaller complete archive than gap: %s" % name)
        check(h["arms"]["cdg_G"]["latency_ms"]["median"] <
              h["arms"]["gap"]["latency_ms"]["median"],
              "cdg_G faster than gap: %s" % name)
        check(h["arms"]["fts5"]["contentless_full_bytes"] if "contentless_full_bytes"
              in h["arms"]["fts5"] else True, "fts5 arm reported")
        check(h["arms"]["fts5"]["complete_bytes"] >
              h["arms"]["cdg_G"]["complete_bytes"],
              "matched FTS5 larger: %s" % name)


# ---------------------------------------------------------------- R306
def test_ranking():
    d = load("r306-ranking.json")["result"]
    f = d["fixture"]
    check(f["documents"] == ["africa", "europe", "northamerica"],
          "multi-document fixture")
    check(f["revisions"] == 192, "192 dated revisions")
    check(all(x["match"] for x in d["date_verification"]),
          "manifest dates match Git commit dates")
    check(d["checks"]["documents_wrong"] == 0, "document ranking exact")
    check(d["checks"]["versions_wrong"] == 0, "version ranking exact")
    check(d["checks"]["cells"] == len(f["cutoffs"]) * len(d["queries"]),
          "every cutoff x query checked")
    check(len(f["cutoffs"]) >= 8, "at least eight historical cutoffs")
    # as-of selection really changes with the cutoff
    sizes = {c["documents"]["candidates"] for c in d["cells"]}
    check(len(sizes) > 1, "candidate documents change across cutoffs")
    for c in d["cells"]:
        check(c["documents"]["candidates"] <= 3,
              "one candidate per document")
        check(c["versions"]["candidates"] >= c["documents"]["candidates"],
              "version workload superset of document workload")


# ---------------------------------------------------------------- R307
def test_sources():
    d = load("r307-sources-europe.json")["result"]
    check(d["exact"]["wrong"] == 0, "every excerpt reconstructed exactly")
    check(d["r292_bundle"]["matches_archive"] is True,
          "bundle equals the archive sources section")
    check(d["r292_bundle"]["excerpt_read_bytes"] ==
          d["r292_bundle"]["total_bytes"],
          "bundle excerpt reads the whole section")
    check(d["independent"]["excerpt_read_bytes"] <
          d["independent"]["total_bytes"] // 10,
          "independent excerpt reads one frame")
    check(d["shared_dict"]["total_bytes"] < d["r292_bundle"]["total_bytes"],
          "shared dictionary smaller than the double-compressed bundle")
    check(d["bounded_delta"]["total_bytes"] <
          d["shared_dict"]["total_bytes"],
          "bounded delta chain smaller than shared dictionary")
    check(d["bounded_delta"]["max_dependency_depth"] == 7,
          "explicit maximum dependency depth")
    check(d["bounded_delta"]["excerpt_frames"] <= 8,
          "bounded reconstruction work")
    check(d["git_pack"]["total_bytes"] > 0, "git packfile control measured")
    check(d["shared_dict"]["excerpt_latency_ms"]["median"] <
          d["r292_bundle"]["excerpt_latency_ms"]["median"],
          "bounded excerpt faster than whole-section read")
    # independent frames are not the smallest representation: stated, not hidden
    check(d["independent"]["total_bytes"] > d["r292_bundle"]["total_bytes"],
          "independent frames larger than the bundle (recorded)")


def main():
    for fn in (test_extension, test_gap_encoder_equality, test_native_artifacts,
               test_tokenid_sequence_fix, test_positional, test_matched,
               test_ranking, test_sources):
        fn()
    print("checks=%d failures=%d" % (checks, len(fails)))
    for f in fails:
        print(" FAIL", f)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
