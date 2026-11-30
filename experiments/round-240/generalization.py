#!/usr/bin/env python3
"""R240 Phase 7: prospective generalization on previously unused histories.

Three corpora that no earlier round used, selected and pinned before any outcome was
inspected (PROTOCOL.md §4.3). The collector rule, the writer, the scorer, the receipt
format and the accounting are the frozen ones: nothing here is tuned for these
corpora, and no parameter is chosen by looking at a result.

Per corpus the report contains the two frozen source policies (independent snapshots
and the bounded-anchor policy at 2.5/1.5), the complete post-VACUUM archive, exact
reconstruction for every revision, both pointwise bounds, ranking agreement against an
independently rebuilt native active index at every cutoff, receipt replay, and the
measured worst-case decoded ratio.
"""
import argparse, collections, json, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for d in ("round-131", "round-132", "round-120", "round-119", "round-117", "round-116", "round-115"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402
import heldout_archive as h  # noqa: E402

CORPORA = {
    "numpydocs": dict(repo="numpy/numpy", pin="483470dbe09da4e36e58b2e93f179193d7eec6f3",
                      pathspec="doc/source/", suffix=(".rst",), window=400, cohort=80,
                      license="BSD-3-Clause (NumPy LICENSE.txt)"),
    "pgsqldocs": dict(repo="postgres/postgres", pin="e6671a7489e933d5e8a5e0380a9e4fb0602d9141",
                      pathspec="doc/src/sgml/", suffix=(".sgml",), window=400, cohort=80,
                      license="PostgreSQL licence"),
    "rustbook": dict(repo="rust-lang/book", pin="c976903459e37407cfa6964530ea3469957b3549",
                     pathspec="src/", suffix=(".md",), window=400, cohort=60,
                     license="MIT OR Apache-2.0"),
}
_ORIGINAL_ELIGIBLE = h.eligible


def register(kind):
    spec = CORPORA[kind]
    h.SPECS[kind] = dict(repo=spec["repo"], pin=spec["pin"], pathspec=[spec["pathspec"]],
                         license=spec["license"])

    def eligible(name, k, _orig=_ORIGINAL_ELIGIBLE, _kind=kind, _spec=spec):
        if k == _kind:
            return name.startswith(_spec["pathspec"]) and name.endswith(_spec["suffix"])
        return _orig(name, k)

    h.eligible = eligible


def collect(kind):
    register(kind)
    spec = CORPORA[kind]
    events, manifest = h.collect(ROOT / "corpora" / CORPUS_DIR[kind], kind,
                                 window=spec["window"], cohort=spec["cohort"])
    if manifest["pin"] != spec["pin"]:
        raise SystemExit("pin drift " + kind)
    return events, manifest


CORPUS_DIR = {"numpydocs": "numpy", "pgsqldocs": "postgres", "rustbook": "rust-book"}


def run_arm(folder, events, manifest, ext, policy, refs, queries):
    path = folder / (policy + ".sqlite")
    db = ba.integrated_setup(path, ext, manifest)
    origins = [ba.origin_tuple(o) for o in manifest["origins"]]
    build = time.perf_counter()
    for g, ((a, i, raw), origin) in enumerate(zip(events, origins), 1):
        if ba.append_policy(db, a, raw, origin, policy) != (g, i):
            raise AssertionError("generation")
    build_s = time.perf_counter() - build
    db.execute("BEGIN")
    if ba.audit(db) != len(events):
        raise AssertionError("audit")
    ba.assert_origin(db, manifest)
    err = 0.0
    hits = 0
    receipts = []
    for c in manifest["cutoffs"]:
        for ps, op in queries:
            body, digest = ba.issue(db, ps, op, c)
            err = max(err, ba.verify([(x["g"], float.fromhex(x["score_hex"])) for x in body["hits"]],
                                     refs[c][ps, op]))
            hits += len(body["hits"])
            receipts.append((body, digest))
    for body, digest in receipts:
        ba.replay(db, body, digest)
    db.rollback()
    stats = ba.compact(db, path)
    db.close()
    db = ba.connect(path, ext)
    db.execute("BEGIN")
    decoded = activated = 0
    maxd = maxa = 0.0
    for a, i, want in events:
        raw, ab, dd, depth = ba.recover(db, a, i)
        if raw != want:
            raise AssertionError("source mismatch")
        if depth > 1:
            raise AssertionError("depth")
        decoded += dd
        activated += ab
        if want:
            maxd = max(maxd, dd / len(want))
            maxa = max(maxa, ab / len(ba.C.compress(want)))
    for body, digest in receipts:
        ba.replay(db, body, digest)
    db.rollback()
    db.close()
    raw_bytes = sum(len(raw) for _a, _i, raw in events)
    return dict(policy=policy, **stats, build_s=build_s, max_score_error=err, ranked_hits=hits,
                receipt_checks=len(receipts), decoded_bytes=decoded, activated_bytes=activated,
                decode_amplification=decoded / raw_bytes, max_decode_ratio=maxd,
                max_activation_ratio=maxa,
                exact_reconstructions=len(events))


def run(kind, out):
    events, manifest = collect(kind)
    digest = ba.sha(ba.canonical(manifest)).hex()
    print("CORPUS %s revisions=%d documents=%d manifest=%s" %
          (kind, len(events), len(manifest["retained_paths"]), digest), flush=True)
    ext = ROOT / "artifact" / "build" / "cdgfts.so"
    cuts = manifest["cutoffs"]
    refs = {}
    for c in cuts:
        ref = ba.active_oracle(events, c)
        refs[c] = ref
    queries = ba.plan_queries(refs[cuts[0]])
    native = {c: {(ps, op): ba.native(ref, ps, op) for ps, op in queries} for c, ref in refs.items()}
    for ref in refs.values():
        ref.close()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        arms = {p: run_arm(folder, events, manifest, ext, p, native, queries)
                for p in ("snapshot", "bounded_anchor")}
    snap, bound = arms["snapshot"], arms["bounded_anchor"]
    result = dict(round=240, phase=7, corpus=kind, spec=CORPORA[kind],
                  revisions=len(events), documents=len(manifest["retained_paths"]),
                  raw_bytes=sum(len(r) for _a, _i, r in events),
                  manifest_sha256=digest, cutoffs=cuts, queries=len(queries),
                  arms=arms,
                  complete_archive_reduction_pct=100.0 * (snap["sqlite_bytes"] - bound["sqlite_bytes"])
                  / snap["sqlite_bytes"],
                  payload_reduction_pct=100.0 * (snap["payload_bytes"] - bound["payload_bytes"])
                  / snap["payload_bytes"],
                  limits=["policy, thresholds, collector rule and query plan are the frozen ones; nothing was tuned on these corpora",
                          "complete archive is one post-VACUUM SQLite file; external receipt exports are counted separately",
                          "timings are single-process descriptive measurements",
                          "no deletion or rename support; only observed first-parent commit states are cutoffs"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("RESULT %s snapshot=%d bounded=%d reduction=%.2f%% maxdec=%.3f" %
          (kind, snap["sqlite_bytes"], bound["sqlite_bytes"],
           result["complete_archive_reduction_pct"], bound["max_decode_ratio"]), flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", choices=CORPORA, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    run(args.corpus, args.out)


if __name__ == "__main__":
    main()
