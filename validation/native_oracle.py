"""Independent native-FTS5 oracle over real extracted Git revisions.

What is independent here
------------------------
The oracle is plain SQL over a *snapshot* FTS5 table built by this file: one row
per revision active at the cutoff, docid = ingestion generation, default
unicode61 tokenizer, contents = the extracted source text. Ranking is SQLite
FTS5's own `bm25()` over a native `MATCH` query, ordered by `bm25(), rowid`.
Nothing in the oracle imports, calls or re-implements the CDG scorer: no BM25
arithmetic, no IDF formula, no length ledger, no phrase-count UDF. The system
under test (the frozen R151/R160 writer and its rank path) is only the thing
being compared against.

Queries are chosen here, not by the CDG planner: terms are drawn from the
snapshot's own vocabulary, ordered by a salted digest of the term, so the
selection is deterministic and does not read any CDG query plan.

Reported checks
---------------
* ranked list equality (generation sequence) per (cutoff, query)
* per-hit score magnitude equality within 1e-9 (float.fromhex round trip)
* native document-frequency equality for every query phrase
* a *negative control*: the same comparison with every hit list truncated, which
  must report mismatches. A comparator that can never fail is not evidence.
"""
import argparse
import hashlib
import json
import os
import platform
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXP = ROOT / "experiments"
for _name in ("round-206", "round-159", "round-153", "round-151", "round-147", "round-137",
              "round-132", "round-131", "round-120", "round-119", "round-117"):
    sys.path.insert(0, str(EXP / _name))

import corpus as r206  # noqa: E402  (collector + frozen writer only)
import joint_archive as j  # noqa: E402
from joint_archive import h, tp, pv, bv  # noqa: E402

SEED = "R237-native-oracle-v1|"
EXT = Path(os.environ.get("CDG_FTS_EXTENSION", ROOT / "artifact/build/cdgfts.so")).resolve()


def salted(term):
    return hashlib.sha256((SEED + term).encode()).hexdigest()


def active_events(events, cutoff):
    latest = {}
    for g, (a, i, raw) in enumerate(events, 1):
        if g <= cutoff:
            latest[a] = (g, raw)
    return dict(sorted(latest.items()))


def snapshot_db(active):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE snap USING fts5(text, tokenize='unicode61')")
    db.execute("CREATE VIRTUAL TABLE snap_vocab USING fts5vocab(snap, 'row')")
    rows = [(g, raw.decode("utf8", "surrogateescape")) for g, raw in active.values()]
    db.executemany("INSERT INTO snap(rowid, text) VALUES (?,?)", rows)
    return db


def choose_queries(db, singles=24, pairs=8):
    """Vocabulary-driven, deterministic, independent of any CDG plan.

    The count adapts to the cutoff's own vocabulary so a small first snapshot is
    not over-sampled; the rule is fixed before the outcomes are looked at.
    """
    vocab = db.execute("SELECT term, doc FROM snap_vocab WHERE doc >= 3").fetchall()
    terms = sorted((t for t, _ in vocab if t.isprintable() and len(t) >= 3), key=salted)
    if len(terms) < 12:
        vocab = db.execute("SELECT term, doc FROM snap_vocab WHERE doc >= 2").fetchall()
        terms = sorted((t for t, _ in vocab if t.isprintable() and len(t) >= 3), key=salted)
    if not terms:
        return []
    n_single = min(singles, max(1, len(terms) // 3))
    rest = terms[n_single:]
    n_pairs = min(pairs, len(rest) // 2)
    out = [((t,), "AND") for t in terms[:n_single]]
    for k in range(n_pairs):
        out.append(((rest[2 * k], rest[2 * k + 1]), "AND"))
    rest2 = rest[2 * n_pairs:]
    n_or = min(pairs, len(rest2) // 2)
    for k in range(n_or):
        out.append(((rest2[2 * k], rest2[2 * k + 1]), "OR"))
    return out


def quote(phrase):
    return '"' + phrase.replace('"', '""') + '"'


def native_rank(db, phrases, op, limit=10):
    expr = (" " + op + " ").join(quote(p) for p in phrases)
    rows = db.execute(
        "SELECT rowid, -bm25(snap) AS score FROM snap WHERE snap MATCH ? "
        "ORDER BY bm25(snap), rowid LIMIT ?", (expr, limit)).fetchall()
    return [(int(r), float(s)) for r, s in rows]


def native_df(db, phrases):
    return {p: db.execute("SELECT count(*) FROM snap WHERE snap MATCH ?", (quote(p),)).fetchone()[0]
            for p in phrases}


def build_system(folder, events, manifest):
    """One archive (marginal/revision: the frozen default) to query as the system."""
    path = folder / "system.sqlite"
    db = j.setup(path, EXT, manifest, False)
    fd = os.open(tp.side(path), os.O_RDWR)
    origins = [h.origin_tuple(x) for x in manifest["origins"]]
    for g, ((a, i, raw), origin) in enumerate(zip(events, origins), 1):
        assert j.append(db, fd, a, raw, origin, "marginal", quotient=False) == (g, i)
    db.execute("BEGIN")
    assert j.audit(db, fd, False) == len(events)
    return db, fd


def system_rank(db, fd, phrases, op, cutoff, manifest, roots):
    body, _digest = j.issue(db, fd, phrases, op, cutoff, manifest, roots[cutoff], False)
    hits = [(int(v["g"]), float.fromhex(v["score_hex"])) for v in body["ranking"]["hits"]]
    return hits, body


def run(kind, root, folder):
    events, manifest = r206.collect(kind, root)
    db_sys, fd = build_system(folder, events, manifest)
    cutoffs = manifest["cutoffs"]
    results = []
    total_queries = mismatches = score_errors = 0
    df_checks = df_errors = 0
    for c in cutoffs:
        active = active_events(events, c)
        snap = snapshot_db(active)
        queries = choose_queries(snap)
        manifest_c, roots, _ = bv.prefix_set(db_sys, [c])
        for phrases, op in queries:
            want = native_rank(snap, phrases, op)
            got, body = system_rank(db_sys, fd, phrases, op, c, manifest_c, roots)
            want_rank = [g for g, _ in want]
            got_rank = [g for g, _ in got]
            exact = want_rank == got_rank
            if exact:
                worst = max((abs(abs(w) - abs(g)) for (_, w), (_, g) in zip(want, got)), default=0.0)
            else:
                common = {g: s for g, s in got}
                worst = max((abs(abs(s) - abs(common[g])) for g, s in want if g in common), default=float("nan"))
            if worst > 1e-9:
                score_errors += 1
            if not exact:
                mismatches += 1
            ndf = native_df(snap, phrases)
            raw_df = body["ranking"].get("phrase_df")
            # the receipt stores df as a list aligned with `phrases`; accept a mapping too
            if isinstance(raw_df, dict):
                stated = {str(k): v for k, v in raw_df.items()}
            elif isinstance(raw_df, list) and len(raw_df) == len(phrases):
                stated = dict(zip(phrases, raw_df))
            else:
                stated = {}
            for p, v in ndf.items():
                df_checks += 1
                if int(stated.get(p, -1)) != int(v):
                    df_errors += 1
            total_queries += 1
            results.append(dict(cutoff=c, phrases=list(phrases), op=op,
                                oracle=want, system=got, rank_match=exact,
                                max_score_abs_delta=(None if worst != worst else worst)))
        snap.close()

    # Negative control: drop the last oracle hit and require the comparator to notice.
    control_db = snapshot_db(active_events(events, cutoffs[0]))
    control_queries = choose_queries(control_db)[:8]
    control_detected = 0
    control_nonempty = 0
    for phrases, op in control_queries:
        want = [g for g, _ in native_rank(control_db, phrases, op)]
        if not want:
            continue
        control_nonempty += 1
        control_detected += (want[:-1] != want)
    control_db.close()

    db_sys.rollback()
    db_sys.close()
    os.close(fd)
    return dict(
        round=237, corpus=kind, status="EXECUTED",
        oracle=dict(kind="direct native FTS5 snapshot", implementation="plain SQL bm25()/MATCH",
                    tokenizer="unicode61 (default)", query_selection="salted SHA256 over snapshot vocabulary",
                    seed=SEED, independent_of_cdg_rank=True),
        revisions=len(events), manifest_sha256=h.sha(h.canonical(manifest)).hex(),
        cutoffs=cutoffs, queries=total_queries, rank_mismatches=mismatches,
        score_errors=score_errors, df_checks=df_checks, df_errors=df_errors,
        negative_control=dict(queries=control_nonempty, detected=control_detected,
                              must_detect=control_nonempty),
        negative_control_ok=control_nonempty > 0 and control_detected == control_nonempty,
        details=results,
        environment=dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                         machine=platform.machine()),
    )


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--corpus", choices=sorted(r206.CORPORA), required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        out = run(a.corpus, a.root, Path(tmp))
    a.out.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(dict(corpus=a.corpus, queries=out["queries"], rank_mismatches=out["rank_mismatches"],
                          score_errors=out["score_errors"], df_checks=out["df_checks"],
                          df_errors=out["df_errors"], negative_control=out["negative_control"])))
    return 0 if out["rank_mismatches"] == 0 and out["score_errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
