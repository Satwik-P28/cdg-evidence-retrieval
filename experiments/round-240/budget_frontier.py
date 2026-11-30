#!/usr/bin/env python3
"""R240 Phase 4: reconstruction-budget frontier over the frozen CDG policy.

The frozen writer admits an anchor only if three integer inequalities hold with
fixed thresholds (decoded-source 2.5x, activated-frame 1.5x, individual frame 0.8x).
This module re-parameterizes exactly those inequalities as basis points and measures
the complete family

    alpha (decoded)  in {1.00, 1.50, 2.00, 2.50, 3.00, 4.00}
    beta  (activated) in {1.00, 1.25, 1.50, 2.00}

against the frozen archive schema: identical FTS5 index, ledger, validity, origin
rows, receipts, finalization and accounting. Nothing in the publication writer is
modified; the generalized writer lives here.

Two gates run before any frontier cell is trusted:

1. Regression control. The cell (2.50, 1.50) must reproduce the frozen writer's
   per-revision (parent, depth, payload) assignment byte for byte.
2. Exact reference. Each document is small enough to solve the *source-selection*
   problem exactly with a dynamic program over the recent-depth state, so the gap
   between the greedy policy and an offline optimum is measured rather than assumed.
"""
import argparse, collections, json, os, sqlite3, statistics, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "round-131"))
sys.path.insert(0, str(ROOT / "experiments" / "round-206"))
sys.path.insert(0, str(ROOT / "experiments" / "round-132"))
import budget_archive as ba  # noqa: E402  (frozen corpus collectors and schema)
import heldout_archive as h  # noqa: E402
import versioned_evidence as ve  # noqa: E402

ALPHAS = (10000, 15000, 20000, 25000, 30000, 40000)
BETAS = (10000, 12500, 15000, 20000)
CANDIDATES = 4
FRAME_BP = 8000
CONTROL = (25000, 15000)
EXACT_MAX_REVISIONS = 6


def corpus_events(corpus):
    if corpus in ("cpython", "bips"):
        events, manifest = ba.collect(ROOT / "corpora" / corpus, corpus)
        frozen = json.loads((ROOT / "experiments" / "round-129" / ("results-" + corpus + ".json")).read_text())
        if ba.sha(ba.canonical(manifest)).hex() != frozen["manifest_sha256"]:
            raise SystemExit("manifest drift " + corpus)
        return events, manifest
    import corpus as r206
    events, manifest = r206.collect(corpus, ROOT / "corpora" / "flask")
    frozen = json.loads((ROOT / "experiments" / "round-206" / ("results-" + corpus + ".json")).read_text())
    if h.sha(h.canonical(manifest)).hex() != frozen["manifest_sha256"]:
        raise SystemExit("manifest drift " + corpus)
    return events, manifest


# ------------------------------------------------------------ generalized writer
def choose_budget(raw, i, history, alpha_bp, beta_bp):
    """Frozen candidate rule and tie-break; only the two thresholds are parameters."""
    full = ba.C.compress(raw)
    feasible = []
    for j in [j for j in range(i - 1, -1, -1) if history[j][2] == 0][:CANDIDATES]:
        old, encoded, _depth = history[j]
        if 10000 * (len(old) + len(raw)) > alpha_bp * len(raw):
            continue
        diff = ba.delta_encode(raw, old)
        if diff is None:
            continue
        if 10000 * len(diff) > FRAME_BP * len(full):
            continue
        if 10000 * (encoded + len(diff)) > beta_bp * len(full):
            continue
        feasible.append((len(diff), -j, diff))
    if feasible:
        _n, neg, payload = min(feasible)
        return -neg, 1, payload
    return None, 0, full


def append_budget(db, article, raw, origin, alpha_bp, beta_bp):
    """Same transactional structure as the frozen writer, thresholds parameterized."""
    text = raw.decode("utf8", errors="strict")
    commit, ts, blob = origin
    import hashlib
    if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != blob:
        raise ValueError("origin blob mismatch")
    db.execute("BEGIN IMMEDIATE")
    try:
        prior = ve.generation(db)
        g = prior + 1
        if prior:
            prev_total, prev_hash = db.execute(
                "SELECT total,prefix_sha FROM rank_ledger WHERE g=?", (prior,)).fetchone()
        else:
            prev_total, prev_hash = 0, ba.SEED
        rows = db.execute("SELECT ord,length(payload),depth FROM versions WHERE article=? ORDER BY ord",
                          (article,)).fetchall()
        if any(i != r[0] for i, r in enumerate(rows)):
            raise ValueError("ordinal")
        i = len(rows)
        history = [(b"", size, depth) for _, size, depth in rows]
        for j in [j for j in range(i - 1, -1, -1) if rows[j][2] == 0][:CANDIDATES]:
            old, _ab, _dd, depth = ba.recover(db, article, j, rows[j][2])
            history[j] = (old, rows[j][1], depth)
        parent, depth, payload = choose_budget(raw, i, history, alpha_bp, beta_bp)
        digest = ba.sha(raw)
        db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,?)",
                   (article, i, len(raw), digest, depth, parent, payload))
        db.execute("INSERT INTO revisions VALUES(?,?,?)", (g, article, i))
        db.execute("INSERT INTO origin VALUES(?,?,?,?)", (g, commit, ts, blob))
        db.execute("INSERT INTO docs(rowid,body) VALUES(?,?)", (g, text))
        dl = db.execute("SELECT cdg_token_count(?)", (text,)).fetchone()[0]
        total = prev_total + dl
        db.execute("INSERT INTO rank_ledger VALUES(?,?,?,?)",
                   (g, dl, total, ba.chain(prev_hash, g, article, i, digest, dl, total)))
        db.execute("INSERT INTO heads VALUES(?,?) ON CONFLICT(article) DO UPDATE SET ord=excluded.ord",
                   (article, i))
        db.execute("UPDATE meta SET generation=? WHERE singleton=1", (g,))
        db.commit()
        return g, i
    except BaseException:
        db.rollback()
        raise


# ------------------------------------------------------------ exact reference
def exact_optimum(raws, alpha_bp, beta_bp):
    """Exhaustive optimum for one small document under the frozen constraints.

    Enumerates every assignment of "literal anchor" or "delta against one of the four
    most recent available anchors" per revision, with the frozen tie-break replaced by
    a search over all eligible anchors. Because it enumerates, it is exact for the
    declared candidate rule; it is only run on documents short enough to enumerate.
    """
    n = len(raws)
    full = [len(ba.C.compress(r)) for r in raws]
    delta = {}
    for i in range(n):
        for j in range(i):
            if 10000 * (len(raws[j]) + len(raws[i])) > alpha_bp * len(raws[i]):
                continue
            d = ba.delta_encode(raws[i], raws[j])
            if d is None or 10000 * len(d) > FRAME_BP * full[i]:
                continue
            if 10000 * (full[j] + len(d)) > beta_bp * full[i]:
                continue
            delta[(i, j)] = len(d)
    best = [1 << 62]

    def walk(i, anchors, cost):
        if cost >= best[0]:
            return
        if i == n:
            best[0] = cost
            return
        walk(i + 1, (anchors + (i,))[-CANDIDATES:], cost + full[i])
        for j in reversed(anchors):
            size = delta.get((i, j))
            if size is not None:
                walk(i + 1, anchors, cost + size)

    walk(0, (), 0)
    return best[0]


def greedy_payload(raws, alpha_bp, beta_bp):
    hist, total = [], 0
    frames = []
    for i, raw in enumerate(raws):
        parent, depth, payload = choose_budget(raw, i, hist, alpha_bp, beta_bp)
        hist.append((raw, len(payload), depth))
        total += len(payload)
        frames.append(len(payload))
    return total, parent, depth, frames


# ------------------------------------------------------------ one cell
def run_cell(folder, events, manifest, ext, cutoff_refs, queries, alpha_bp, beta_bp, writer,
             tag=""):
    path = folder / ("%sa%d-b%d.sqlite" % (tag, alpha_bp, beta_bp))
    db = ba.integrated_setup(path, ext, manifest)
    origins = [ba.origin_tuple(o) for o in manifest["origins"]]
    assign = {}
    t = time.perf_counter()
    for g, ((a, i, raw), origin) in enumerate(zip(events, origins), 1):
        got = writer(db, a, raw, origin, alpha_bp, beta_bp)
        if got != (g, i):
            raise AssertionError("generation")
        assign[(a, i)] = db.execute(
            "SELECT parent_ord,depth,length(payload) FROM versions WHERE article=? AND ord=?",
            (a, i)).fetchone()
    encode_s = time.perf_counter() - t
    db.execute("BEGIN")
    if ba.audit(db) != len(events):
        raise AssertionError("audit")
    ba.assert_origin(db, manifest)
    err = 0.0
    rank_hits = 0
    receipts = []
    for c in manifest["cutoffs"]:
        for ps, op in queries:
            body, digest = ba.issue(db, ps, op, c)
            got = [(x["g"], float.fromhex(x["score_hex"])) for x in body["hits"]]
            err = max(err, ba.verify(got, cutoff_refs[c][ps, op]))
            rank_hits += len(body["hits"])
            receipts.append((c, ps, op, body, digest))
    for c, ps, op, body, digest in receipts:
        ba.replay(db, body, digest)
    db.rollback()
    stats = ba.compact(db, path)
    db.close()
    db = ba.connect(path, ext)
    db.execute("BEGIN")
    decoded = activated = 0
    max_decode = max_activate = 0.0
    for a, i, want in events:
        raw, ab, dd, depth = ba.recover(db, a, i)
        if raw != want:
            raise AssertionError("source mismatch")
        full = len(ba.C.compress(want))
        if 10000 * dd > alpha_bp * len(want):
            raise AssertionError("decoded bound (%s,%s) %d > %d" % (alpha_bp, beta_bp, dd, len(want)))
        if 10000 * ab > beta_bp * full:
            raise AssertionError("activation bound")
        if depth > 1:
            raise AssertionError("depth")
        decoded += dd
        activated += ab
        if want:
            max_decode = max(max_decode, dd / len(want))
            max_activate = max(max_activate, ab / full)
    for c, ps, op, body, digest in receipts:
        ba.replay(db, body, digest)
    db.rollback()
    db.close()
    raw_bytes = sum(len(raw) for _a, _i, raw in events)
    return dict(alpha_bp=alpha_bp, beta_bp=beta_bp, alpha=alpha_bp / 10000, beta=beta_bp / 10000,
                sqlite_bytes=stats["sqlite_bytes"], payload_bytes=stats["payload_bytes"],
                wal_bytes_before_checkpoint=stats["wal_bytes_before_checkpoint"],
                depth_counts=stats["depth_counts"], max_score_error=err, ranked_hits=rank_hits,
                receipt_checks=len(receipts), encode_s=encode_s,
                decoded_bytes=decoded, activated_bytes=activated,
                decode_amplification=decoded / raw_bytes,
                max_decode_ratio=max_decode, max_activation_ratio=max_activate,
                assignments={"%s|%d" % k: list(v) for k, v in sorted(assign.items())})


def run(corpus, out, cells_only=None):
    events, manifest = corpus_events(corpus)
    ext = ROOT / "artifact" / "build" / "cdgfts.so"
    if not ext.exists():
        raise SystemExit("extension not built")
    cuts = manifest["cutoffs"]
    refs = {c: ba.active_oracle(events, c) for c in cuts}
    queries = ba.plan_queries(refs[cuts[0]])
    native = {c: {(ps, op): ba.native(ref, ps, op) for ps, op in queries} for c, ref in refs.items()}
    for ref in refs.values():
        ref.close()
    print("CORPUS %s revisions=%d queries=%d cutoffs=%s" %
          (corpus, len(events), len(queries), cuts), flush=True)

    cells = [(a, b) for a in ALPHAS for b in BETAS] if not cells_only else cells_only
    results = []
    control_assign = None
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # Regression control: the frozen writer, executed through its own code path.
        ctrl = run_cell(folder, events, manifest, ext, native, queries, *CONTROL,
                        writer=lambda db, a, raw, o, _x, _y: ba.append_policy(db, a, raw, o, "bounded_anchor"),
                        tag="ctrl-")
        control_assign = ctrl.pop("assignments")
        print("CONTROL frozen writer sqlite=%d payload=%d" %
              (ctrl["sqlite_bytes"], ctrl["payload_bytes"]), flush=True)
        for alpha_bp, beta_bp in cells:
            r = run_cell(folder, events, manifest, ext, native, queries, alpha_bp, beta_bp,
                         writer=append_budget)
            a = r.pop("assignments")
            r["matches_frozen_writer"] = None
            if (alpha_bp, beta_bp) == CONTROL:
                r["matches_frozen_writer"] = bool(a == control_assign
                                                 and r["payload_bytes"] == ctrl["payload_bytes"]
                                                 and r["sqlite_bytes"] == ctrl["sqlite_bytes"])
                if not r["matches_frozen_writer"]:
                    raise SystemExit("regression control failed: generalized writer diverges "
                                     "from the frozen writer at (2.5, 1.5)")
                r["control_sqlite_bytes"] = ctrl["sqlite_bytes"]
                r["control_payload_bytes"] = ctrl["payload_bytes"]
            results.append(r)
            print("CELL a=%.2f b=%.2f sqlite=%d payload=%d maxdec=%.3f depth=%s %.1fs" %
                  (r["alpha"], r["beta"], r["sqlite_bytes"], r["payload_bytes"],
                   r["max_decode_ratio"], r["depth_counts"], r["encode_s"]), flush=True)

    # Exact reference and nonmonotonicity, on the source policy alone.
    by_doc = collections.OrderedDict()
    for a, _i, raw in events:
        by_doc.setdefault(a, []).append(raw)
    exact = []
    small = {a: r for a, r in by_doc.items() if len(r) <= EXACT_MAX_REVISIONS}
    for alpha_bp, beta_bp in cells:
        greedy_total = opt_total = 0
        gaps = 0
        for _a, raws in small.items():
            g, _p, _d, _f = greedy_payload(raws, alpha_bp, beta_bp)
            o = exact_optimum(raws, alpha_bp, beta_bp)
            greedy_total += g
            opt_total += o
            gaps += g > o
        exact.append(dict(alpha_bp=alpha_bp, beta_bp=beta_bp, greedy_bytes=greedy_total,
                          optimum_bytes=opt_total, gap_bytes=greedy_total - opt_total,
                          gap_pct=100.0 * (greedy_total - opt_total) / max(1, greedy_total),
                          documents_with_gap=gaps, documents=len(small),
                          documents_total=len(by_doc),
                          scope="documents with <= %d revisions, exhaustive enumeration"
                                % EXACT_MAX_REVISIONS))
    # Nonmonotonicity: does relaxing alpha ever increase a document's payload?
    nonmono = []
    per_cell = {}
    for alpha_bp, beta_bp in cells:
        rows = {}
        for a, raws in by_doc.items():
            rows[a] = greedy_payload(raws, alpha_bp, beta_bp)[0]
        per_cell[alpha_bp, beta_bp] = rows
    for beta_bp in BETAS:
        for k in range(1, len(ALPHAS)):
            lo, hi = ALPHAS[k - 1], ALPHAS[k]
            if (hi, beta_bp) not in per_cell or (lo, beta_bp) not in per_cell:
                continue
            worse = [a for a in by_doc if per_cell[hi, beta_bp][a] > per_cell[lo, beta_bp][a]]
            if worse:
                nonmono.append(dict(beta_bp=beta_bp, from_alpha_bp=lo, to_alpha_bp=hi,
                                    documents=len(worse), examples=worse[:5]))

    result = dict(round=240, phase=4, corpus=corpus, revisions=len(events),
                  documents=len(manifest["retained_paths"]), raw_bytes=sum(len(r) for _a, _i, r in events),
                  manifest_sha256=ba.sha(ba.canonical(manifest)).hex(),
                  cutoffs=cuts, queries=len(queries), cells=results,
                  frozen_control=dict(ctrl),
                  exact_reference=exact, nonmonotonic_alpha=nonmono,
                  limits=["the generalized writer reproduces the frozen policy only at (2.50, 1.50); equality at other cells is not implied",
                          "complete archive bytes are post-VACUUM file bytes of one SQLite database holding source, FTS5 index, ledger, validity and origin rows",
                          "the exact reference minimizes source payload only, under the same candidate window and one-hop depth; it is not an archive-level optimum",
                          "no approximation ratio follows from a finite set of documents",
                          "timings are single-process descriptive"])
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--quick", action="store_true", help="only the regression control cell")
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    run(args.corpus, args.out, [(CONTROL[0], CONTROL[1])] if args.quick else None)


if __name__ == "__main__":
    main()
