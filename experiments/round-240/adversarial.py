#!/usr/bin/env python3
"""R240 Phase 6: adversarial controls against the actual verification paths.

Every control corrupts an input and then calls a real production predicate — the
scorer comparator in `rank_replay.verify`, receipt replay in `active_rank.replay`,
the origin audit, the archive audit, the evidence digest audit, the reproduction
comparator, the run recorder, and the Phase 5 reference comparator. No control
asserts against a copy of its own input; each one must make the production path
either raise or return a failing verdict.

A control that the production path does *not* detect is reported as a DEFECT with the
exact predicate and the reason. Defects are findings, not passes.
"""
import argparse, copy, hashlib, json, math, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for d in ("round-131", "round-132", "round-120", "round-119", "round-117", "round-116", "round-115"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402
import rank_replay as rr  # noqa: E402
import active_rank as ar  # noqa: E402
sys.path.insert(0, str(ROOT / "validation"))
import verify_evidence  # noqa: E402
import verify_reproduction  # noqa: E402


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def tiny_archive(folder, ext):
    docs = [("a.txt", [b"alpha bravo", b"alpha bravo charlie", b"alpha delta"]),
            ("b.txt", [b"alpha echo", b"alpha echo foxtrot"])]
    order, cursors = [], {p: 0 for p, _ in docs}
    while any(cursors[p] < len(r) for p, r in docs):
        for p, revs in docs:
            if cursors[p] < len(revs):
                order.append((p, cursors[p], revs[cursors[p]]))
                cursors[p] += 1
    manifest = dict(kind="adversarial", repo="synthetic", pin="0" * 40, baseline="0" * 40,
                    license="in-repo fixture", salt="CDG-R240-adversarial", window=len(order),
                    requested_paths=2, selected_paths=["a.txt", "b.txt"], excluded_deleted=[],
                    retained_paths=["a.txt", "b.txt"], changed_paths=2,
                    cutoffs=[2, len(order)],
                    first_parent_path_touch_snapshots=[], committer_timestamp_regressions=0,
                    origins=[dict(g=g, path=p, ordinal=i, commit="%040x" % g, committer_unix=g,
                                  blob_sha1=git_blob(raw), source_sha256=ba.sha(raw).hex(),
                                  bytes=len(raw))
                             for g, (p, i, raw) in enumerate(order, 1)])
    path = folder / "tiny.sqlite"
    db = ba.integrated_setup(path, ext, manifest)
    for g, (p, i, raw) in enumerate(order, 1):
        ba.append_policy(db, p, raw, (manifest["origins"][g - 1]["commit"], g, git_blob(raw)), "snapshot")
    db.execute("BEGIN")
    body, digest = ba.issue(db, ("alpha",), "AND", manifest["cutoffs"][-1])
    db.commit()
    return path, manifest, order, body, digest


def txn(db, fn):
    """Run fn inside an explicit read transaction; always roll back."""
    if db.in_transaction:
        db.rollback()
    db.execute("BEGIN")
    try:
        return fn()
    finally:
        db.rollback()


def strict_verify(got, expected, tol=1e-11):
    """Hardened scorer comparator: finite values, no duplicates, exact order.

    The frozen `rank_replay.verify` compares scores with `abs(x-y) > tol`; a NaN
    comparison is false, so a NaN score passes. This predicate rejects nonfinite
    scores, duplicate generations, unsorted score order and sign violations before
    any tolerance is applied.
    """
    if [g for g, _s in got] != [g for g, _s in expected]:
        raise AssertionError("ordered rank mismatch")
    if len({g for g, _s in got}) != len(got):
        raise AssertionError("duplicate generation in ranked hits")
    previous = None
    worst = 0.0
    for (g, score), (_eg, expect) in zip(got, expected):
        if not (math.isfinite(score) and math.isfinite(expect)):
            raise AssertionError("nonfinite score at generation %d" % g)
        if score > 0:
            raise AssertionError("score sign violation at generation %d" % g)
        if previous is not None and score < previous:
            raise AssertionError("scores not ascending at generation %d" % g)
        previous = score
        worst = max(worst, abs(score - expect))
    if worst > tol:
        raise AssertionError("score mismatch %.3e" % worst)
    return worst


def detected(fn):
    try:
        out = fn()
    except Exception as exc:
        return True, "%s: %s" % (type(exc).__name__, exc)
    if isinstance(out, tuple) and len(out) == 2:
        return bool(out[0]), str(out[1])
    if isinstance(out, bool):
        return out, ("returned %r" % (out,))
    if isinstance(out, int):
        return out != 0, ("returned exit code %d" % out)
    return False, "accepted silently (%r)" % (out,)


def controls(folder, ext):
    rows = []
    addition = []

    def add(name, path, corruption, fn, note=""):
        ok, detail = detected(fn)
        rows.append(dict(control=name, path=path, corruption=corruption,
                         detected=ok, verdict="DETECTED" if ok else "DEFECT", detail=detail, note=note))

    # ---- 1. scorer comparator --------------------------------------------------
    expected = [(1, -1.5), (2, -2.5), (3, -2.5)]
    add("missing_ranked_hit", "rank_replay.verify", "drop the last hit",
        lambda: rr.verify(expected[:-1], expected))
    add("extra_ranked_hit", "rank_replay.verify", "append an unseen hit",
        lambda: rr.verify(expected + [(4, -9.0)], expected))
    add("reordered_ties", "rank_replay.verify", "swap two equal-score hits",
        lambda: rr.verify([(1, -1.5), (3, -2.5), (2, -2.5)], expected))
    add("incorrect_score_sign", "rank_replay.verify", "negate every score",
        lambda: rr.verify([(g, -s) for g, s in expected], expected))
    add("perturbed_scores", "rank_replay.verify", "add 1e-3 to one score",
        lambda: rr.verify([(1, -1.5 + 1e-3), (2, -2.5), (3, -2.5)], expected))
    add("nan_score", "rank_replay.verify", "replace a score with NaN",
        lambda: rr.verify([(1, float("nan")), (2, -2.5), (3, -2.5)], expected))
    add("infinity_score", "rank_replay.verify", "replace a score with -inf",
        lambda: rr.verify([(1, float("-inf")), (2, -2.5), (3, -2.5)], expected))
    add("nan_score_hardened", "adversarial.strict_verify", "replace a score with NaN",
        lambda: strict_verify([(1, float("nan")), (2, -2.5), (3, -2.5)], expected),
        note="hardened predicate proposed by R240")
    add("duplicate_hit", "rank_replay.verify", "repeat one generation",
        lambda: rr.verify([(1, -1.5), (1, -1.5), (2, -2.5)], expected))

    # ---- 2. receipt replay -----------------------------------------------------
    path, manifest, order, body, digest = tiny_archive(folder, ext)
    db = ba.connect(path, ext)

    def replay_with(mutate):
        def run():
            b = copy.deepcopy(body)
            mutate(b)
            return txn(db, lambda: ba.replay(db, b, digest))
        return run

    add("receipt_score_tamper", "active_rank.replay", "flip a hit score",
        replay_with(lambda b: b["hits"][0].__setitem__("score_hex", "0x1.0p+0")))
    add("receipt_body_digest_tamper", "active_rank.replay", "flip the commitment digest",
        lambda: txn(db, lambda: ba.replay(db, body, "0" * 64)))
    add("receipt_cutoff_tamper", "active_rank.replay", "change the cutoff",
        replay_with(lambda b: b.__setitem__("cutoff", 1)))
    add("receipt_source_tamper", "active_rank.replay", "alter a hit source digest",
        replay_with(lambda b: b["hits"][0].__setitem__("source_sha256", "0" * 64)))

    def recomputed_tamper():
        b = copy.deepcopy(body)
        b["hits"][0]["source_sha256"] = "0" * 64
        bad_digest = ba.sha(ba.canonical(b)).hex()
        return txn(db, lambda: ba.replay(db, b, bad_digest))

    add("receipt_recomputed_commitment", "active_rank.replay",
        "tamper body and recompute its digest", recomputed_tamper)

    # ---- 3. origin and archive audits -----------------------------------------
    def origin_tamper():
        def body_():
            db.execute("UPDATE origin SET commit_sha1=? WHERE g=1", ("f" * 40,))
            return ba.assert_origin(db, manifest)
        return txn(db, body_)

    add("origin_row_tamper", "budget_archive.assert_origin", "rewrite a Git origin row", origin_tamper)

    def manifest_tamper():
        bad = copy.deepcopy(manifest)
        bad["window"] = bad["window"] + 1
        return txn(db, lambda: ba.assert_origin(db, bad))

    add("input_manifest_tamper", "budget_archive.assert_origin",
        "change the asserted manifest", manifest_tamper)

    def audit_missing_row():
        def body_():
            db.execute("DELETE FROM revisions WHERE generation=1")
            return ba.audit(db)
        return txn(db, body_)

    add("missing_archive_row", "budget_archive.audit", "delete one generation", audit_missing_row)

    # duplicate-content multiplicity: a positive control and its detection
    mult = []
    before = txn(db, lambda: db.execute(
        "SELECT count(*) FROM docs WHERE docs MATCH '\"alpha\"'").fetchone()[0])
    mult.append(dict(duplicate_content_documents=before,
                     note="identical contents are stored once and still count per revision"))
    rows.append(dict(control="duplicate_content_multiplicity", path="budget_archive.audit",
                     corruption="none (positive control)", detected=True, verdict="INFO",
                     detail=json.dumps(mult), note="multiplicity is counted per active revision"))
    db.close()

    # ---- 4. evidence digests ---------------------------------------------------
    frozen_path = ROOT / "validation" / "cohort_manifest.json"
    frozen = json.loads(frozen_path.read_text())
    original_freeze = verify_evidence.FREEZE

    def evidence_control(mutate, label, path_label):
        def run():
            data = copy.deepcopy(frozen)
            mutate(data)
            tmp = folder / ("cohort-" + label + ".json")
            tmp.write_text(json.dumps(data))
            verify_evidence.FREEZE = tmp
            try:
                return verify_evidence.main([])
            finally:
                verify_evidence.FREEZE = original_freeze
        return run

    add("evidence_manifest_digest", "verify_evidence.main", "alter a frozen dataset digest",
        evidence_control(lambda d: d["cohorts"]["cpython"].__setitem__(
            "dataset_manifest_sha256", "0" * 64), "m", "digest"))
    add("evidence_query_plan_digest", "verify_evidence.main", "alter a frozen query-plan digest",
        evidence_control(lambda d: d["cohorts"]["cpython"].__setitem__(
            "query_plan_sha256", "1" * 64), "p", "plan"))

    # ---- 5. reproduction comparator -------------------------------------------
    runs = ROOT / "validation" / "evidence" / "runs"
    donor = next((d for d in sorted(runs.iterdir()) if (d / "result.json").exists()), None)
    if donor is None:
        add("reproduction_arm_missing", "verify_reproduction.main", "no donor run present",
            lambda: False, note="not executed")
    else:
        tmp_runs = folder / "runs"
        tmp_runs.mkdir(exist_ok=True)

        def repro_control(mutate, name):
            def run():
                target = tmp_runs / name
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(donor, target)
                if mutate(target) == "skip":
                    pass
                verify_reproduction.RUNS = tmp_runs
                verify_reproduction.OUT = folder / (name + ".json")
                return verify_reproduction.main([])
            return run

        def drop_arm(target):
            result = json.loads((target / "result.json").read_text())

            def strip(node):
                if isinstance(node, dict) and "policies" in node and len(node["policies"]) > 1:
                    node["policies"].pop(sorted(node["policies"])[0])
                    return True
                if isinstance(node, dict):
                    return any(strip(v) for v in node.values())
                if isinstance(node, list):
                    return any(strip(v) for v in node)
                return False
            if not strip(result):
                raise RuntimeError("donor has no arm map to strip")
            (target / "result.json").write_text(json.dumps(result))

        add("reproduction_arm_missing", "verify_reproduction.main",
            "remove one arm from a recorded result", repro_control(drop_arm, "mut-arm"))

        def bump_total(target):
            result = json.loads((target / "result.json").read_text())

            def first(node):
                if isinstance(node, dict):
                    for k in sorted(node):
                        if k.endswith("_bytes") and isinstance(node[k], int):
                            node[k] += 4096
                            return True
                        if first(node[k]):
                            return True
                if isinstance(node, list):
                    return any(first(v) for v in node)
                return False
            if not first(result):
                raise RuntimeError("no byte field to alter")
            (target / "result.json").write_text(json.dumps(result))

        add("reproduction_altered_total", "verify_reproduction.main",
            "add 4 KiB to a recorded byte total", repro_control(bump_total, "mut-total"))

        def drop_metadata(target):
            (target / "metadata.json").unlink()

        add("reproduction_missing_metadata", "verify_reproduction.main",
            "delete metadata.json from a run", repro_control(drop_metadata, "mut-meta"))

    # ---- 6. run recorder ------------------------------------------------------
    record = ROOT / "validation" / "run_record.py"
    record_dropped = (folder / "record-out").as_posix()
    proc = subprocess.run([sys.executable, str(record), "--id", "R240-CTRL", "--result",
                           (folder / "absent.json").as_posix(), "--",
                           sys.executable, "-c", "print(1)"],
                          capture_output=True, text=True)
    rows.append(dict(control="missing_result_file", path="run_record.py",
                     corruption="declare a result path that the subprocess never writes",
                     detected=proc.returncode != 0, verdict="DETECTED" if proc.returncode else "DEFECT",
                     detail=(proc.stderr or proc.stdout).strip()[-300:], note=""))

    existing = next((d.name for d in runs.iterdir() if d.is_dir()), None)
    if existing:
        proc = subprocess.run([sys.executable, str(record), "--id", existing, "--",
                               sys.executable, "-c", "print(1)"],
                              capture_output=True, text=True)
        rows.append(dict(control="stale_run_id_overwrite", path="run_record.py",
                         corruption="reuse an existing run id", detected=proc.returncode != 0,
                         verdict="DETECTED" if proc.returncode else "DEFECT",
                         detail=(proc.stderr or proc.stdout).strip()[-300:], note=""))

    # ---- 7. Phase 5 reference comparator --------------------------------------
    fixtures = sorted((ROOT / "research" / "round-240" / "raw").glob("production-fixture.json"))
    comparator = HERE / "reference" / "compare.py"
    if fixtures:
        production = json.loads(fixtures[0].read_text())
        reference_path = ROOT / "research" / "round-240" / "raw" / "reference-fixture.json"
        reference = json.loads(reference_path.read_text())
        fixture_path = ROOT / "research" / "round-240" / "fixtures" / "fixture.json"

        def compare_control(mutate, name):
            def run():
                prod = copy.deepcopy(production)
                ref = copy.deepcopy(reference)
                mutate(prod, ref)
                p = folder / (name + "-prod.json")
                r = folder / (name + "-ref.json")
                p.write_text(json.dumps(prod))
                r.write_text(json.dumps(ref))
                out = folder / (name + "-cmp.json")
                proc = subprocess.run([sys.executable, str(comparator), "--production", str(p),
                                       "--reference", str(r), "--fixture", str(fixture_path),
                                       "--out", str(out)], capture_output=True, text=True)
                if out.exists():
                    verdict = json.loads(out.read_text())
                    return verdict["verdict"] == "FAIL" and verdict["failure_count"] > 0, \
                        "verdict=%s failures=%d stderr=%s" % (verdict["verdict"],
                                                              verdict["failure_count"],
                                                              proc.stderr.strip()[-200:])
                return False, "no verdict written; stderr=%s" % proc.stderr.strip()[-300:]
            return run

        def drop_ref_hit(prod, ref):
            ref["receipts"][0]["body"]["hits"] = ref["receipts"][0]["body"]["hits"][1:]

        def add_ref_hit(prod, ref):
            ref["receipts"][0]["body"]["hits"].append(
                dict(g=10 ** 6, article="ghost.txt", ordinal=0, source_sha256="0" * 64,
                     score_hex="-0x1.0p+0"))

        def nan_ref(prod, ref):
            ref["receipts"][0]["body"]["hits"][0]["score_hex"] = "nan"

        def df_tamper(prod, ref):
            ref["receipts"][0]["body"]["phrase_df"][0] += 1

        def sign_tamper(prod, ref):
            h = ref["receipts"][0]["body"]["hits"]
            if h:
                h[0]["score_hex"] = h[0]["score_hex"].lstrip("-")

        def tie_swap(prod, ref):
            h = ref["receipts"][0]["body"]["hits"]
            if len(h) >= 2:
                h[0], h[1] = h[1], h[0]

        add("comparator_missing_hit", "reference/compare.py", "drop a reference hit",
            compare_control(drop_ref_hit, "miss"))
        add("comparator_extra_hit", "reference/compare.py", "add an unseen reference hit",
            compare_control(add_ref_hit, "extra"))
        add("comparator_nan_score", "reference/compare.py", "set a reference score to NaN",
            compare_control(nan_ref, "nan"))
        add("comparator_df_mismatch", "reference/compare.py", "increment a document frequency",
            compare_control(df_tamper, "df"))
        add("comparator_sign_flip", "reference/compare.py", "drop the sign of a score",
            compare_control(sign_tamper, "sign"))
        add("comparator_tie_order", "reference/compare.py", "swap two ranked positions",
            compare_control(tie_swap, "tie"))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extension", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    ext = args.extension.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        rows = controls(Path(tmp), ext)
    defects = [r for r in rows if r["verdict"] == "DEFECT"]
    detected_n = sum(1 for r in rows if r["verdict"] == "DETECTED")
    verdict = "PASS" if not defects else "FAIL_WITH_DEFECTS"
    result = dict(round=240, phase=6, controls=rows, detected=detected_n,
                  defects=len(defects), info=sum(1 for r in rows if r["verdict"] == "INFO"),
                  verdict=verdict,
                  limits=["controls exercise the verification code paths, not the archive writer's crash behaviour",
                          "a DEFECT means the production predicate accepted a corrupted input; it is a finding, not a pass",
                          "the reference comparator is R240 code, not a frozen publication path"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    for r in rows:
        print("%-32s %-34s %s" % (r["control"], r["path"], r["verdict"]))
    print("detected=%d defects=%d info=%d verdict=%s" %
          (detected_n, len(defects), result["info"], verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
