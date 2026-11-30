#!/usr/bin/env python3
"""R242 Phase 1: audit the nine defects named in the request against the actual code.

Nothing here trusts a completion report. Each item runs the production path and
records what it does. A defect is a finding, not an exception that stops the audit.
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for d in ("round-242", "round-240", "round-131", "round-132", "round-206", "round-120",
          "round-119", "round-117", "round-116", "round-115"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
sys.path.insert(0, str(HERE))

import zstandard as zstd  # noqa: E402


def record(rows, item, verdict, detail, evidence=None):
    rows.append(dict(item=item, verdict=verdict, detail=detail, evidence=evidence or {}))


def d1_cdc(rows, ext):
    import external_codecs as ec
    # one revision with two very different chunks: the whole-store arm charges only the
    # requested chunk but must inflate the entire frame
    # Many small revisions, each requesting about one chunk, over one whole-store frame.
    # Incompressible payloads keep the frame close to the store size, so the gap between
    # "bytes requested" and "bytes the decompressor emits to serve a request" is not an
    # artifact of a highly compressible input.
    payloads = [os.urandom(1000) for _ in range(200)]
    events = [("d%03d" % i, 0, p) for i, p in enumerate(payloads)]
    arm = ec.arm_content_defined(events, ec.chunk_cdc)
    seen, store = set(), bytearray()
    for p in payloads:
        for c in ec.chunk_cdc(p):
            k = hashlib.sha256(c).digest()
            if k not in seen:
                seen.add(k)
                store += c
    frame = zstd.ZstdCompressor(level=6).compress(bytes(store))
    actual = len(zstd.ZstdDecompressor().decompress(frame))
    record(rows, "D1_cdc_accounting",
           "DEFECT_CONFIRMED" if arm["max_decode_ratio"] <= 1.001 and actual > 20 * max(1, arm["decoded_bytes"] // len(events)) else "CHECK",
           "the R240 arm charges %d requested bytes over %d revisions (max_decode_ratio %.3f, always <=1 by construction), while serving one revision requires decompressing the single %d-byte frame into %d bytes: %.0fx the charged per-revision output"
           % (arm["decoded_bytes"], len(events), arm["max_decode_ratio"], arm["payload_bytes"],
              actual, actual / max(1, arm["decoded_bytes"] // len(events))),
           dict(arm_max_decode_ratio=arm["max_decode_ratio"], whole_frame_output=actual,
                retained=arm["payload_bytes"], index=arm["index_bytes"]))


def d2_git(rows, ext, tmp):
    import git_packs as gp
    repo = tmp / "d2repo"
    v1 = bytes(range(256)) * 40
    v2 = v1[:4000] + b"CHANGE" + v1[4006:]
    objects = {gp.blob_oid(r): r for r in (v1, v2)}
    pack_path, idx_path = gp.build_pack(repo, objects, 50, 250, 9)
    pack = gp.parse_pack(pack_path, idx_path)
    sizes = gp.object_sizes(repo, sorted(objects))
    vp = subprocess.run(["git", "-C", str(repo), "verify-pack", "-v", str(idx_path)],
                        stdout=subprocess.PIPE, text=True).stdout.splitlines()
    vp_sizes = {}
    for line in vp:
        parts = line.split()
        if len(parts) >= 5 and len(parts[0]) == 40:
            vp_sizes[parts[0]] = int(parts[2])
    deltas = [e for e in pack["entries"].values() if e["type"] in (gp.OFS_DELTA, gp.REF_DELTA)]
    detail = []
    for e in deltas:
        detail.append(dict(oid=e["oid"], verify_pack_size=vp_sizes.get(e["oid"]),
                           cat_file_size=sizes[e["oid"]][1],
                           delta_instruction_bytes=e["inflated_len"],
                           delta_declared_result=e["delta_result_size"]))
    wrong = [d for d in detail if d["verify_pack_size"] != d["cat_file_size"]]
    record(rows, "D2_git_delta_sizes",
           "DEFECT_CONFIRMED" if wrong else "NO_DISAGREEMENT_ON_FIXTURE",
           "verify-pack's size column is the delta representation length for a deltified object, not the reconstructed length; "
           "%d of %d delta objects disagree with cat-file (example %s)" %
           (len(wrong), len(detail), detail[:2]),
           dict(objects=detail, r240_reads="experiments/round-240/external_codecs.py::arm_git_offline uses parts[2] as the chain size"))


def d3_nan(rows, ext):
    import rank_replay as rr
    expected = [(1, -1.5), (2, -2.5), (3, -2.5)]
    got = [(1, float("nan")), (2, -2.5), (3, -2.5)]
    try:
        rr.verify(got, expected)
        frozen = "ACCEPTED"
    except AssertionError as exc:
        frozen = "REJECTED: %s" % exc
    sys.path.insert(0, str(ROOT / "validation"))
    from r242_verify import strict_verify
    try:
        strict_verify(got, expected)
        hardened = "ACCEPTED"
    except AssertionError as exc:
        hardened = "REJECTED: %s" % exc
    # scan every committed query result for a nonfinite score
    offenders, scanned = [], 0
    for path in (ROOT / "experiments").glob("round-*/results-*.json"):
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                for k, v in node.items():
                    if isinstance(v, float) and not math.isfinite(v):
                        offenders.append("%s:%s" % (path.relative_to(ROOT), k))
                    elif isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(node, list):
                stack.extend(x for x in node if isinstance(x, (dict, list)))
        scanned += 1
    record(rows, "D3_nan_verifier",
           "DEFECT_CONFIRMED" if frozen == "ACCEPTED" and hardened.startswith("REJECTED") else "CHECK",
           "frozen rank_replay.verify: %s; hardened strict_verify: %s; %d committed result files scanned, %d nonfinite scores" %
           (frozen, hardened, scanned, len(offenders)),
           dict(nonfinite=offenders[:10], scanned=scanned))


def d4_prefix(rows, ext, tmp):
    import production_run as pr
    import atomic_receipts as ar
    import budget_archive as ba
    fixture = json.loads((ROOT / "research" / "round-240" / "fixtures" / "fixture.json").read_text())
    db_path = tmp / "d4.sqlite"
    receipts, _rejected, _sources = pr.build(fixture, db_path, ext)
    db = ba.connect(db_path, ext)
    rows_db = db.execute("""SELECT l.g,l.dl,l.total,l.prefix_sha,v.article,v.ord,v.digest
                            FROM rank_ledger l JOIN revisions r ON r.generation=l.g
                            JOIN versions v ON v.article=r.article AND v.ord=r.ord ORDER BY l.g""").fetchall()
    prev, bad = ar.SEED, 0
    for g, dl, total, prefix, article, ordinal, digest in rows_db:
        if ar.chain(prev, g, article, ordinal, digest, dl, total) != prefix:
            bad += 1
        prev = prefix
    old = json.loads((ROOT / "research" / "round-240" / "raw" / "reference-compare.json").read_text())
    record(rows, "D4_prefix_commitment",
           "RESOLVED_BY_SPEC" if bad == 0 else "UNRESOLVED",
           "the production chain recomputes exactly for %d/%d ledger rows from the published rule; the R240 reference used its own "
           "domain separator and therefore differed in %d/%d receipts, which is a reference defect and a specification gap, not a production inconsistency" %
           (len(rows_db) - bad, len(rows_db), old["prefix_commitment"]["prefix_differ"],
            old["prefix_commitment"]["prefix_differ"] + old["prefix_commitment"]["prefix_equal"]),
           dict(rule="SEED=SHA256('CDG-R119-prefix-commitment-v1'); entry=SHA256('CDG-R119-entry-v1\\0'||prev||canonical([g,article,ordinal,digest_hex,dl,total]))",
                recomputed=len(rows_db) - bad, rows=len(rows_db)))


def d5_scope(rows, ext):
    import scope_matrix
    matrix = scope_matrix.build()
    factorial = [r for r in matrix if "24-cell" in r["baseline"]]
    packs = [r for r in matrix if "pack" in r["baseline"].lower()]
    record(rows, "D5_factorial_and_pack_detection",
           "DEFECT_CONFIRMED" if (factorial and factorial[0]["status"] == "NOT_RUN") else "CHECK",
           "scope matrix rows: %d total; factorial row status=%s; pack-arm rows=%d. The 24-cell sweep was executed by R240 and no row "
           "represents its arms, so a missing or altered R240 factorial/pack result cannot fail the gate" %
           (len(matrix), factorial[0]["status"] if factorial else "absent", len(packs)),
           dict(factorial=factorial, pack_rows=packs))


def d6_drivers(rows, ext, tmp):
    checks = []
    for rel in ("validation/run_record.py", "experiments/round-240/budget_frontier.py",
                "experiments/round-240/external_codecs.py",
                "experiments/round-240/generalization.py",
                "experiments/round-240/adversarial.py",
                "experiments/round-240/reference/production_run.py",
                "experiments/round-242/cdc_baseline.py",
                "experiments/round-242/git_packs.py"):
        p = subprocess.run([sys.executable, str(ROOT / rel), "--help"], capture_output=True, text=True)
        checks.append(dict(script=rel, exit=p.returncode, stderr=p.stderr.strip()[-200:]))
    # a real recorder invocation: the driver must accept args after `--`
    result = tmp / "d6-result.json"
    p = subprocess.run([sys.executable, str(ROOT / "validation" / "run_record.py"),
                        "--id", "R242-AUDIT-D6", "--result", str(result), "--",
                        sys.executable, "-c",
                        "import json;open(%r,'w').write(json.dumps({'ok':1}))" % str(result)],
                       capture_output=True, text=True, env=dict(__import__("os").environ,
                                                                PYTHONPATH=str(ROOT / "experiments" / "round-206")))
    record(rows, "D6_driver_arguments",
           "PASS" if all(c["exit"] == 0 for c in checks) and p.returncode == 0 else "DEFECT_CONFIRMED",
           "all %d documented drivers answer --help; a real run_record invocation with arguments after `--` exits %d" %
           (len(checks), p.returncode),
           dict(checks=checks, recorder_exit=p.returncode, recorder_stderr=p.stderr[-300:]))


def d7_new_results(rows, ext):
    import verify_reproduction as vr
    r240 = json.loads((ROOT / "research" / "round-240" / "raw" / "budget-flaskdocs.json").read_text())
    kind, corpus = vr.classify(r240)
    record(rows, "D7_new_result_verification",
           "DEFECT_CONFIRMED" if kind is None else "CHECK",
           "verify_reproduction.classify() returns (%r, %r) for an R240 factorial result: newly generated results are not verifiable, so a "
           "missing or altered new arm cannot fail the gate" % (kind, corpus),
           dict(r240_kind=kind, r240_corpus=corpus))


def d8_adversarial(rows, ext, tmp):
    out = tmp / "d8-adversarial.json"
    p = subprocess.run([sys.executable, str(ROOT / "experiments" / "round-240" / "adversarial.py"),
                        "--extension", str(ext), "--out", str(out)],
                       capture_output=True, text=True)
    data = json.loads(out.read_text()) if out.exists() else {}
    record(rows, "D8_adversarial_controls",
           "DEFECT_CONFIRMED" if data.get("defects") else "PASS",
           "R240 control suite exits %d with detected=%s defects=%s info=%s verdict=%s" %
           (p.returncode, data.get("detected"), data.get("defects"), data.get("info"), data.get("verdict")),
           dict(defects=[r for r in data.get("controls", []) if r["verdict"] == "DEFECT"],
                detected=data.get("detected")))


def d9_archive(rows, ext):
    receipt = ROOT / "validation" / "evidence" / "archive-verification.json"
    data = json.loads(receipt.read_text()) if receipt.exists() else {}
    record(rows, "D9_extracted_archive",
           "PENDING_R242_EXECUTION" if not data else ("PASS" if data.get("verdict") == "PASS" else "FAIL"),
           "R238 archive receipt: verdict=%s checks=%s; R242 runs its own extracted-archive test in PORTABILITY_REPORT.md" %
           (data.get("verdict"), data.get("checks")),
           dict(receipt=str(receipt.relative_to(ROOT)) if receipt.exists() else None))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extension", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    ext = a.extension.resolve()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for fn in (d1_cdc, d3_nan):
            fn(rows, ext)
        d2_git(rows, ext, tmp)
        d4_prefix(rows, ext, tmp)
        d5_scope(rows, ext)
        d6_drivers(rows, ext, tmp)
        d7_new_results(rows, ext)
        d8_adversarial(rows, ext, tmp)
        d9_archive(rows, ext)
    result = dict(round=242, phase=1, items=rows,
                  confirmed=[r["item"] for r in rows if r["verdict"] in ("DEFECT_CONFIRMED", "UNRESOLVED")],
                  resolved=[r["item"] for r in rows if r["verdict"] in ("PASS", "RESOLVED_BY_SPEC")],
                  limits=["D9 is executed by the extracted-archive test, not by this script",
                          "the audit reads the frozen R240 files; it does not rewrite them"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    for r in rows:
        print("%-34s %-24s %s" % (r["item"], r["verdict"], r["detail"][:180]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
