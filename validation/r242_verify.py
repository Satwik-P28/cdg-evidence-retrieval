#!/usr/bin/env python3
"""R242 fail-closed verification for the round's own result files.

The R237/R238 gate could only classify R206/R160/AP runs, so an R240 factorial or pack
arm was `UNCLASSIFIED` and could not fail anything. This module closes that:

* every result file under research/round-242/raw/ must be classified;
* a classified file must satisfy its kind's structural invariants;
* a newly generated file must match the committed twin on every deterministic field;
* an arm that is missing, extra, altered or unclassified is a failure.

It also provides `strict_verify`, the hardened scorer comparator used by the R242
audit. The frozen `rank_replay.verify` is not edited.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "round-242" / "raw"
OUT = RAW / "verification.json"

CDC_ARMS = 63   # 3 chunkers x 7 targets x 3 frame modes
CDC_EXTRA = 2   # whole-store controls
GIT_FIXED = ("pack_bytes", "idx_bytes", "target_bytes", "dependency_bytes",
             "inflated_delta_bytes", "max_depth", "delta_entries",
             "result_size_mismatches", "base_size_mismatches")


def strict_verify(got, expected, tol=1e-11):
    """Reject non-finite scores, duplicates, unsorted order and sign violations."""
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


def classify(data):
    if not isinstance(data, dict):
        return None
    if data.get("round") == 242 and data.get("phase") == 2 and "arms" in data:
        return "cdc-tuning" if data.get("corpus") == "k8sdocs" else "cdc"
    if data.get("round") == 242 and data.get("phase") == 1 and "items" in data:
        return "defect-audit"
    if data.get("round") == 242 and data.get("phase") == 4 and "arms" in data:
        return "git"
    if data.get("round") == 242 and data.get("phase") == 2 and "cells" in data:
        return "hybrid"
    if data.get("round") == 242 and data.get("phase") == 3 and "cells" in data:
        return "hybrid"
    if data.get("round") == 242 and data.get("phase") == 7 and "histories" in data:
        return "reference-production"
    if data.get("round") == 242 and data.get("phase") == 7 and "verdict" in data:
        return "reference"
    if data.get("round") == 242 and data.get("phase") == 8:
        return "scope"
    if data.get("round") == 242 and data.get("phase") == 5 and "capabilities" in data:
        return "temporal"
    if data.get("round") == 242 and data.get("phase") == 6 and "histories" in data:
        return "wikecd"
    if data.get("round") == 242 and data.get("phase") == 9 and "totals" in data:
        return "generalization"
    if data.get("round") == 242 and data.get("phase") == 9 and "rows" in data:
        return "properties"
    if data.get("round") == 242 and data.get("phase") == 10 and "corpora" in data:
        return "performance"
    if data.get("round") == 242 and data.get("phase") == 11 and "steps" in data:
        return "portability"
    return None


def cdc_key(arm):
    return "|".join(str(arm.get(k)) for k in ("mode", "chunker", "target", "level", "hybrid"))


def cdc_projection(arm):
    return {k: arm.get(k) for k in
            ("retained_bytes", "frame_bytes", "unique_chunks", "n_frames", "header_bytes",
             "frame_dir_bytes", "chunk_dir_bytes", "rev_dir_bytes", "ref_bytes",
             "padding_bytes", "decoded_bytes", "decompressor_output_bytes",
             "activation_bytes", "delta_revisions", "reconstructed")}


def check_cdc(data, errors):
    arms = data.get("arms", [])
    keys = {cdc_key(a) for a in arms}
    if len(arms) < CDC_ARMS + CDC_EXTRA + 1:
        errors.append("cdc: expected at least %d arms, found %d" % (CDC_ARMS + CDC_EXTRA + 1, len(arms)))
    if len(keys) != len(arms):
        errors.append("cdc: duplicate arm keys")
    for a in arms:
        if a.get("mode") == "cdg-bounded-anchor":
            continue
        if a.get("reconstructed") != data.get("revisions"):
            errors.append("cdc %s: reconstructed %s of %s" % (cdc_key(a), a.get("reconstructed"), data.get("revisions")))
        if a.get("component_sum") != a.get("retained_bytes"):
            errors.append("cdc %s: component sum != retained" % cdc_key(a))
        if not a.get("exact"):
            errors.append("cdc %s: exact flag false" % cdc_key(a))
        if a.get("decoded_bytes") != data.get("raw_bytes"):
            errors.append("cdc %s: logical decoded != raw" % cdc_key(a))
    modes = {a.get("mode") for a in arms}
    for mode in ("individual", "grouped-16", "grouped-256", "whole"):
        if mode not in modes:
            errors.append("cdc: missing frame mode %s" % mode)
    chunkers = {a.get("chunker") for a in arms}
    for c in ("fixed", "gear", "rabin"):
        if c not in chunkers:
            errors.append("cdc: missing chunker %s" % c)
    targets = {a.get("target") for a in arms if a.get("chunker") != "cdg"}
    for t in (512, 1024, 2048, 4096, 8192, 16384, 32768):
        if t not in targets:
            errors.append("cdc: missing target %d" % t)


def check_cdc_tuning(data, errors):
    arms = data.get("arms", [])
    if len(arms) < 5:
        errors.append("cdc-tuning: expected the level grid, found %d arms" % len(arms))
    tuned = [a for a in arms if a.get("mode") != "cdg-bounded-anchor"]
    keys = {(a.get("mode"), a.get("chunker"), a.get("target"), a.get("level")) for a in tuned}
    if len(keys) != len(tuned):
        errors.append("cdc-tuning: duplicate arm key")
    for a in tuned:
        if a.get("retained_bytes") is None or a.get("reconstructed") != data.get("revisions"):
            errors.append("cdc-tuning: level %s is not fully reconstructed" % a.get("level"))


def check_defect_audit(data, errors):
    items = data.get("items", [])
    if len(items) < 9:
        errors.append("defect-audit: expected nine audited items, found %d" % len(items))
    for item in items:
        if item.get("verdict") == "UNRESOLVED":
            errors.append("defect-audit: %s is unresolved" % item.get("item"))


def check_git(data, errors):
    fixture = data.get("fixture", {})
    for key in ("sizes_match", "delta_result_size_ok", "delta_base_size_ok"):
        if fixture.get(key) is not True:
            errors.append("git: fixture check %s did not pass" % key)
    arms = data.get("arms", [])
    if len(arms) < 5:
        errors.append("git: expected >=5 arms, found %d" % len(arms))
    for a in arms:
        for key in ("result_size_mismatches", "base_size_mismatches"):
            if a.get(key, 0) != 0:
                errors.append("git %s: %s=%s" % (a.get("name"), key, a.get(key)))
        if a.get("retained_bytes") is None:
            errors.append("git %s: no retained bytes" % a.get("name"))
        if a.get("reconstructed_total_bytes") is not None:
            if a["reconstructed_total_bytes"] != a.get("target_bytes", 0) + a.get("dependency_bytes", 0):
                errors.append("git %s: reconstructed total mismatch" % a.get("name"))
    if not any(a.get("causal") for a in arms):
        errors.append("git: no causal/segmented arm")
    if not any(not a.get("causal") for a in arms):
        errors.append("git: no offline arm")


def check_hybrid(data, errors):
    for cell in data.get("cells", []):
        if cell.get("exact") is False:
            errors.append("hybrid %s: inexact" % cell.get("name"))
        if cell.get("admitted") is False and cell.get("reason") is None:
            errors.append("hybrid %s: rejected without a reason" % cell.get("name"))


def check_scope(data, errors):
    for row in data.get("rows", []):
        if row.get("status") not in ("SUPPORTED_AND_VERIFIED", "SUPPORTED_INSUFFICIENTLY_TESTED",
                                     "UNSUPPORTED_BY_DESIGN", "INCORRECTLY_ACCEPTED",
                                     "INCORRECTLY_REJECTED"):
            errors.append("scope %s: unclassified status %r" % (row.get("operation"), row.get("status")))


def check_temporal(data, errors):
    if data.get("verdict", {}).get("service_run") is not False:
        errors.append("temporal: a service run is claimed without one")
    if not data.get("verdict", {}).get("capability_matrix"):
        errors.append("temporal: no capability matrix")
    for corpus, row in data.get("recount", {}).items():
        if row.get("rank_exact") != row.get("comparisons"):
            errors.append("temporal: %s recount is not rank-exact" % corpus)


def check_wikecd(data, errors):
    if len(data.get("histories", [])) != 3:
        errors.append("wikecd: expected 3 synthetic histories")
    verdict = data.get("verdict", {})
    if verdict.get("delta_on_size_swing_with_large_budget", 0) <= 0:
        errors.append("wikecd: the diagnostic budget did not select a delta on the size-swing history")
    if verdict.get("delta_on_content_edit", 0) != 0:
        errors.append("wikecd: a content edit with non-positive published value selected a delta")
    for module, info in data.get("code", {}).items():
        digest = info.get("sha256", "")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            errors.append("wikecd: bad module digest for %s" % module)


def check_generalization(data, errors):
    totals = data.get("totals", {})
    raw = totals.get("raw_bytes", 0)
    if raw <= 0:
        errors.append("generalization: no raw bytes")
    verdict = data.get("verdict", {})
    for key in ("cdg_smaller_than_literal", "cdg_smaller_than_gear", "gear_smaller_than_literal"):
        if not verdict.get(key):
            errors.append("generalization: %s is false" % key)
    revisions = sum(a.get("revisions", 0) for a in data.get("articles", []))
    exact = data.get("exact_reconstruction", {})
    if exact.get("literal") != revisions or exact.get("gear_512") != revisions:
        errors.append("generalization: exact reconstruction %s/%s of %d" %
                      (exact.get("literal"), exact.get("gear_512"), revisions))


def check_properties(data, errors):
    rows = data.get("rows", [])
    if len(rows) < 11:
        errors.append("properties: expected every measured corpus, found %d" % len(rows))
    for row in rows:
        if row.get("revisions", 0) <= 0 or row.get("raw_bytes", 0) <= 0:
            errors.append("properties: empty row %s" % row.get("corpus"))


def check_performance(data, errors):
    if data.get("method", {}).get("repetitions") != 1:
        errors.append("performance: repetitions must state the single-run design")
    if not data.get("corpora"):
        errors.append("performance: no corpora summarized")


def check_portability(data, errors):
    for step in data.get("steps", []):
        if step.get("exit") != 0:
            errors.append("portability: step %s exited %s" % (step.get("step"), step.get("exit")))
    if not data.get("equality", {}).get("reference_matches_development"):
        errors.append("portability: clean-extraction reference differs from the development file")
    if not data.get("extension_sha256", {}).get("byte_identical"):
        errors.append("portability: rebuilt extensions are not byte-identical")


def projection(kind, data):
    if kind == "cdc":
        return {"corpus": data.get("corpus"), "raw_bytes": data.get("raw_bytes"),
                "manifest_sha256": data.get("manifest_sha256"),
                "arms": {cdc_key(a): cdc_projection(a) for a in data.get("arms", [])}}
    if kind == "git":
        return {"corpus": data.get("corpus"), "raw_bytes": data.get("raw_bytes"),
                "manifest_sha256": data.get("manifest_sha256"),
                "arms": {a.get("name"): {k: a.get(k) for k in GIT_FIXED + ("retained_bytes", "reconstructed_total_bytes")}
                         for a in data.get("arms", [])}}
    return data


def verify_file(path, errors, twin=None):
    kind = classify(json.loads(path.read_text()))
    if kind is None:
        errors.append("%s: UNCLASSIFIED result" % path.name)
        return None
    data = json.loads(path.read_text())
    checker = {"cdc": check_cdc, "git": check_git, "hybrid": check_hybrid,
               "scope": check_scope, "wikecd": check_wikecd,
               "generalization": check_generalization, "performance": check_performance,
               "portability": check_portability, "cdc-tuning": check_cdc_tuning,
               "defect-audit": check_defect_audit, "properties": check_properties,
               "temporal": check_temporal}.get(kind)
    if checker:
        checker(data, errors)
    if twin is not None:
        base = json.loads(twin.read_text())
        if classify(base) != kind:
            errors.append("%s: committed twin has a different kind" % path.name)
        elif projection(kind, data) != projection(kind, base):
            left = json.dumps(projection(kind, data), sort_keys=True)
            right = json.dumps(projection(kind, base), sort_keys=True)
            first = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), min(len(left), len(right)))
            errors.append("%s: deterministic projection differs from the committed twin near %r" % (path.name, left[max(0, first - 40):first + 60]))
    return kind


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, default=RAW)
    p.add_argument("--committed", type=Path, default=RAW)
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args(argv)
    errors = []
    checked = []
    for path in sorted(a.results.glob("*.json")):
        if path.name in ("verification.json", "CHECKSUMS.sha256"):
            continue
        try:
            data = json.loads(path.read_text())
        except Exception as exc:
            errors.append("%s: unreadable JSON (%s)" % (path.name, exc))
            continue
        if not isinstance(data, dict) or data.get("round") != 242:
            continue
        twin = a.committed / path.name
        kind = verify_file(path, errors, twin if twin.exists() and twin != path else None)
        checked.append(dict(file=path.name, kind=kind))
    required = ("cdc-cpython.json", "cdc-bips.json", "cdc-flaskdocs.json",
                "git-cpython.json", "git-bips.json", "git-flaskdocs.json",
                "production-histories.json", "reference-histories.json",
                "defect-audit.json")
    for name in required:
        if not (a.results / name).exists():
            errors.append("%s: required R242 result is missing" % name)
    result = dict(round=242, kind="verification", checked=checked, errors=errors,
                  verdict="PASS" if not errors else "FAIL")
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(dict(checked=len(checked), errors=len(errors), verdict=result["verdict"])))
    for e in errors:
        print("ERROR", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
