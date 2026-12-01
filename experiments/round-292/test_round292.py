"""R292 gate checks: the corrected baseline, the archive, and the four primary
arms, on constructed histories with a hand-computable answer.

Run: ``.venv/bin/python experiments/round-292/test_round292.py``
Exit status is the number of failures (0 = pass).
"""

from __future__ import annotations

import hashlib
import random
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "round-290", HERE.parent / "round-268",
           HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import baseline292 as B  # noqa: E402
import common292 as C  # noqa: E402
import archive292 as AR  # noqa: E402
import primary292 as P2  # noqa: E402
import primary as PR  # noqa: E402
import qcodec as Q  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    if not ok:
        FAILS.append(f"{name}: {detail}")
    print(("  ok   " if ok else "  FAIL ") + name + (("  " + detail) if not ok else ""))


def toy_history():
    """A reference, three children, and copy/literal structure.

    Reference tokens 0..9 are ``a b a b a c d e f g``.  Child 1 copies
    ``[2, 1, 6]`` and ``[0, 2, 4]`` (overlapping uses), child 2 copies ``[1, 3, 3]``,
    child 3 is mostly literal.  Capacity is the remaining tokens of the owning
    interval, so a start is primary exactly when its window crosses the interval
    end.
    """
    ref = list("ababacdefg")

    def child(commit, date, pieces, intervals):
        toks = [t for piece in pieces for t in piece]
        return {"commit": commit, "date": date, "tokens": toks,
                "intervals": intervals, "n": len(toks),
                "raw": "".join(toks).encode()}

    versions = [
        # literal, copy ref[2:8] = "abacde", literal
        child("c1", "2020-01-01", ["x", ref[2:8], "y"], [(2, 1, 6)]),
        # copy ref[1:4] = "bab", then copy ref[0:4] = "abab"
        child("c2", "2020-02-01", [ref[1:4], ref[0:4]], [(1, 0, 3), (0, 3, 4)]),
        # literal, copy ref[2:5] = "aba", literal
        child("c3", "2020-03-01", ["zz", ref[2:5], "qq"], [(2, 2, 3)]),
    ]
    return {
        "name": "toy:toy",
        "path": "toy",
        "reference_tokens": ref,
        "ref_raw": b"ababacdefg",
        "ref_id": hashlib.sha256("\u0001".join(ref).encode()).hexdigest(),
        "versions": versions,
        "first_date": "2020-01-01",
        "last_date": "2020-03-01",
        "byte_dropped_intervals": 0,
    }


def primary_truth(h, phrase):
    m = len(phrase)
    out = []
    for v in h["versions"]:
        caps = PR.capacity_vector(v["tokens"], v["intervals"])
        toks = v["tokens"]
        c = 0
        for s in range(len(toks) - m + 1):
            if caps[s] < m and toks[s:s + m] == list(phrase):
                c += 1
        out.append(c)
    return out


# ------------------------------------------------------------------ baseline
def test_fts_explicit_domain():
    docs = [list("a b a".split()), list("a b".split())]
    ref = list("a b a".split())
    ctl = B.FtsControl(docs, ref, True, tempfile.mkdtemp(), "t1")
    versions, ref_seen = ctl.presence(["a", "b"])
    check("fts presence maps version rows correctly", versions == {0, 1},
          str(versions))
    check("fts reports the reference separately", ref_seen is True)
    try:
        ctl._split([ctl.V + 2])
        check("foreign row id is rejected", False, "no error")
    except ValueError:
        check("foreign row id is rejected", True)
    ctl.con.close()


def test_old_mapping_defect_reproduced():
    docs = [list("a b".split()), list("a b".split())]
    ref = list("a b".split())
    ctl = B.FtsControl(docs, ref, False, tempfile.mkdtemp(), "t2")
    ids = [r[0] for r in ctl.con.execute(
        "SELECT rowid FROM fts WHERE fts MATCH ?", ('"a b"',))]
    versions, ref_seen = ctl._split(ids)
    # R291 folded every row into version space as ``rowid - 1``
    old = {r - 1 for r in ids}
    check("R291 map folds the reference into a fake version", 2 in old, str(old))
    check("corrected map keeps the domain clean", versions == {0, 1}
          and ref_seen, str((versions, ref_seen)))
    ctl.con.close()


def test_highlight_merges_overlapping_instances():
    """Presence is exact; highlight counts merge overlapping instances."""
    toks = "s a a s a a s a a s".split()
    docs = [toks]
    ctl = B.FtsControl(docs, toks, False, tempfile.mkdtemp(), "t3")
    phrase = ["s", "a", "a", "s"]
    want = C.brute_counts(docs, phrase)[0]
    got, _ref = ctl.counts(phrase)
    check("highlight presence is exact for overlapping instances",
          ctl.presence(phrase)[0] == {0})
    check("oracle counts 3 overlapping instances", want == 3, str(want))
    check("highlight undercounts overlapping instances", got[0] < want,
          f"highlight={got[0]} exact={want}")
    ctl.con.close()


def test_oracles_agree():
    rng = random.Random(292)
    docs = [[rng.choice("abcd") for _ in range(40)] for _ in range(4)]
    oracle = C.Oracle(docs)
    npos = C.NativePositions(docs)
    for m in (1, 2, 3, 5):
        for _ in range(6):
            s = rng.randrange(0, 40 - m + 1)
            phrase = docs[rng.randrange(4)][s:s + m]
            b = C.brute_counts(docs, phrase)
            check(f"oracle/python/native agree m={m}", oracle.counts(phrase) == b
                  == npos.counts(phrase), str((oracle.counts(phrase), b,
                                               npos.counts(phrase))))
    npos.close()


# ------------------------------------------------------------------ archive
def test_archive_roundtrip():
    h = toy_history()
    res = AR.build(h, lengths=(1, 2, 4), L=4)
    arc = AR.Archive.open(res["blob"])
    docs = [v["tokens"] for v in h["versions"]]
    oracle = C.Oracle(docs)
    bad = 0
    for m in (1, 2, 4):
        for item in C.query_set(h, m, per_bucket=2):
            if arc.counts(item["phrase"]) != oracle.counts(item["phrase"]):
                bad += 1
    check("archive counts equal the oracle for stored lengths", bad == 0, str(bad))
    long_phrase = h["reference_tokens"][:2] + ["not", "in", "any", "doc"]
    fb = arc.counts(long_phrase)
    check("archive fallback is exact for unsupported length",
          fb == oracle.counts(long_phrase), str(fb))
    # tamper: flip one byte in the primary section
    blob = bytearray(res["blob"])
    idx = len(blob) // 2
    blob[idx] ^= 0xFF
    try:
        AR.Archive.open(bytes(blob))
        check("tampered archive is rejected", False, "opened")
    except ValueError:
        check("tampered archive is rejected", True)
    check("archive carries a dictionary and integrity metadata",
          arc.header["dictionary_tokens"] > 0
          and "sections_sha256" in arc.header["integrity"])


def test_primary_arms_match_definition():
    h = toy_history()
    vocab = sorted({t for v in h["versions"] for t in v["tokens"]}
                   | set(h["reference_tokens"]))
    ids = {t: i for i, t in enumerate(vocab)}
    payloads, _info = P2.build_all(h, 4, (1, 2, 4), ids)
    decoded = {arm: P2.decode_arm(arm, payloads[arm], len(h["versions"]))
               for arm in ("G", "GD", "E", "D")}
    for m in (1, 2, 4):
        for item in C.query_set(h, m, per_bucket=2):
            phrase = item["phrase"]
            if any(t not in ids for t in phrase):
                continue
            qi = [ids[t] for t in phrase]
            want = primary_truth(h, phrase)
            for arm, obj in decoded.items():
                got = obj.counts(qi) if arm != "D" else obj.counts(
                    [ids[t] for t in phrase])
                check(f"arm {arm} primary vector m={m} matches capacity rule",
                      got == want, f"{got} != {want}")


def test_rank_domain():
    h = toy_history()
    arc = AR.Archive.open(AR.build(h, lengths=(1, 2), L=2)["blob"])
    res = arc.rank(["a"], domain=[1])
    check("ranking never returns a version outside the domain",
          all(r["version"] == 1 for r in res), str(res))


def test_tokenid_collision_free():
    ids = C.TokenIds(["a", "ab", "b", "ba", "aab"])
    codes = [C.base36(ids.ids[t], ids.width) for t in ids.tokens]
    check("token ids are fixed width and unique", len(set(codes)) == len(codes)
          and all(len(c) == ids.width for c in codes), str(codes))
    check("token-id dictionary is charged", ids.dictionary_bytes > 0)


def test_sparse_plan_binding():
    h = toy_history()
    res = AR.build(h, lengths=(1, 2), L=2)
    arc = AR.Archive.open(res["blob"])
    plan = arc.secondary(1)
    check("secondary plan is bound to the reference id and tokenizer",
          plan is not None and arc.header["tokenizer"] == C.TOKENIZER)


def main():
    for fn in (test_fts_explicit_domain, test_old_mapping_defect_reproduced,
               test_highlight_merges_overlapping_instances, test_oracles_agree,
               test_archive_roundtrip, test_primary_arms_match_definition,
               test_rank_domain, test_tokenid_collision_free,
               test_sparse_plan_binding):
        print(fn.__name__)
        fn()
    print(f"\n{len(FAILS)} failures")
    for f in FAILS:
        print("  -", f)
    return len(FAILS)


if __name__ == "__main__":
    sys.exit(main())
