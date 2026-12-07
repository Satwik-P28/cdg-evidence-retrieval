"""Corruption tests for the fail-closed audit.

Each case builds a minimal, internally consistent artifact set, then breaks one
thing and requires :func:`audit_results.audit_directory` to report a violation.
A clean set must pass, or the corruption tests would be vacuous.
"""

from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import audit_results

PROTOCOL = {"base_commit": "0" * 40, "base_tree": "1" * 40, "audit": "phase-0.2a-edit-impact"}

COLUMNS = [
    "corpus_id", "family_kind", "document_id", "step", "old_revision_id", "new_revision_id",
    "old_source_sha256", "new_source_sha256", "old_token_count", "new_token_count",
    "equal_region_count", "changed_token_count", "alignment_us", "affected_old_starts",
    "affected_new_starts", "distinct_affected_windows", "exact_canceled_window_multiplicity",
    "uncanceled_window_multiplicity", "query_count", "queries_with_changed_counts",
    "queries_with_unchanged_counts", "queries_with_changed_occurrence_positions",
    "baseline_a_query_us", "baseline_c_query_us", "candidate_e_query_us", "candidate_f_query_us",
    "baseline_a_us", "baseline_c_us", "candidate_e_us", "candidate_f_us", "oracle_h_us_est",
    "baseline_a_units", "baseline_c_units", "candidate_e_units", "candidate_f_units",
    "oracle_h_units", "metadata_bytes", "decoded_bytes",
]


def make_row(family="S1_append_only", step=0, **overrides):
    row = {
        "corpus_id": family,
        "family_kind": "synthetic",
        "document_id": "doc",
        "step": step,
        "old_revision_id": f"r{step}",
        "new_revision_id": f"r{step + 1}",
        "old_source_sha256": "a" * 64,
        "new_source_sha256": "b" * 64,
        "old_token_count": 100,
        "new_token_count": 110,
        "equal_region_count": 3,
        "changed_token_count": 10,
        "alignment_us": 1000.0,
        "affected_old_starts": 20,
        "affected_new_starts": 30,
        "distinct_affected_windows": 40,
        "exact_canceled_window_multiplicity": 5,
        "uncanceled_window_multiplicity": 35,
        "query_count": 128,
        "queries_with_changed_counts": 4,
        "queries_with_unchanged_counts": 124,
        "queries_with_changed_occurrence_positions": 12,
        "baseline_a_query_us": 5000.0,
        "baseline_c_query_us": 2000.0,
        "candidate_e_query_us": 200.0,
        "candidate_f_query_us": 100.0,
        "baseline_a_us": 6000.0,
        "baseline_c_us": 3000.0,
        "candidate_e_us": 1200.0,
        "candidate_f_us": 1100.0,
        "oracle_h_us_est": 50.0,
        "baseline_a_units": 1000,
        "baseline_c_units": 500,
        "candidate_e_units": 400,
        "candidate_f_units": 300,
        "oracle_h_units": 40,
        "metadata_bytes": 960,
        "decoded_bytes": 880,
    }
    row.update(overrides)
    return row


def write_artifacts(directory: Path, rows, families=None, controls=None):
    directory.mkdir(parents=True, exist_ok=True)
    protocol_path = directory / "protocol.json"
    protocol_path.write_text(json.dumps(PROTOCOL))
    with (directory / "measurements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    summary = {}
    for family in families or sorted({row["corpus_id"] for row in rows}):
        subset = [row for row in rows if row["corpus_id"] == family]
        incumbent = [min(row["baseline_a_us"], row["baseline_c_us"]) for row in subset]
        mean_incumbent = sum(incumbent) / len(incumbent)
        summary[family] = {
            "mean_incumbent_us": mean_incumbent,
            "headroom_e_pct": 100.0 * (1 - sum(r["candidate_e_us"] for r in subset) / len(subset) / mean_incumbent),
            "headroom_f_pct": 100.0 * (1 - sum(r["candidate_f_us"] for r in subset) / len(subset) / mean_incumbent),
            "headroom_h_pct": 100.0 * (1 - sum(r["oracle_h_us_est"] for r in subset) / len(subset) / mean_incumbent),
        }
    results = {
        "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
        "base_commit": PROTOCOL["base_commit"],
        "families": summary,
        "transitions_per_family": len([r for r in rows if r["corpus_id"] == sorted({r["corpus_id"] for r in rows})[0]]),
        "authentic_families": [],
        "engine_controls": controls if controls is not None else {
            "S1_append_only": {"engine_checks": 192, "engine_mismatches": 0}
        },
    }
    (directory / "results.json").write_text(json.dumps(results))
    return results


class AuditCorruption(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def clean(self, rows=None):
        write_artifacts(self.directory, rows or [make_row(step=step) for step in range(3)])

    def test_clean_artifacts_pass(self):
        self.clean()
        self.assertEqual(audit_results.audit_directory(self.directory), [])

    def test_non_finite_headroom_is_caught(self):
        self.clean([make_row(step=0, candidate_f_us=float("nan"))] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_tampered_summary_is_caught(self):
        results = write_artifacts(self.directory, [make_row(step=step) for step in range(3)])
        results["families"]["S1_append_only"]["headroom_f_pct"] += 5.0
        (self.directory / "results.json").write_text(json.dumps(results))
        violations = audit_results.audit_directory(self.directory)
        self.assertTrue(any("headroom_f_pct" in item for item in violations), violations)

    def test_dropped_family_is_caught(self):
        rows = [make_row(step=step) for step in range(2)] + [make_row(family="S2_localised", step=step) for step in range(2)]
        results = write_artifacts(self.directory, rows)
        results["families"].pop("S2_localised")
        (self.directory / "results.json").write_text(json.dumps(results))
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_protocol_digest_mismatch_is_caught(self):
        self.clean()
        results = json.loads((self.directory / "results.json").read_text())
        results["protocol_sha256"] = "0" * 64
        (self.directory / "results.json").write_text(json.dumps(results))
        violations = audit_results.audit_directory(self.directory)
        self.assertTrue(any("protocol_sha256" in item for item in violations), violations)

    def test_non_synthetic_row_is_caught(self):
        self.clean([make_row(step=0, family_kind="authentic")] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_count_partition_break_is_caught(self):
        self.clean([make_row(step=0, queries_with_unchanged_counts=100)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_engine_mismatch_is_caught(self):
        write_artifacts(
            self.directory,
            [make_row(step=step) for step in range(3)],
            controls={"S1_append_only": {"engine_checks": 192, "engine_mismatches": 1}},
        )
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_full_cost_below_stage_cost_is_caught(self):
        self.clean([make_row(step=0, candidate_f_us=50.0)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_affected_domain_over_bound_is_caught(self):
        self.clean([make_row(step=0, affected_new_starts=10_000)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(audit_results.audit_directory(self.directory))

    def test_duplicate_row_is_caught(self):
        self.clean([make_row(step=0) for _ in range(3)])
        self.assertTrue(audit_results.audit_directory(self.directory))


if __name__ == "__main__":
    unittest.main()
