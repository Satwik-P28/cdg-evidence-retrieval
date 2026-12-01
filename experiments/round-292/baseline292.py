"""R292: corrected FTS5 baseline with an explicit version domain.

The R291 control (``experiments/round-290/fts5_control.py``) inserted the
reference document *after* the revisions and then mapped every returned row to
``rowid - 1``.  The reference therefore occupied rowid ``V + 1``, which that map
reports as version ``V`` - a version that does not exist - and every
reference-positive query became a version-set disagreement even though the
tokenizer was faithful.  The contentful arm kept ``version = -1`` in the result
set, which no version domain contains.  Both raw artifacts report exactly two
agreements per phrase length: the two reference-absent queries of that length.

This module replaces the mapping and the comparison:

* explicit row ids.  Revision ``i`` is rowid ``i + 1``, the reference is rowid
  ``V + 1``; the requested version domain is exactly ``1 .. V`` and any row
  outside ``{1 .. V + 1}`` is an error, never silently folded.
* identical domains in every arm.
* exact count vectors, not presence sets.  The contentful arm reads per-document
  phrase instance counts through FTS5's own ``highlight()`` (its internal
  instance counter); a SQLite positional self-join and a Python position oracle
  provide two independent exact counts.
* phrase lengths 1, 2, 3, 4, 8 and 16, with self-overlapping phrases, repeated
  tokens, absent phrases and phrases that occur only in child revisions.
* a token-id control: the same documents re-encoded as fixed-width base-36
  token codes, with its dictionary and query-translation cost charged.

Tokenizer semantics are unchanged (``unicode61 tokenchars '_'`` over text that is
already the project's token sequence, so the only remaining question is whether
unicode61 keeps each token whole - checked per distinct token).

Usage::

    python baseline292.py corrected OUT.json [--histories tz-64] [--only africa]

The original incorrect artifact ``research/round-290/raw/r291-fts5-control.json``
is left untouched; this module writes a new artifact next to it.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import common292 as C
import qcodec as Q

TOKENIZE = "unicode61 tokenchars '_'"
CONTENTLESS = ("CREATE VIRTUAL TABLE fts USING fts5("
               'body, tokenize="%s", content=\'\')' % TOKENIZE)
CONTENTFUL = ("CREATE VIRTUAL TABLE fts USING fts5("
              'version UNINDEXED, body, tokenize="%s")' % TOKENIZE)
LO, HI = "\x01", "\x02"


def match_expr(phrase):
    return '"' + " ".join(phrase) + '"'


class FtsControl:
    """One FTS5 index over one version domain, with explicit row identity."""

    def __init__(self, docs, reference, contentless, workdir=None, tag="idx"):
        self.V = len(docs)
        self.ref_rowid = self.V + 1
        self.contentless = contentless
        self.texts = [" ".join(t) for t in docs] + [" ".join(reference)]
        self.docs = docs
        path = Path(workdir or tempfile.mkdtemp()) / f"{tag}.db"
        if path.exists():
            path.unlink()
        self.path = path
        con = sqlite3.connect(str(path))
        con.execute(CONTENTLESS if contentless else CONTENTFUL)
        t0 = time.perf_counter()
        if contentless:
            con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)",
                            [(i + 1, t) for i, t in enumerate(self.texts)])
        else:
            con.executemany("INSERT INTO fts(rowid, version, body) VALUES (?,?,?)",
                            [(i + 1, "v%d" % i if i < self.V else "reference", t)
                             for i, t in enumerate(self.texts)])
        con.commit()
        con.execute("INSERT INTO fts(fts) VALUES('optimize')")
        con.commit()
        con.close()
        self.build_seconds = time.perf_counter() - t0
        self.bytes = path.stat().st_size
        self.con = sqlite3.connect(str(path))
        self._check_domain()

    # -- identity ---------------------------------------------------------
    def _split(self, rowids):
        """``(versions, reference_seen)``; any foreign row id is a hard error."""
        versions = set()
        ref = False
        for r in rowids:
            if r == self.ref_rowid:
                ref = True
            elif 1 <= r <= self.V:
                versions.add(r - 1)
            else:
                raise ValueError("row id %r outside the declared version domain "
                                 "1..%d and reference %d" % (r, self.V,
                                                             self.ref_rowid))
        return versions, ref

    def _check_domain(self):
        """The stored rows are exactly ``1 .. V + 1`` with the expected labels."""
        got = [r[0] for r in self.con.execute("SELECT rowid FROM fts ORDER BY rowid")]
        if got != list(range(1, self.V + 2)):
            raise ValueError("row id domain is not 1..V+1")
        if not self.contentless:
            bad = self.con.execute(
                "SELECT count(*) FROM fts WHERE rowid<=? AND version!=('v'||(rowid-1))",
                (self.V,)).fetchone()[0]
            if bad:
                raise ValueError("version label does not match the explicit row id")

    # -- queries ----------------------------------------------------------
    def presence(self, phrase):
        rows = self.con.execute("SELECT rowid FROM fts WHERE fts MATCH ?",
                                (match_expr(phrase),)).fetchall()
        return self._split([r[0] for r in rows])

    def counts(self, phrase):
        """Exact instance counts per version and for the reference.

        FTS5 has no SQL function that returns a phrase frequency, but
        ``highlight`` marks every instance using the same instance counter, so
        counting markers is exact.  The reference is returned separately and
        never folded into the version domain.
        """
        if self.contentless:
            raise ValueError("contentless FTS5 has no content for highlight()")
        rows = self.con.execute(
            "SELECT rowid, highlight(fts, 1, char(1), char(2)) FROM fts "
            "WHERE fts MATCH ?", (match_expr(phrase),)).fetchall()
        out = [0] * self.V
        ref = 0
        for rid, text in rows:
            n = text.count(LO)
            if text.count(HI) != n:
                raise ValueError("unbalanced highlight markers")
            if rid == self.ref_rowid:
                ref = n
            else:
                out[rid - 1] = n
        return out, ref

    def token_fidelity(self, vocab):
        """Does unicode61 keep every distinct token whole?

        One document per distinct token; a token that the tokenizer split (or
        dropped) either fails to match itself or highlights more than once.
        """
        con = sqlite3.connect(":memory:")
        con.execute(CONTENTFUL)
        toks = sorted(vocab)
        con.executemany("INSERT INTO fts(rowid, version, body) VALUES (?,?,?)",
                        [(i + 1, "t%d" % i, t) for i, t in enumerate(toks)])
        con.commit()
        bad = []
        for i, t in enumerate(toks):
            rows = con.execute(
                "SELECT rowid, highlight(fts, 1, char(1), char(2)) FROM fts "
                "WHERE fts MATCH ?", ('"%s"' % t,)).fetchall()
            if [r[0] for r in rows] != [i + 1] or rows[0][1].count(LO) != 1:
                bad.append(t)
        con.close()
        return {"vocabulary": len(toks), "tokens_split_or_dropped": len(bad),
                "examples": bad[:10]}


def measure_history(hist, lengths, per_bucket, tokenid=True, workdir=None):
    docs = [v["tokens"] for v in hist["versions"]]
    reference = hist["reference_tokens"]
    oracle = C.Oracle(docs + [reference])
    npos = C.NativePositions(docs + [reference])
    plans = {m: C.query_set(hist, m, per_bucket=per_bucket) for m in lengths}
    if tokenid:
        # the token-id dictionary must also cover query-only terms (absent
        # phrases contain a synthetic token), so it is built after the plan
        vocab = {t for d in docs + [reference] for t in d}
        for items in plans.values():
            for item in items:
                vocab.update(item["phrase"])
        tokid = C.TokenIds(vocab)
    else:
        tokid = None

    contentless = FtsControl(docs, reference, True, workdir, "cl")
    contentful = FtsControl(docs, reference, False, workdir, "cf")
    id_fts = None
    if tokid:
        id_docs = [tokid.encode_doc(d) for d in docs]
        id_ref = tokid.encode_doc(reference)
        id_fts = FtsControl(id_docs, id_ref, True, workdir, "tid")

    fidelity = contentful.token_fidelity({t for d in docs for t in d})
    rows = []
    for m in lengths:
        qs = plans[m]
        cell = {"m": m, "queries": len(qs),
                "labels": {lab: sum(1 for q in qs if q["label"] == lab)
                           for lab in ("plan", "overlap", "repeat", "child_only")},
                "checked": 0, "presence_agree": 0, "ref_agree": 0,
                "counts_agree": 0, "ref_count_agree": 0, "counts_instances": 0,
                "tokid_presence_agree": 0, "tokid_checked": 0,
                "old_mapping_agree": 0, "old_mapping_ref_false": 0,
                "oracle_instances": 0, "counts_absent_agree": 0}
        t_presence, t_counts, t_tokid, t_oracle, t_native = [], [], [], [], []
        for item in qs:
            phrase = item["phrase"]
            want = oracle.counts(phrase)
            # want[-1] is the reference document; the version domain is want[:-1]
            want_versions = {k for k, c in enumerate(want[:-1]) if c}
            ref_hit = want[-1] > 0
            cell["oracle_instances"] += sum(want[:-1])

            t0 = time.perf_counter()
            got_versions, got_ref = contentless.presence(phrase)
            t_presence.append(time.perf_counter() - t0)
            cell["checked"] += 1
            cell["presence_agree"] += int(got_versions == want_versions)
            cell["ref_agree"] += int(got_ref == ref_hit)
            # the R291 mapping, replayed on the corrected index
            old_versions = {r - 1 for r in [k + 1 for k in got_versions] +
                            ([contentless.ref_rowid] if got_ref else [])}
            cell["old_mapping_agree"] += int(old_versions == want_versions)
            cell["old_mapping_ref_false"] += int(ref_hit and got_ref)

            t0 = time.perf_counter()
            got_counts, got_ref_count = contentful.counts(phrase)
            t_counts.append(time.perf_counter() - t0)
            cell["counts_agree"] += int(got_counts == want[:-1])
            cell["ref_count_agree"] += int(got_ref_count == want[-1])
            cell["counts_instances"] += sum(got_counts)
            cell["counts_absent_agree"] += int(
                (not any(want[:-1])) == (not any(got_counts)))

            native = npos.counts(phrase)
            if native != want:
                raise AssertionError("native positional oracle disagrees: %r"
                                     % (phrase,))
            if id_fts is not None:
                codes = tokid.encode_phrase(phrase)
                t0 = time.perf_counter()
                v2, r2 = id_fts.presence(codes)
                t_tokid.append(time.perf_counter() - t0)
                cell["tokid_checked"] += 1
                cell["tokid_presence_agree"] += int(v2 == want_versions and r2 == ref_hit)

            t0 = time.perf_counter()
            oracle.counts(phrase)
            t_oracle.append(time.perf_counter() - t0)
            t0 = time.perf_counter()
            npos.counts(phrase)
            t_native.append(time.perf_counter() - t0)
        cell["fts_presence_ms"] = C.qstats([x * 1000 for x in t_presence])
        cell["fts_counts_ms"] = C.qstats([x * 1000 for x in t_counts])
        cell["tokid_ms"] = C.qstats([x * 1000 for x in t_tokid])
        cell["oracle_ms"] = C.qstats([x * 1000 for x in t_oracle])
        cell["native_ms"] = C.qstats([x * 1000 for x in t_native])
        rows.append(cell)
        print("   m=%-2d q=%-3d presence %d/%d counts %d/%d old-map %d/%d ref %d"
              % (m, len(qs), cell["presence_agree"], cell["checked"],
                 cell["counts_agree"], cell["checked"], cell["old_mapping_agree"],
                 cell["checked"], cell["ref_agree"]), flush=True)

    source_bytes = sum(len(Q.pack(v["raw"])) for v in hist["versions"])
    source_bytes += len(Q.pack(hist["ref_raw"]))
    out = {
        "history": hist["name"],
        "versions": len(docs),
        "reference_tokens": len(reference),
        "source_bytes": source_bytes,
        "contentless_bytes": contentless.bytes,
        "contentful_bytes": contentful.bytes,
        "tokenid_bytes": id_fts.bytes if id_fts else None,
        "tokenid_dictionary_bytes": tokid.dictionary_bytes if tokid else None,
        "tokenid_width": tokid.width if tokid else None,
        "positions": npos.positions,
        "positional_gap_bytes": len(Q.pack(npos.gap_postings())),
        "build_seconds": {"contentless": contentless.build_seconds,
                          "contentful": contentful.build_seconds},
        "token_fidelity": fidelity,
        "cells": rows,
    }
    contentless.con.close()
    contentful.con.close()
    if id_fts:
        id_fts.con.close()
    npos.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--histories", default="tz-64")
    ap.add_argument("--only", default="")
    ap.add_argument("--lengths", default="1,2,3,4,8,16")
    ap.add_argument("--per-bucket", type=int, default=3)
    ap.add_argument("--no-tokenid", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    only = [x for x in args.only.split(",") if x]
    lengths = [int(x) for x in args.lengths.split(",")]
    hists = C.load(args.histories, only=only or None)
    if args.limit:
        hists = hists[:args.limit]
    with tempfile.TemporaryDirectory() as tmp:
        out = {"provenance": "experiments/round-292/baseline292.py; explicit row "
                             "ids (revision i -> rowid i+1, reference -> V+1); "
                             "identical version domain 1..V in every arm; exact "
                             "count vectors; sizes = file bytes after 'optimize'",
               "supersedes": "research/round-290/raw/r291-fts5-control.json "
                             "(kept unchanged; its mapping folded the reference "
                             "row into version V)",
               "tokenizer_control": TOKENIZE,
               "namespaced": True,
               "histories": []}
        for h in hists:
            print("  [r292] %s versions=%d ref=%d" % (h["name"],
                                                      len(h["versions"]),
                                                      len(h["reference_tokens"])),
                  flush=True)
            out["histories"].append(measure_history(
                h, lengths, args.per_bucket, not args.no_tokenid, tmp))
    path = C.write_json(args.out, out)
    print("wrote", path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
