#!/usr/bin/env python3
"""Fail-closed audit of the Phase 0.2A edit-impact artifacts.

Recomputes every reported family mean, headroom and modelled diagnostic from
``measurements.csv`` alone and exits nonzero on any inconsistency.  It never
trusts the summary in ``results.json``: that file is treated as a claim to be
checked.

It enforces the invariants the audit depends on:

* the exact residual-multiplicity identity
  ``residual = affected_old + affected_new - 2 * cancelled`` on every row;
* the modelled decomposition ``no_cancellation_units = (candidate_f_units +
  query_count) / 2`` and ``cancellation_specific_units = no_cancellation_units -
  oracle_h_units``, with zero cancellation implying zero cancellation-specific
  modelled work;
* finite, non-negative values for every timing and modelled-work column, and
  finite claimed values for every required summary metric *before* any numerical
  comparison;
* the family list, transition count and phrase count declared in
  ``protocol.json`` (not a value taken from the results file);
* a shipped-engine cross-check record for every declared family, with an
  explicit check count and an explicit mismatch count.

A single commit containing both the protocol and the results does **not** by
itself establish that the protocol was frozen before the measurements.  This
script checks internal consistency and declared limits; it cannot establish
chronology, and it does not claim to.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOLERANCE_US = 1e-6
TOLERANCE_PCT = 1e-6

REQUIRED_COLUMNS = (
    "corpus_id",
    "family_kind",
    "old_revision_id",
    "new_revision_id",
    "old_source_sha256",
    "new_source_sha256",
    "old_token_count",
    "new_token_count",
    "equal_region_count",
    "changed_token_count",
    "alignment_us",
    "affected_old_starts",
    "affected_new_starts",
    "distinct_affected_windows",
    "cancelled_window_pairs",
    "residual_window_multiplicity",
    "query_count",
    "queries_with_changed_counts",
    "queries_with_unchanged_counts",
    "queries_with_changed_occurrence_positions",
    "baseline_a_query_us",
    "baseline_c_query_us",
    "candidate_e_query_us",
    "candidate_f_query_us",
    "baseline_a_us",
    "baseline_c_us",
    "candidate_e_us",
    "candidate_f_us",
    "oracle_h_us_est",
    "baseline_a_units",
    "baseline_c_units",
    "candidate_e_units",
    "candidate_f_units",
    "oracle_h_units",
    "no_cancellation_units",
    "cancellation_specific_units",
    "metadata_bytes",
    "decoded_bytes",
)

TIMING_COLUMNS = (
    "alignment_us",
    "baseline_a_query_us",
    "baseline_c_query_us",
    "candidate_e_query_us",
    "candidate_f_query_us",
    "baseline_a_us",
    "baseline_c_us",
    "candidate_e_us",
    "candidate_f_us",
    "oracle_h_us_est",
)

WORK_COLUMNS = (
    "baseline_a_units",
    "baseline_c_units",
    "candidate_e_units",
    "candidate_f_units",
    "oracle_h_units",
    "no_cancellation_units",
    "cancellation_specific_units",
    "metadata_bytes",
    "decoded_bytes",
)

REQUIRED_SUMMARY = (
    "mean_incumbent_us",
    "headroom_e_pct",
    "headroom_f_pct",
    "headroom_h_pct",
    "headroom_h_query_pct",
    "mean_build_share_of_incumbent",
    "residual_window_multiplicity",
    "cancelled_window_pairs",
    "mean_no_cancellation_units",
    "mean_cancellation_specific_units",
    "cancellation_specific_pct_of_query_incumbent",
    "composite_modelled_difference_pct",
)


def _is_number(value):
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def finite(value, label, violations):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        violations.append(f"non-numeric or missing {label}")
        return False
    if not math.isfinite(value):
        violations.append(f"non-finite {label}")
        return False
    return True


def expected_workload(protocol):
    """Family ids, transition count and phrase count, read from the protocol."""
    families = [entry["id"] for entry in protocol.get("corpora", {}).get("synthetic", [])]
    construction = protocol.get("workload_construction", {})
    return {
        "families": families,
        "transitions": construction.get("transitions_per_family"),
        "phrase_count": construction.get("phrase_count"),
        "lengths": construction.get("query_lengths_tokens"),
    }


def audit_directory(directory: Path) -> list[str]:
    violations: list[str] = []
    protocol_path = directory / "protocol.json"
    measurements_path = directory / "measurements.csv"
    results_path = directory / "results.json"
    for path in (protocol_path, measurements_path, results_path):
        if not path.exists():
            violations.append(f"missing {path.name}")
    if violations:
        return violations

    protocol = json.loads(protocol_path.read_text())
    results = json.loads(results_path.read_text())
    digest = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    if results.get("protocol_sha256") != digest:
        violations.append("results.protocol_sha256 does not match protocol.json")
    if results.get("base_commit") != protocol.get("base_commit"):
        violations.append("results.base_commit does not match the protocol")

    with measurements_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            violations.append(f"measurements.csv missing columns: {missing}")
        rows = [{key: float(value) if _is_number(value) else value for key, value in row.items()} for row in reader]

    if not rows:
        violations.append("no measurement rows")
        return violations

    expected = expected_workload(protocol)
    families_declared = expected["families"]
    if not families_declared:
        violations.append("protocol declares no synthetic family ids")
    if expected["transitions"] is None:
        violations.append("protocol declares no transitions_per_family")
    if expected["phrase_count"] is None:
        violations.append("protocol declares no phrase_count")

    seen = {}
    for row in rows:
        key = (row["corpus_id"], int(row["step"]))
        if key in seen:
            violations.append(f"duplicate row {key}")
        seen[key] = row
        if row["family_kind"] != "synthetic":
            violations.append(f"row {key} is labelled {row['family_kind']!r}, not synthetic")
        if row["corpus_id"] not in families_declared:
            violations.append(f"row {key} has a family the protocol does not declare")
        if expected["phrase_count"] is not None and int(row["query_count"]) != expected["phrase_count"]:
            violations.append(f"row {key} has {row['query_count']} queries, protocol declares {expected['phrase_count']}")

        for column in TIMING_COLUMNS + WORK_COLUMNS:
            if not finite(row.get(column), f"{column} at {key}", violations):
                continue
            if row[column] < 0:
                violations.append(f"negative {column} at {key}")
        for column in ("affected_old_starts", "affected_new_starts", "distinct_affected_windows",
                       "cancelled_window_pairs", "residual_window_multiplicity"):
            if not finite(row.get(column), f"{column} at {key}", violations):
                continue
            if row[column] < 0:
                violations.append(f"negative {column} at {key}")

        # Exact residual-multiplicity identity.
        residual = row["residual_window_multiplicity"]
        recomputed = row["affected_old_starts"] + row["affected_new_starts"] - 2 * row["cancelled_window_pairs"]
        if abs(residual - recomputed) > 1e-9:
            violations.append(
                f"residual multiplicity {residual!r} != affected_old + affected_new - 2*cancelled "
                f"({recomputed!r}) at {key}"
            )
        if row["cancelled_window_pairs"] > min(row["affected_old_starts"], row["affected_new_starts"]):
            violations.append(f"cancelled pairs exceed the smaller affected domain at {key}")

        # The modelled decomposition: cancellation separated from the
        # factor-of-two accounting difference between the F and H work models.
        queries = row["query_count"]
        no_cancel = row["no_cancellation_units"]
        expected_no_cancel = (row["candidate_f_units"] + queries) / 2.0
        if abs(no_cancel - expected_no_cancel) > 1e-9:
            violations.append(
                f"no_cancellation_units {no_cancel!r} != (candidate_f_units + query_count)/2 "
                f"({expected_no_cancel!r}) at {key}"
            )
        cancellation_specific = row["cancellation_specific_units"]
        if abs(cancellation_specific - (no_cancel - row["oracle_h_units"])) > 1e-9:
            violations.append(f"cancellation_specific_units != no_cancellation_units - oracle_h_units at {key}")
        if cancellation_specific < 0:
            violations.append(f"negative cancellation-specific work at {key}")
        if cancellation_specific > no_cancel:
            violations.append(f"cancellation-specific work exceeds the no-cancellation reference at {key}")
        if row["cancelled_window_pairs"] == 0 and cancellation_specific != 0:
            violations.append(
                f"zero cancelled windows but non-zero cancellation-specific work at {key}"
            )
        if row["oracle_h_units"] > no_cancel + 1e-9:
            violations.append(f"gold work exceeds the no-cancellation reference at {key}")

        for full, stage in (
            ("baseline_a_us", "baseline_a_query_us"),
            ("baseline_c_us", "baseline_c_query_us"),
            ("candidate_e_us", "candidate_e_query_us"),
            ("candidate_f_us", "candidate_f_query_us"),
        ):
            if row[full] + TOLERANCE_US < row[stage]:
                violations.append(f"{full} is smaller than {stage} at {key}")
            if abs(row[full] - (row[stage] + row["alignment_us"])) > 1e-3 * max(1.0, row[full]):
                violations.append(f"{full} is not {stage} plus the recorded build cost at {key}")
        if int(row["queries_with_changed_counts"]) + int(row["queries_with_unchanged_counts"]) != int(row["query_count"]):
            violations.append(f"count partition does not add up at {key}")
        if int(row["queries_with_changed_occurrence_positions"]) > int(row["queries_with_unchanged_counts"]):
            violations.append(f"moved-position phrases exceed unchanged-count phrases at {key}")
        new_bound = sum(max(0, int(row["new_token_count"]) - m + 1) for m in (1, 2, 4, 8))
        old_bound = sum(max(0, int(row["old_token_count"]) - m + 1) for m in (1, 2, 4, 8))
        if int(row["affected_new_starts"]) > new_bound:
            violations.append(f"affected_new_starts exceeds the length-summed start count at {key}")
        if int(row["affected_old_starts"]) > old_bound:
            violations.append(f"affected_old_starts exceeds the length-summed start count at {key}")
        if row["alignment_us"] <= 0:
            violations.append(f"zero build cost at {key} is not credible")

    # Family and transition counts, validated against the protocol.
    observed_families = sorted({row["corpus_id"] for row in rows})
    if families_declared and sorted(families_declared) != observed_families:
        violations.append(f"CSV families {observed_families} do not match protocol {sorted(families_declared)}")
    for family in observed_families:
        subset = [row for row in rows if row["corpus_id"] == family]
        if expected["transitions"] is not None and len(subset) != expected["transitions"]:
            violations.append(
                f"{family} has {len(subset)} rows, protocol declares {expected['transitions']}"
            )
        steps = sorted(int(row["step"]) for row in subset)
        if steps != list(range(len(steps))):
            violations.append(f"{family} steps are not contiguous from zero")

    if results.get("authentic_families"):
        violations.append("results claim authentic families but none are present in this environment")

    # The shipped-engine cross-check must be recorded for every declared family,
    # with explicit counts rather than defaults.
    controls = results.get("engine_controls") or {}
    for family in observed_families:
        record = controls.get(family)
        if record is None:
            violations.append(f"no shipped-engine cross-check record for {family}")
            continue
        if "engine_checks" not in record:
            violations.append(f"{family} engine record omits engine_checks")
            continue
        if "engine_mismatches" not in record:
            violations.append(f"{family} engine record omits engine_mismatches")
            continue
        checks = record["engine_checks"]
        mismatches = record["engine_mismatches"]
        if not finite(checks, f"{family} engine_checks", violations):
            continue
        if not finite(mismatches, f"{family} engine_mismatches", violations):
            continue
        if checks <= 0:
            violations.append(f"{family} shipped-engine cross-check recorded no checks")
        if mismatches:
            violations.append(f"{family} shipped-engine cross-check recorded {mismatches} mismatches")

    # Recompute every family summary from the CSV and compare with results.json.
    claimed = results.get("families") or {}
    if sorted(claimed) != observed_families:
        violations.append(f"results.families {sorted(claimed)} does not match CSV {observed_families}")
    for family in observed_families:
        subset = [row for row in rows if row["corpus_id"] == family]
        claim = claimed.get(family, {})

        # Reject missing or non-finite claims before comparing any numbers.
        usable = True
        for name in REQUIRED_SUMMARY:
            if name not in claim:
                violations.append(f"{family} summary omits {name}")
                usable = False
            elif not finite(claim[name], f"{family} {name}", violations):
                usable = False
        if not usable:
            continue

        mean_incumbent = statistics.mean(min(row["baseline_a_us"], row["baseline_c_us"]) for row in subset)
        mean_query_incumbent = statistics.mean(
            min(row["baseline_a_query_us"], row["baseline_c_query_us"]) for row in subset
        )
        mean_e = statistics.mean(row["candidate_e_us"] for row in subset)
        mean_f = statistics.mean(row["candidate_f_us"] for row in subset)
        mean_f_query = statistics.mean(row["candidate_f_query_us"] for row in subset)
        mean_h = statistics.mean(row["oracle_h_us_est"] for row in subset)
        expected_summary = {
            "mean_incumbent_us": mean_incumbent,
            "headroom_e_pct": 100.0 * (1.0 - mean_e / mean_incumbent),
            "headroom_f_pct": 100.0 * (1.0 - mean_f / mean_incumbent),
            "headroom_h_pct": 100.0 * (1.0 - mean_h / mean_incumbent),
            "headroom_h_query_pct": 100.0 * (1.0 - mean_h / mean_query_incumbent),
            "mean_build_share_of_incumbent": statistics.mean(
                row["alignment_us"] / max(1e-9, min(row["baseline_a_us"], row["baseline_c_us"]))
                for row in subset
            ),
            "residual_window_multiplicity": statistics.mean(
                row["residual_window_multiplicity"] for row in subset
            ),
            "cancelled_window_pairs": statistics.mean(row["cancelled_window_pairs"] for row in subset),
            "mean_no_cancellation_units": statistics.mean(row["no_cancellation_units"] for row in subset),
            "mean_cancellation_specific_units": statistics.mean(
                row["cancellation_specific_units"] for row in subset
            ),
            "cancellation_specific_pct_of_query_incumbent": 100.0
            * statistics.mean(
                row["candidate_f_query_us"]
                * row["cancellation_specific_units"]
                / max(1e-9, row["candidate_f_units"])
                for row in subset
            )
            / mean_query_incumbent,
            "composite_modelled_difference_pct": 100.0
            * (mean_f_query - mean_h)
            / mean_query_incumbent,
        }
        for name, expected_value in expected_summary.items():
            if abs(claim[name] - expected_value) > TOLERANCE_PCT * max(1.0, abs(expected_value)):
                violations.append(
                    f"{family} {name} claim {claim[name]!r} does not reproduce as {expected_value!r}"
                )
    return violations


def main(argv=None):
    directory = Path(argv[1]) if argv and len(argv) > 1 else HERE
    violations = audit_directory(directory)
    payload = {
        "directory": str(directory),
        "violations": violations,
        "violation_count": len(violations),
        "verdict": "PASS" if not violations else "FAIL",
        "checks": {
            "required_columns": len(REQUIRED_COLUMNS),
            "timing_columns": len(TIMING_COLUMNS),
            "work_columns": len(WORK_COLUMNS),
            "required_summary_metrics": len(REQUIRED_SUMMARY),
            "protocol_derived_limits": ("families", "transitions", "phrase_count"),
            "residual_identity": "residual = affected_old + affected_new - 2*cancelled",
            "modelled_decomposition": "cancellation_specific = (F_units + Q)/2 - H_units",
            "chronology": "not established by this script",
        },
    }
    print(json.dumps(payload, indent=2))
    return 0 if not violations else 1


if __name__ == "__main__":
    sys.exit(main())
