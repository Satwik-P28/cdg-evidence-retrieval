"""Corrected Stage 2 analysis for CDG-RQ-003 (repair revision for PR #163).

This script reads the **unchanged** frozen ``measurements.csv``, verifies its
SHA-256, documents the erroneous derived column, and writes
``corrected-analysis.json``.  Nothing else is written, and the recorded
``results.json`` is preserved as-is; the artifact names the keys it supersedes.

Why a separate artifact instead of an edited ``results.json``: the frozen run's
CSV is evidence.  Its ``w128_s`` column is wrong (correction B1), so it must not
be silently rewritten.  Recomputing from the recorded component columns keeps
the evidence and the arithmetic auditable and separate.

Corrections B2, B3, B5, B6, B7 and B8 are document and code corrections and are
recorded in ``CORRECTIONS.md``; this script only performs the parts that can be
computed: the corrected W(128), the corrected control selection, the corrected
gates, and the corrected per-slice numbers.

Usage::

    cd research/cdg-rq-003 && python3 corrected_analysis.py
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import analyze  # noqa: E402
import benchmark  # noqa: E402

CSV_NAME = "measurements.csv"
ARTIFACT_NAME = "corrected-analysis.json"
CSV_SHA256_EXPECTED = "19ae74c7eb3e41e26c38beae4695a5c7064530ec996b9484a8c05d1c9022ae83"
RECORDED_FIELDS = (
    "instance_id",
    "family",
    "L",
    "n_old",
    "n_new",
    "regions",
    "density",
    "edit_type",
    "requested_length",
    "seed",
    "arm",
    "alignment_s",
    "build_s",
    "query_median_s",
    "query_p90_s",
    "w128_s",
    "mismatches",
    "materialized_tokens",
    "stored_tokens",
    "serialized_bytes",
    "affected_starts",
    "processed",
    "nodes",
    "cancellation_rate",
    "peak_build_mem_bytes",
)

ERRONEOUS_COLUMN = {
    "column": "w128_s",
    "recorded_expression": "alignment_s + build_s + 128 * query_median_s",
    "why_wrong": (
        "query_median_s is the median wall time of one full 128-phrase batch, "
        "not of one query. Multiplying it by 128 charged 128 batches (16,384 "
        "queries) to the 128-query budget, so every recorded amortized cost was "
        "inflated by 127 batches of query time."
    ),
    "correct_expressions": {
        "w128_s": "alignment_s + build_s + query_median_s",
        "inflation": "recorded_w128_s - corrected_w128_s = 127 * query_median_s",
    },
    "still_valid_columns": [
        "alignment_s",
        "build_s",
        "query_median_s (as a batch total)",
        "query_p90_s (as a batch total)",
        "serialized_bytes",
        "materialized_tokens",
        "stored_tokens",
        "affected_starts",
        "processed",
        "nodes",
        "mismatches",
        "cancellation_rate",
        "peak_build_mem_bytes",
    ],
    "unchanged_file": CSV_NAME,
}


def sha256_of(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def pool(rows) -> dict:
    table: dict[str, dict] = {}
    for row in rows:
        entry = table.setdefault(
            row["arm"],
            {
                "instances": 0,
                "build_and_alignment_s": 0.0,
                "build_only_s": 0.0,
                "alignment_s": 0.0,
                "query_batch_s": 0.0,
                "w128_s": 0.0,
                "serialized_bytes": 0,
                "materialized_tokens": 0,
                "stored_tokens": 0,
                "affected_starts": 0,
                "mismatches": 0,
            },
        )
        entry["instances"] += 1
        entry["build_only_s"] += row["build_s"]
        entry["alignment_s"] += row["alignment_s"]
        entry["build_and_alignment_s"] += row["build_s"] + row["alignment_s"]
        entry["query_batch_s"] += row["query_median_s"]
        entry["w128_s"] += benchmark.w_of(row)
        entry["serialized_bytes"] += row["serialized_bytes"]
        entry["materialized_tokens"] += row["materialized_tokens"]
        entry["stored_tokens"] += row["stored_tokens"]
        entry["affected_starts"] += row["affected_starts"]
        entry["mismatches"] += row["mismatches"]
    for entry in table.values():
        for key in (
            "build_and_alignment_s",
            "build_only_s",
            "alignment_s",
            "query_batch_s",
            "w128_s",
        ):
            entry[key] = round(entry[key], 6)
    return table


def median_ratio(rows, control: str) -> float:
    index: dict[str, dict] = {}
    for row in rows:
        if row["family"] != "synth":
            continue
        index.setdefault(row["instance_id"], {})[row["arm"]] = row
    ratios = []
    for arms in index.values():
        if "F" not in arms or control not in arms:
            continue
        f_cost = benchmark.w_of(arms["F"])
        ratios.append(benchmark.w_of(arms[control]) / f_cost if f_cost else 0.0)
    ratios.sort()
    return statistics.median(ratios) if ratios else 0.0


def compare(table, control: str) -> dict:
    f = table["F"]
    c = table[control]
    return {
        "control": control,
        "bytes_reduction": 1 - f["serialized_bytes"] / c["serialized_bytes"],
        "token_reduction_recorded_counters": 1
        - f["materialized_tokens"] / c["materialized_tokens"],
        "w128_speedup_pooled": c["w128_s"] / f["w128_s"],
        "f_w128_s": f["w128_s"],
        "control_w128_s": c["w128_s"],
    }


def slice_report(rows, field, value) -> dict:
    subset = [row for row in rows if row["family"] == "synth" and row[field] == value]
    table = pool(subset)
    control = min(
        ("C", "D", "E", "E2"), key=lambda arm: table[arm]["w128_s"]
    )
    out = {
        "instances": table["F"]["instances"],
        "strongest_control_under_frozen_rule": control,
        "f_vs_selected_control": compare(table, control),
        "f_vs_E2": compare(table, "E2"),
        "arms": table,
    }
    return out


def main() -> int:
    csv_path = os.path.join(HERE, CSV_NAME)
    digest = sha256_of(csv_path)
    if digest != CSV_SHA256_EXPECTED:
        raise SystemExit(
            f"{CSV_NAME} digest {digest} does not match the frozen evidence digest "
            f"{CSV_SHA256_EXPECTED}; refusing to analyse a modified CSV"
        )
    rows = analyze.load_rows(csv_path)
    arms = sorted({row["arm"] for row in rows})
    families = sorted({row["family"] for row in rows})

    synth_rows = [row for row in rows if row["family"] == "synth"]
    synth = pool(synth_rows)
    control = min(("C", "D", "E", "E2"), key=lambda arm: synth[arm]["w128_s"])
    f_vs_control = compare(synth, control)
    f_vs_e2 = compare(synth, "E2")
    median_speedup = median_ratio(rows, control)
    median_speedup_e2 = median_ratio(rows, "E2")

    inflation = {}
    for arm in arms:
        recorded = sum(row["w128_s"] for row in synth_rows if row["arm"] == arm)
        corrected = synth[arm]["w128_s"]
        inflation[arm] = {
            "recorded_w128_s": round(recorded, 6),
            "corrected_w128_s": corrected,
            "recorded_over_corrected": round(recorded / corrected, 6) if corrected else None,
        }

    family_report = {}
    for family in families:
        table = pool([row for row in rows if row["family"] == family])
        local = min(("C", "D", "E", "E2"), key=lambda arm: table[arm]["w128_s"])
        family_report[family] = {
            "pooled": table,
            "strongest_control_under_frozen_rule": local,
            "f_vs_selected_control": compare(table, local),
            "f_vs_E2": compare(table, "E2"),
        }

    gates = {
        "G1_originality": {
            "status": "PROVISIONAL",
            "note": (
                "No identical published contract was found in Stage 0. Absence of a "
                "matching publication is not proof of algorithmic novelty, and the "
                "mechanism composes known parts (alignment complement, subtractive "
                "tail counting, weighted suffix-link aggregation)."
            ),
        },
        "G2_correctness": {
            "status": "SUPPORTED_BY_PROOF_AND_RECORDED_TESTS",
            "note": (
                "The proof and the recorded test log support exactness. The "
                "independent review did not repeat the execution, so this is not an "
                "independent replication."
            ),
            "mismatches_recorded": sum(row["mismatches"] for row in rows),
        },
        "G3_property": {
            "status": "CORRECTED_IN_THIS_REVISION",
            "note": (
                "The original interval-length lemma was wrong by one: a mid interval "
                "has length at least L-1, not L. The repaired derivation still gives "
                "S <= 3A + 4(L-1), but it is a representation-size bound and not a "
                "construction-time bound."
            ),
            "corrected_bound": "S <= 3A + 4(L-1)",
        },
        "G4_bytes": {
            "status": "FAIL_AGAINST_THE_CORRECTED_SELECTED_CONTROL",
            "note": (
                "Under the frozen control rule the selected control is the arm with "
                "the smallest pooled W(128). After correction B1 that arm is E2, and "
                "F is larger in serialized bytes than E2."
            ),
            "selected_control": control,
            "f_vs_selected_control": f_vs_control,
            "f_vs_E2": f_vs_e2,
            "threshold": 0.20,
        },
        "G5_tokens": {
            "status": "NARROWER_METRIC_SUPPORTED_ACCOUNTING_CORRECTED",
            "note": (
                "The 83.0% figure holds for the recorded counters only. F's counter "
                "is surviving correction symbols (post-cancellation, excluding raw "
                "slice copies, hashing, sorting, verification and automaton work); "
                "E2's counter is compared plus copied symbols during insertion. This "
                "is not an 83.0% reduction in total construction work."
            ),
            "token_reduction_recorded_counters": f_vs_control[
                "token_reduction_recorded_counters"
            ],
            "threshold": 0.25,
        },
        "G6_speed": {
            "status": "FAIL",
            "note": "Fails more decisively after correction B1, not less.",
            "pooled_speedup": f_vs_control["w128_speedup_pooled"],
            "median_speedup": median_speedup,
            "pooled_speedup_vs_E2": f_vs_e2["w128_speedup_pooled"],
            "median_speedup_vs_E2": median_speedup_e2,
            "threshold": 1.25,
        },
        "G7_bound": {
            "status": "SUPPORTED_WITH_COMPLEXITY_QUALIFICATION",
            "note": (
                "Exactness has no approximation path, and the no-region case still "
                "gives S = O(n + n'). The size bound does not imply linear total "
                "construction time; verification, hashing, sorting and automaton "
                "construction are outside the symbol counter."
            ),
        },
        "G8_both_families": {
            "status": "INCOMPLETE",
            "note": (
                "Evidence collection is incomplete: the second committed-text family "
                "(git-source) produced zero pairs at the pinned commit, so the "
                "advantage was shown on one committed-text family only."
            ),
            "families_available": [name for name in families],
        },
    }

    artifact = {
        "artifact": ARTIFACT_NAME,
        "generated_by": "corrected_analysis.py",
        "repair_revision_for": "PR #163",
        "scope": (
            "Corrected arithmetic and corrected status wording for CDG-RQ-003. No "
            "benchmark was rerun, no threshold, arm, instance or metric definition "
            "was changed, and no corpus was changed."
        ),
        "input": {
            "path": CSV_NAME,
            "sha256": digest,
            "sha256_expected": CSV_SHA256_EXPECTED,
            "sha256_matches_expected": digest == CSV_SHA256_EXPECTED,
            "rows": len(rows),
            "instances": len({row["instance_id"] for row in rows}),
            "arms": arms,
            "families": families,
            "fields": list(RECORDED_FIELDS),
        },
        "erroneous_derived_column": ERRONEOUS_COLUMN,
        "recorded_inflation_by_arm": inflation,
        "supersedes": {
            "file": "results.json",
            "kept_unchanged": True,
            "keys_superseded": [
                "synthetic_pooled[*].w128_s",
                "strongest_control",
                "f_vs_control.w128_speedup_pooled",
                "f_vs_control.w128_speedup_median",
                "families[*].pooled[*].w128_s",
                "families[*].strongest_control",
                "families[*].f_vs_local_control.w128_speedup",
                "gates_measured_here.G4_bytes.pass",
                "gates_measured_here.G6_speed.*",
            ],
            "keys_not_superseded": [
                "serialized_bytes",
                "materialized_tokens",
                "stored_tokens",
                "affected_starts",
                "processed",
                "mismatches",
                "peak_build_mem_bytes",
                "breakdown_by_L[*].arms[*].serialized_bytes",
            ],
            "reason": (
                "results.json is the frozen run's recorded output. It is preserved as "
                "evidence, and its derived W(128) figures are superseded here rather "
                "than rewritten. It carries no elapsed-time field: the 2,004.3 s figure "
                "comes from the original author-reported execution record and is not a "
                "field of the committed artifact (correction C3)."
            ),
        },
        "pooled_synthetic": synth,
        "strongest_control_under_frozen_rule": control,
        "f_vs_selected_control": f_vs_control,
        "f_vs_E2": f_vs_e2,
        "median_speedup_selected_control": median_speedup,
        "median_speedup_E2": median_speedup_e2,
        "families": family_report,
        "breakdown_by_L": {
            str(L): slice_report(rows, "L", L) for L in benchmark.L_VALUES
        },
        "breakdown_by_density": {
            str(density): slice_report(rows, "density", density)
            for density in benchmark.DENSITIES
        },
        "breakdown_by_edit_type": {
            kind: slice_report(rows, "edit_type", kind)
            for kind in benchmark.EDIT_TYPES
        },
        "counter_notes": {
            "materialized_tokens": (
                "Arm-specific. A and B record 0 (no representation). C records 0 "
                "(positions only). D/E record A*L per-context copies. E2 records "
                "compared plus copied symbols during insertion. F records surviving "
                "correction symbols plus tails after cancellation. The counters are "
                "not a common work measure."
            ),
            "serialized_bytes": (
                "Each arm encodes its own state. No encoder stores the pair's token "
                "vocabulary, so every decoded structure still needs the same "
                "vocabulary map to interpret token ids. Formats differ: SBC1 states "
                "with signed masses and transitions; RDX1 radix nodes with labels; "
                "TRI1 one symbol per node; DNG1 context lists; CFC1 start lists; arm B "
                "reuses cdg.SharedIndex.encode()."
            ),
            "alignment_s": (
                "Synthetic instances are charged only token-by-token verification of "
                "the generator's edit script; committed instances are charged full "
                "difflib alignment construction. The pools are not comparable on this "
                "component."
            ),
            "build_s": (
                "F's build includes an extra alignment re-verification and its own "
                "serialization; arms C, D, E and E2 serialize lazily outside the "
                "timed build. The construction comparison is not matched."
            ),
        },
        "status_distinctions": {
            "G8_evidence_collection": "INCOMPLETE",
            "overall_positive_hypothesis": "NOT ESTABLISHED",
            "owner_research_continuation_decision": "KILL",
        },
    }

    out_path = os.path.join(HERE, ARTIFACT_NAME)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(artifact, handle, indent=2, sort_keys=True)

    print(f"csv_sha256={digest}")
    print(f"selected_control={control}")
    print(json.dumps(f_vs_control, indent=2, sort_keys=True))
    print("median_speedup_selected=%.3f" % median_speedup)
    print(json.dumps(f_vs_e2, indent=2, sort_keys=True))
    print("median_speedup_E2=%.3f" % median_speedup_e2)
    for family, report in family_report.items():
        print(family, report["strongest_control_under_frozen_rule"],
              json.dumps(report["f_vs_selected_control"], sort_keys=True))
    for L, report in artifact["breakdown_by_L"].items():
        print("L=" + L, report["strongest_control_under_frozen_rule"],
              json.dumps(report["f_vs_E2"], sort_keys=True))
    for density, report in artifact["breakdown_by_density"].items():
        print("d=" + density, report["strongest_control_under_frozen_rule"],
              json.dumps(report["f_vs_E2"], sort_keys=True))
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
