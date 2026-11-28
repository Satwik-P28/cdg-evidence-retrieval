"""R206 Stage 4: historical evidence drift on real first-parent Git ancestry.

Compares three resolutions of the same historical query at a real commit cutoff:

  A  current-only      the ranking computed on the latest document state
  B  historical        the ranking computed at the cutoff, with each hit
                       resolved to the revision that was active at the cutoff
  C  independent       a second, independently rebuilt native active index at
     oracle            the cutoff, used only to check B

The evidence-span extraction rule is the frozen R138 rule (first non-empty line
containing an exact casefolded phrase under word boundaries). Queries are
lexical probes selected deterministically from the vocabulary of the *first*
cutoff, so they are source-derived synthetic probes, never observed user
queries and never relevance labels.

Nothing here reconstructs a popularity or relevance signal. The measurement
answers one narrow question: if an evidence citation is replayed against the
current corpus instead of the historical revision, how often does the cited
line still exist?
"""
import argparse, collections, json, re, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import corpus
import heldout_archive as h
import rank_replay as rr

SALT = "CDG-R206-drift-v1|"


def plan_queries(ref):
    ref.execute("CREATE VIRTUAL TABLE temp.v USING fts5vocab(main,fulltext,'row')")
    rows = ref.execute("SELECT term,doc FROM temp.v WHERE doc>=2").fetchall()
    ref.execute("DROP TABLE temp.v")
    key = lambda s: h.sha((SALT + s).encode())
    queries = []
    for lo, hi in ((2, 10), (11, 100), (101, 10 ** 12)):
        words = sorted((t for t, df in rows if lo <= df <= hi), key=key)[:16]
        queries.extend([((t,), "AND") for t in words])
    terms = [p[0] for p, _ in queries]
    for i in range(min(8, len(terms) // 2)):
        a, b = terms[i], terms[-1 - i]
        if a != b:
            queries.extend([((a, b), "AND"), ((a, b), "OR")])
    return queries


def quote_span(raw, phrases):
    """Frozen R138 extraction rule; deterministic, not a relevance label."""
    lines = raw.split(b"\n")
    for line in lines:
        if line and any(re.search(r"(?<!\w)" + re.escape(p.casefold()) + r"(?!\w)",
                                   line.decode("utf8").casefold()) for p in phrases):
            return line, True
    return next((l for l in lines if l), b""), False


def df_of(ref, phrases, op):
    quoted = rr.expression(phrases, op)
    return ref.execute("SELECT count(*) FROM fulltext WHERE fulltext MATCH ?", (quoted,)).fetchone()[0]


def compare(events, cut, queries, old, final):
    latest = {}
    for g, (a, i, raw) in enumerate(events, 1):
        latest[a] = (g, raw)
    stats = collections.Counter()
    per = []
    for ps, op in queries:
        a, b = old[ps, op], final[ps, op]
        old_ids = [events[g - 1][0] for g, _ in a]
        new_ids = [events[g - 1][0] for g, _ in b]
        row = dict(phrases=list(ps), op=op, historical_hits=len(a), current_hits=len(b),
                   rank_order_changed=old_ids != new_ids,
                   revision_order_changed=[g for g, _ in a] != [g for g, _ in b],
                   articles_only_reordered=old_ids == new_ids,
                   same_article_overlap=len(set(old_ids) & set(new_ids)),
                   historical_documents_absent_from_current_top10=len(set(old_ids) - set(new_ids)))
        stats.update(queries=1, nonempty_historical=bool(a), rank_order_changed=row["rank_order_changed"],
                     historical_hits=len(a), same_article_overlap=row["same_article_overlap"],
                     historical_documents_absent_from_current_top10=row["historical_documents_absent_from_current_top10"])
        count = collections.Counter()
        for g, _ in a:
            article, _, raw = events[g - 1]
            new_g, new_raw = latest[article]
            span, matched = quote_span(raw, ps)
            count.update(citations=1, latest_version_changed=new_g != g,
                         latest_source_bytes_changed=new_raw != raw)
            if span and matched:
                count.update(extracted_spans=1, span_missing_from_latest=span not in new_raw.split(b"\n"),
                             span_present_in_historical=True)
        stats.update(count)
        row.update(count)
        per.append(row)
    return dict(cutoff=cut, counts=dict(stats), per_query=per)


def archive_recovery(kind, root, folder, ext, events, manifest, queries, expected, cuts):
    """Resolve historical hits from the integrated archive itself."""
    from physical_io import j, tp, bv, fr, recover, reader
    import os
    origins = [h.origin_tuple(x) for x in manifest["origins"]]
    path = folder / "drift.sqlite"
    db = j.setup(path, ext, manifest, True)
    fd = os.open(tp.side(path), os.O_RDWR)
    db.execute("PRAGMA wal_autocheckpoint=1000")
    issued = []
    for g, ((a, i, raw), origin) in enumerate(zip(events, origins), 1):
        assert j.append(db, fd, a, raw, origin, "marginal", quotient=True) == (g, i)
        if g in cuts:
            db.execute("BEGIN")
            m2, roots, _ = bv.prefix_set(db, [g])
            issued.extend((c, ps, op, fr.issue(db, fd, ps, op, g, m2, roots[g], "quotient"))
                          for c, ps, op in [(g, p, o) for p, o in queries[::4]])
            db.rollback()
    db.execute("BEGIN")
    assert j.audit(db, fd, True) == len(events)
    db.rollback()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.execute("PRAGMA journal_mode=DELETE")
    db.execute("VACUUM")
    db.close()
    os.close(fd)
    check = collections.Counter()
    with reader(path, ext) as (rdb, rfd):
        for c, ps, op, (body, digest) in issued:
            assert fr.verify_batch(rdb, rfd, [(body, digest)], "quotient") == c
            for hit in body["ranking"]["hits"]:
                a, i = hit["article"], hit["ordinal"]
                raw, _, _, _ = recover(rdb, rfd, a, i)
                want = events[hit["g"] - 1][2]
                assert raw == want and h.sha(raw).hex() == hit["source_sha256"]
                span, matched = quote_span(raw, ps)
                check.update(hits=1, exact_source=1, extractable=bool(span and matched),
                             span_present=bool(span and matched))
    return dict(receipts=len(issued), hits=check["hits"], exact_sources=check["exact_source"],
                spans_present=check["span_present"], archive_bytes=path.stat().st_size)


def run(kind, root, folder, ext, with_archive=False):
    events, manifest = corpus.collect(kind, root)
    n = len(events)
    cuts = [c for c in manifest["cutoffs"] if 0 < c < n]
    first = cuts[0]
    ref = h.active_oracle(events, first)
    queries = plan_queries(ref)
    ref.close()
    assert queries
    expected = {}
    for c in cuts + [n]:
        ref = h.active_oracle(events, c)
        expected[c] = {(p, o): h.native(ref, p, o) for p, o in queries}
        ref.close()
    # C: independently rebuilt oracle at each cutoff must reproduce B exactly.
    oracle_checks = 0
    oracle_mismatches = []
    for c in cuts:
        ref = h.active_oracle(events, c)
        for p, o in queries:
            got = h.native(ref, p, o)
            oracle_checks += 1
            if got != expected[c][p, o]:
                oracle_mismatches.append(dict(cutoff=c, phrases=list(p), op=o))
        ref.close()
    assert not oracle_mismatches
    rows = [compare(events, c, queries, expected[c], expected[n]) for c in cuts]
    df_rows = []
    for c in cuts:
        ref = h.active_oracle(events, c)
        final = h.active_oracle(events, n)
        for p, o in queries:
            df_rows.append(dict(cutoff=c, phrases=list(p), op=o,
                                df_historical=df_of(ref, p, o), df_current=df_of(final, p, o)))
        ref.close()
        final.close()
    result = dict(
        round=184, corpus=kind, revisions=n, cutoffs=cuts, query_count=len(queries),
        query_provenance="lexical probes selected deterministically from the first cutoff's own "
                         "vocabulary by salted SHA256; source-derived synthetic probes, not observed "
                         "user queries and not relevance judgements",
        evidence_rule="R138 frozen rule: first non-empty line containing an exact casefolded phrase "
                      "under word boundaries; one span per (query, citation)",
        oracle_checks=oracle_checks, oracle_mismatches=oracle_mismatches,
        drift=rows, document_frequency=df_rows)
    if with_archive:
        result["archive_recovery"] = archive_recovery(kind, root, folder, ext, events, manifest,
                                                      queries, expected, cuts)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--corpus", choices=sorted(corpus.CORPORA), required=True)
    p.add_argument("--extension", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--archive", action="store_true")
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        out = run(a.corpus, a.root, Path(tmp), a.extension.resolve(), a.archive)
    a.out.write_text(json.dumps(out, indent=2) + "\n")
    print("DRIFT_OK " + a.corpus)
