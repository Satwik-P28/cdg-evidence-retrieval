"""R302: native FTS5 exact phrase counts from ``xInstCount``.

The R292 control counted ``highlight()`` markers, which merges overlapping
instances (five consecutive ``a`` tokens contain four overlapping instances of
``a a`` but only one marked range).  This module replaces that with the native
auxiliary function in ``experiments/round-300/phrasecount.c``:

    SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH '"a a"'

``phrase_count`` returns ``xInstCount`` for the current row, so overlapping
instances are counted, child-only phrases are counted, absent phrases return no
row, and a single quoted phrase never becomes a boolean presence test.

Index: contentless (``content=''``) with ``detail=full`` so the instance table
is retained while the document text is not.  One row per revision (rowid
``i + 1``) and one for the reference (rowid ``V + 1``), the same explicit domain
as R292.  Counts are checked against ``common292.Oracle`` (bisected positions)
and ``common292.brute_counts`` on small documents; every query is checked.

The token-ID control is repaired here too: R292 encoded a document to one
space-separated string and then ``FtsControl`` joined it again, inserting a
space between every character.  ``NativeFts`` accepts a token *sequence* and
joins it exactly once.

Usage::

    python native302.py OUT.json [--histories tz-64] [--only europe,africa]
                        [--lengths 1,2,3,4,8,16]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for _p in (HERE.parent / "round-292", HERE.parent / "round-290",
           HERE.parent / "round-268", HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common292 as C  # noqa: E402

EXT = HERE / "phrasecount.so"
TOKENIZE = "unicode61 tokenchars '_'"
CONTENTLESS_FULL = ("CREATE VIRTUAL TABLE fts USING fts5(body, content='', "
                    'detail=full, tokenize="%s")' % TOKENIZE)


def load_extension(con):
    con.enable_load_extension(True)
    con.load_extension(str(EXT))
    con.enable_load_extension(False)


class NativeFts:
    """Contentless FTS5 index with exact ``xInstCount`` phrase counts."""

    def __init__(self, docs, reference, workdir=None, tag="native"):
        self.V = len(docs)
        self.ref_rowid = self.V + 1
        # A token sequence is joined exactly once.  Passing an already joined
        # string is the R292 defect, so a str is rejected here.
        texts = []
        for d in list(docs) + [reference]:
            if isinstance(d, str):
                raise TypeError("pass a token sequence, not a prejoined string")
            texts.append(" ".join(d))
        self.tokens_in = docs
        path = Path(workdir or tempfile.mkdtemp()) / ("%s.db" % tag)
        if path.exists():
            path.unlink()
        self.path = path
        con = sqlite3.connect(str(path))
        load_extension(con)
        con.execute(CONTENTLESS_FULL)
        t0 = time.perf_counter()
        con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)",
                        [(i + 1, t) for i, t in enumerate(texts)])
        con.commit()
        con.execute("INSERT INTO fts(fts) VALUES('optimize')")
        con.commit()
        self.build_seconds = time.perf_counter() - t0
        self.bytes = path.stat().st_size
        self.con = con
        self._check_domain()

    def _check_domain(self):
        # contentless tables cannot return rowids unless they were supplied,
        # which they were; a row outside 1..V+1 is a hard error, never folded.
        got = [r[0] for r in self.con.execute("SELECT rowid FROM fts")]
        if sorted(got) != list(range(1, self.V + 2)):
            raise ValueError("FTS5 row domain is not 1..V+1: %r" % got[:5])

    @staticmethod
    def match_expr(phrase):
        return '"' + " ".join(phrase) + '"'

    def counts(self, phrase):
        """Exact instance counts per version, plus the reference count."""
        rows = self.con.execute(
            "SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH ?",
            (self.match_expr(phrase),)).fetchall()
        out = [0] * self.V
        ref = 0
        for rid, n in rows:
            if rid == self.ref_rowid:
                ref = n
            elif 1 <= rid <= self.V:
                out[rid - 1] = n
            else:
                raise ValueError("row id %r outside the declared domain" % (rid,))
        return out, ref

    def token_fidelity(self, vocab):
        """Does unicode61 keep each distinct token whole, exactly once?"""
        con = sqlite3.connect(":memory:")
        load_extension(con)
        con.execute(CONTENTLESS_FULL)
        toks = sorted(vocab)
        con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)",
                        [(i + 1, t) for i, t in enumerate(toks)])
        con.commit()
        bad = []
        for i, t in enumerate(toks):
            rows = con.execute(
                "SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH ?",
                ('"%s"' % t,)).fetchall()
            if [r[0] for r in rows] != [i + 1] or rows[0][1] != 1:
                bad.append(t)
        con.close()
        return {"vocabulary": len(toks), "tokens_split_or_dropped": len(bad),
                "examples": bad[:10]}


def measure(hist, lengths, per_bucket, tokenid=True, workdir=None):
    docs = [v["tokens"] for v in hist["versions"]]
    reference = hist["reference_tokens"]
    oracle = C.Oracle(docs + [reference])
    plans = {m: C.query_set(hist, m, per_bucket=per_bucket) for m in lengths}

    tokid = None
    id_fts = None
    if tokenid:
        vocab = {t for d in docs + [reference] for t in d}
        for items in plans.values():
            for item in items:
                vocab.update(item["phrase"])
        tokid = C.TokenIds(vocab)
        # token sequences, joined once by NativeFts
        id_docs = [tokid.encode_phrase(d) for d in docs]
        id_ref = tokid.encode_phrase(reference)
        id_fts = NativeFts(id_docs, id_ref, workdir, "tid")

    fts = NativeFts(docs, reference, workdir, "native")
    fidelity = fts.token_fidelity({t for d in docs for t in d})

    rows = []
    for m in lengths:
        qs = plans[m]
        cell = {"m": m, "queries": len(qs),
                "labels": {lab: sum(1 for q in qs if q["label"] == lab)
                           for lab in ("plan", "overlap", "repeat", "child_only")},
                "checked": 0, "presence_agree": 0, "counts_agree": 0,
                "ref_agree": 0, "instances": 0, "oracle_instances": 0,
                "brute_checked": 0, "brute_agree": 0,
                "tokid_checked": 0, "tokid_agree": 0}
        t_counts, t_presence, t_tokid = [], [], []
        for item in qs:
            phrase = item["phrase"]
            want = oracle.counts(phrase)
            want_versions = [c for c in want[:-1]]
            cell["oracle_instances"] += sum(want_versions)

            t0 = time.perf_counter()
            got, got_ref = fts.counts(phrase)
            t_counts.append((time.perf_counter() - t0) * 1000.0)
            cell["checked"] += 1
            cell["counts_agree"] += int(got == want_versions)
            cell["ref_agree"] += int(got_ref == want[-1])
            cell["instances"] += sum(got)
            cell["presence_agree"] += int(
                [i for i, c in enumerate(want_versions) if c] ==
                [i for i, c in enumerate(got) if c])
            if len(phrase) <= 4 and sum(len(d) for d in docs) < 4000:
                cell["brute_checked"] += 1
                cell["brute_agree"] += int(
                    C.brute_counts(docs, phrase) == got)

            if id_fts is not None:
                codes = tokid.encode_phrase(phrase)
                t0 = time.perf_counter()
                got2, ref2 = id_fts.counts(codes)
                t_tokid.append((time.perf_counter() - t0) * 1000.0)
                cell["tokid_checked"] += 1
                cell["tokid_agree"] += int(got2 == want_versions and
                                           ref2 == want[-1])

            t0 = time.perf_counter()
            got, _ = fts.counts(phrase)
            t_presence.append((time.perf_counter() - t0) * 1000.0)
        cell["counts_ms"] = C.qstats(t_counts)
        cell["presence_ms"] = C.qstats(t_presence)
        cell["tokid_ms"] = C.qstats(t_tokid)
        rows.append(cell)
        print("   m=%-2d q=%-3d counts %d/%d ref %d/%d tokid %d/%d "
              "presence %d/%d"
              % (m, len(qs), cell["counts_agree"], cell["checked"],
                 cell["ref_agree"], cell["checked"], cell["tokid_agree"],
                 cell["tokid_checked"], cell["presence_agree"],
                 cell["checked"]), flush=True)

    out = {
        "history": hist["name"],
        "versions": len(docs),
        "reference_tokens": len(reference),
        "contentless_full_bytes": fts.bytes,
        "contentless_full_build_seconds": fts.build_seconds,
        "tokenid_bytes": id_fts.bytes if id_fts else None,
        "tokenid_dictionary_bytes": tokid.dictionary_bytes if tokid else None,
        "token_fidelity": fidelity,
        "cells": rows,
    }
    fts.con.close()
    if id_fts:
        id_fts.con.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--only", default="")
    ap.add_argument("--lengths", default="1,2,3,4,8,16")
    ap.add_argument("--per-bucket", type=int, default=3)
    args = ap.parse_args()
    if not EXT.exists():
        raise SystemExit("compile phrasecount.c to %s first" % EXT)
    only = [x for x in args.only.split(",") if x]
    lengths = [int(x) for x in args.lengths.split(",")]
    hists = C.load(args.histories, only=only or None)
    out = {"provenance": "experiments/round-302/native302.py; contentless FTS5 "
                         "detail=full; phrase_count returns xInstCount; token "
                         "sequences joined exactly once; sizes = db bytes after "
                         "'optimize'",
           "supersedes": "experiments/round-292/baseline292.py counts() via "
                         "highlight(), retained unchanged",
           "histories": []}
    with tempfile.TemporaryDirectory() as tmp:
        for h in hists:
            print("  [r302] %s versions=%d ref=%d"
                  % (h["name"], len(h["versions"]), len(h["reference_tokens"])),
                  flush=True)
            out["histories"].append(measure(h, lengths, args.per_bucket,
                                            workdir=tmp))
    path = C.write_json(args.out, out)
    total_q = sum(c["queries"] for h in out["histories"] for c in h["cells"])
    total_ok = sum(c["counts_agree"] for h in out["histories"] for c in h["cells"])
    print("wrote", path, path.stat().st_size, "bytes; queries", total_q,
          "exact", total_ok)


if __name__ == "__main__":
    main()
