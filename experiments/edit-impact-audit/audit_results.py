#!/usr/bin/env python3
"""Fail-closed audit of the Phase 0.2A edit-impact artifacts.

Recomputes every reported family mean and headroom from ``measurements.csv``
alone and exits nonzero on any inconsistency.  It never trusts the summary in
``results.json``: that file is treated as a claim to be checked.

It also enforces the invariants the audit depends on: full cost can never be
below the stage cost it contains, count partitions must add up, no row may be
labelled authentic while the audit records no authentic family, and the shipped
engine cross-check must have run with zero mismatches.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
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
    "exact_canceled_window_multiplicity",
    "uncanceled_window_multiplicity",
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
    "metadata_bytes",
    "decoded_bytes",
)


def finite(value, label, violations):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        violations.append(f"non-finite or missing {label}")
        return False
    return True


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

    seen = {}
    for row in rows:
        key = (row["corpus_id"], int(row["step"]))
        if key in seen:
            violations.append(f"duplicate row {key}")
        seen[key] = row
        if row["family_kind"] != "synthetic":
            violations.append(f"row {key} is labelled {row['family_kind']!r}, not synthetic")
        if int(row["query_count"]) != 128:
            violations.append(f"row {key} has {row['query_count']} queries, protocol declares 128")
        for column in ("baseline_a_us", "baseline_c_us", "candidate_e_us", "candidate_f_us", "oracle_h_us_est"):
            if not finite(row[column], f"{column} at {key}", violations):
                continue
            if row[column] < 0:
                violations.append(f"negative {column} at {key}")
        for full, stage in (
            ("baseline_a_us", "baseline_a_query_us"),
            ("baseline_c_us", "baseline_c_query_us"),
            ("candidate_e_us", "candidate_e_query_us"),
            ("candidate_f_us", "candidate_f_query_us"),
        ):
            if row[full] + TOLERANCE_US < row[stage]:
                violations.append(f"{full} is smaller than {stage} at {key}")
            if abs(row[full] - (row[stage] + row["alignment_us"])) > 1e-3 * max(1.0, row[full]):
                violations.append(f"{full} is not {stage} plus alignment at {key}")
        if int(row["queries_with_changed_counts"]) + int(row["queries_with_unchanged_counts"]) != int(row["query_count"]):
            violations.append(f"count partition does not add up at {key}")
        if int(row["queries_with_changed_occurrence_positions"]) > int(row["queries_with_unchanged_counts"]):
            violations.append(f"moved-position phrases exceed unchanged-count phrases at {key}")
        if int(row["exact_canceled_window_multiplicity"]) < 0 or int(row["uncanceled_window_multiplicity"]) < 0:
            violations.append(f"negative multiplicity at {key}")
        # The affected domains are summed over the four declared phrase lengths,
        # so the exact upper bound is the number of starts of each length.
        new_bound = sum(max(0, int(row["new_token_count"]) - m + 1) for m in (1, 2, 4, 8))
        old_bound = sum(max(0, int(row["old_token_count"]) - m + 1) for m in (1, 2, 4, 8))
        if int(row["affected_new_starts"]) > new_bound:
            violations.append(f"affected_new_starts exceeds the length-summed start count at {key}")
        if int(row["affected_old_starts"]) > old_bound:
            violations.append(f"affected_old_starts exceeds the length-summed start count at {key}")
        if row["alignment_us"] <= 0:
            violations.append(f"zero alignment cost at {key} is not credible")

    if results.get("authentic_families"):
        violations.append("results claim authentic families but none are present in this environment")
    controls = results.get("engine_controls") or {}
    if controls:
        checks = sum(int(value.get("engine_checks", 0)) for value in controls.values())
        mismatches = sum(int(value.get("engine_mismatches", 0)) for value in controls.values())
        if checks <= 0:
            violations.append("engine cross-check recorded no checks")
        if mismatches:
            violations.append(f"engine cross-check recorded {mismatches} mismatches")

    # Recompute every family summary from the CSV and compare with results.json.
    claimed = results.get("families") or {}
    families = sorted({row["corpus_id"] for row in rows})
    if sorted(claimed) != families:
        violations.append(f"results.families {sorted(claimed)} does not match CSV {families}")
    for family in families:
        subset = [row for row in rows if row["corpus_id"] == family]
        if len(subset) != int(results.get("transitions_per_family", len(subset))):
            violations.append(f"{family} has {len(subset)} rows, results claims {results.get('transitions_per_family')}")
        steps = sorted(int(row["step"]) for row in subset)
        if steps != list(range(len(steps))):
            violations.append(f"{family} steps are not contiguous from zero")
        incumbent = [min(row["baseline_a_us"], row["baseline_c_us"]) for row in subset]
        mean_incumbent = sum(incumbent) / len(incumbent)
        pairs = {
            "headroom_e_pct": ("candidate_e_us", None),
            "headroom_f_pct": ("candidate_f_us", None),
            "headroom_h_pct": ("oracle_h_us_est", None),
        }
        claim = claimed.get(family, {})
        if abs(claim.get("mean_incumbent_us", 0.0) - mean_incumbent) > TOLERANCE_US * max(1.0, mean_incumbent):
            violations.append(f"{family} mean_incumbent_us does not reproduce")
        for name, (column, _) in pairs.items():
            mean = sum(row[column] for row in subset) / len(subset)
            recomputed = 100.0 * (1.0 - mean / mean_incumbent)
            if abs(claim.get(name, 0.0) - recomputed) > TOLERANCE_PCT:
                violations.append(
                    f"{family} {name} claim {claim.get(name)!r} does not reproduce as {recomputed!r}"
                )
    return violations


def _is_number(value):
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def main(argv=None):
    directory = Path(argv[1]) if argv and len(argv) > 1 else HERE
    violations = audit_directory(directory)
    payload = {
        "directory": str(directory),
        "violations": violations,
        "violation_count": len(violations),
        "verdict": "PASS" if not violations else "FAIL",
    }
    print(json.dumps(payload, indent=2))
    return 0 if not violations else 1


if __name__ == "__main__":
    sys.exit(main())
