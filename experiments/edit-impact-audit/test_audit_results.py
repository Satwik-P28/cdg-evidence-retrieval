"""Corruption tests for the fail-closed audit.

Each case builds a minimal, internally consistent artifact set, then breaks one
thing and requires :func:`audit_results.audit_directory` to report a violation.
A clean set must pass, or the corruption tests would be vacuous.

The set covers the narrow hardening requested after independent review: the
residual-multiplicity identity, non-finite and negative timing/work values,
protocol-derived family and transition counts, and required shipped-engine
cross-check records.
"""

from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import audit_results

PROTOCOL = {
    "base_commit": "0" * 40,
    "base_tree": "1" * 40,
    "audit": "phase-0.2a-edit-impact",
    "corpora": {"synthetic": [{"id": "S1_append_only"}]},
    "workload_construction": {
        "transitions_per_family": 3,
        "phrase_count": 128,
        "query_lengths_tokens": [1, 2, 4, 8],
    },
}

TWO_FAMILY_PROTOCOL = {
    **PROTOCOL,
    "corpora": {"synthetic": [{"id": "S1_append_only"}, {"id": "S2_localised"}]},
    "workload_construction": {**PROTOCOL["workload_construction"], "transitions_per_family": 2},
}

COLUMNS = [
    "corpus_id", "family_kind", "document_id", "step", "old_revision_id", "new_revision_id",
    "old_source_sha256", "new_source_sha256", "old_token_count", "new_token_count",
    "equal_region_count", "changed_token_count", "alignment_us", "affected_old_starts",
    "affected_new_starts", "distinct_affected_windows", "cancelled_window_pairs",
    "residual_window_multiplicity", "query_count", "queries_with_changed_counts",
    "queries_with_unchanged_counts", "queries_with_changed_occurrence_positions",
    "baseline_a_query_us", "baseline_c_query_us", "candidate_e_query_us", "candidate_f_query_us",
    "baseline_a_us", "baseline_c_us", "candidate_e_us", "candidate_f_us", "oracle_h_us_est",
    "baseline_a_units", "baseline_c_units", "candidate_e_units", "candidate_f_units",
    "oracle_h_units", "no_cancellation_units", "cancellation_specific_units",
    "metadata_bytes", "decoded_bytes",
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
        # 20 + 30 - 2*5 = 40, the exact residual-multiplicity identity.
        "cancelled_window_pairs": 5,
        "residual_window_multiplicity": 40,
        "distinct_affected_windows": 40,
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
        # (candidate_f_units + query_count) / 2 = (300 + 128) / 2
        "no_cancellation_units": 214,
        "cancellation_specific_units": 174,
        "metadata_bytes": 960,
        "decoded_bytes": 880,
    }
    row.update(overrides)
    return row


def write_artifacts(directory: Path, rows, families=None, controls=None, protocol=None):
    protocol = protocol or PROTOCOL
    directory.mkdir(parents=True, exist_ok=True)
    protocol_path = directory / "protocol.json"
    protocol_path.write_text(json.dumps(protocol))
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
            "residual_window_multiplicity": sum(r["residual_window_multiplicity"] for r in subset) / len(subset),
            "cancelled_window_pairs": sum(r["cancelled_window_pairs"] for r in subset) / len(subset),
            "mean_build_share_of_incumbent": sum(
                r["alignment_us"] / max(1e-9, min(r["baseline_a_us"], r["baseline_c_us"])) for r in subset
            ) / len(subset),
            "headroom_h_query_pct": 100.0 * (
                1
                - sum(r["oracle_h_us_est"] for r in subset)
                / len(subset)
                / (sum(min(r["baseline_a_query_us"], r["baseline_c_query_us"]) for r in subset) / len(subset))
            ),
            "mean_no_cancellation_units": sum(r["no_cancellation_units"] for r in subset) / len(subset),
            "mean_cancellation_specific_units": sum(
                r["cancellation_specific_units"] for r in subset
            ) / len(subset),
            "cancellation_specific_pct_of_query_incumbent": 100.0
            * (
                sum(
                    r["candidate_f_query_us"] * r["cancellation_specific_units"] / max(1e-9, r["candidate_f_units"])
                    for r in subset
                )
                / len(subset)
            )
            / (sum(min(r["baseline_a_query_us"], r["baseline_c_query_us"]) for r in subset) / len(subset)),
            "composite_modelled_difference_pct": 100.0
            * (
                sum(r["candidate_f_query_us"] for r in subset) / len(subset)
                - sum(r["oracle_h_us_est"] for r in subset) / len(subset)
            )
            / (sum(min(r["baseline_a_query_us"], r["baseline_c_query_us"]) for r in subset) / len(subset)),
        }
    results = {
        "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
        "base_commit": protocol["base_commit"],
        "families": summary,
        "transitions_per_family": len([r for r in rows if r["corpus_id"] == sorted({r["corpus_id"] for r in rows})[0]]),
        "authentic_families": [],
        "engine_controls": controls if controls is not None else {
            family: {"engine_checks": 192, "engine_mismatches": 0} for family in summary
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

    def clean(self, rows=None, protocol=None):
        write_artifacts(
            self.directory,
            rows or [make_row(step=step) for step in range(3)],
            protocol=protocol,
        )

    def violations(self):
        return audit_results.audit_directory(self.directory)

    def test_clean_artifacts_pass(self):
        self.clean()
        self.assertEqual(self.violations(), [])

    def test_non_finite_headroom_is_caught(self):
        self.clean([make_row(step=0, candidate_f_us=float("nan"))] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(self.violations())

    def test_non_finite_work_value_is_caught(self):
        self.clean([make_row(step=0, oracle_h_units=float("inf"))] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(any("oracle_h_units" in item for item in self.violations()), self.violations())

    def test_negative_timing_is_caught(self):
        self.clean([make_row(step=0, candidate_e_us=-1.0)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(any("negative candidate_e_us" in item for item in self.violations()), self.violations())

    def test_negative_work_value_is_caught(self):
        self.clean([make_row(step=0, candidate_f_units=-3)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(any("negative candidate_f_units" in item for item in self.violations()), self.violations())

    def test_residual_multiplicity_invariant_break_is_caught(self):
        # Counter-subtraction arithmetic: residual 35 where the identity requires 40.
        self.clean([make_row(step=0, residual_window_multiplicity=35)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(any("residual multiplicity" in item for item in self.violations()), self.violations())

    def test_cancelled_pairs_beyond_affected_domain_is_caught(self):
        self.clean(
            [make_row(step=0, cancelled_window_pairs=25, residual_window_multiplicity=0)]
            + [make_row(step=s) for s in (1, 2)]
        )
        self.assertTrue(any("cancelled pairs exceed" in item for item in self.violations()), self.violations())

    def test_tampered_summary_is_caught(self):
        results = write_artifacts(self.directory, [make_row(step=step) for step in range(3)])
        results["families"]["S1_append_only"]["headroom_f_pct"] += 5.0
        (self.directory / "results.json").write_text(json.dumps(results))
        violations = self.violations()
        self.assertTrue(any("headroom_f_pct" in item for item in violations), violations)

    def test_tampered_residual_summary_is_caught(self):
        results = write_artifacts(self.directory, [make_row(step=step) for step in range(3)])
        results["families"]["S1_append_only"]["residual_window_multiplicity"] += 100.0
        (self.directory / "results.json").write_text(json.dumps(results))
        self.assertTrue(
            any("residual_window_multiplicity" in item for item in self.violations()), self.violations()
        )

    def test_dropped_family_is_caught(self):
        rows = [make_row(step=step) for step in range(2)] + [
            make_row(family="S2_localised", step=step) for step in range(2)
        ]
        results = write_artifacts(self.directory, rows, protocol=TWO_FAMILY_PROTOCOL)
        results["families"].pop("S2_localised")
        (self.directory / "results.json").write_text(json.dumps(results))
        self.assertTrue(self.violations())

    def test_missing_protocol_family_is_caught(self):
        # Protocol declares two families; the CSV contains only one.
        self.clean(protocol=TWO_FAMILY_PROTOCOL)
        self.assertTrue(
            any("do not match protocol" in item for item in self.violations()), self.violations()
        )

    def test_transition_count_disagreement_is_caught(self):
        # Two rows where the protocol declares three.
        self.clean([make_row(step=step) for step in range(2)])
        self.assertTrue(
            any("protocol declares 3" in item for item in self.violations()), self.violations()
        )

    def test_missing_engine_record_is_caught(self):
        write_artifacts(
            self.directory,
            [make_row(step=step) for step in range(3)],
            controls={},
        )
        self.assertTrue(
            any("no shipped-engine cross-check record" in item for item in self.violations()),
            self.violations(),
        )

    def test_engine_record_without_checks_is_caught(self):
        write_artifacts(
            self.directory,
            [make_row(step=step) for step in range(3)],
            controls={"S1_append_only": {"engine_checks": 0, "engine_mismatches": 0}},
        )
        self.assertTrue(
            any("recorded no checks" in item for item in self.violations()), self.violations()
        )

    def test_protocol_digest_mismatch_is_caught(self):
        self.clean()
        results = json.loads((self.directory / "results.json").read_text())
        results["protocol_sha256"] = "0" * 64
        (self.directory / "results.json").write_text(json.dumps(results))
        violations = self.violations()
        self.assertTrue(any("protocol_sha256" in item for item in violations), violations)

    def test_non_synthetic_row_is_caught(self):
        self.clean([make_row(step=0, family_kind="authentic")] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(self.violations())

    def test_count_partition_break_is_caught(self):
        self.clean([make_row(step=0, queries_with_unchanged_counts=100)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(self.violations())

    def test_non_finite_summary_metric_is_caught(self):
        results = write_artifacts(self.directory, [make_row(step=step) for step in range(3)])
        results["families"]["S1_append_only"]["headroom_f_pct"] = float("nan")
        (self.directory / "results.json").write_text(json.dumps(results))
        self.assertTrue(
            any("headroom_f_pct" in item and "non-finite" in item for item in self.violations()),
            self.violations(),
        )

    def test_missing_summary_metric_is_caught(self):
        results = write_artifacts(self.directory, [make_row(step=step) for step in range(3)])
        results["families"]["S1_append_only"].pop("composite_modelled_difference_pct")
        (self.directory / "results.json").write_text(json.dumps(results))
        self.assertTrue(
            any("composite_modelled_difference_pct" in item for item in self.violations()),
            self.violations(),
        )

    def test_missing_engine_mismatch_field_is_caught(self):
        write_artifacts(
            self.directory,
            [make_row(step=step) for step in range(3)],
            controls={"S1_append_only": {"engine_checks": 192}},
        )
        self.assertTrue(
            any("omits engine_mismatches" in item for item in self.violations()), self.violations()
        )

    def test_no_cancellation_reference_break_is_caught(self):
        self.clean([make_row(step=0, no_cancellation_units=200)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(
            any("no_cancellation_units" in item for item in self.violations()), self.violations()
        )

    def test_cancellation_specific_break_is_caught(self):
        self.clean(
            [make_row(step=0, cancellation_specific_units=10)] + [make_row(step=s) for s in (1, 2)]
        )
        self.assertTrue(
            any("cancellation_specific_units" in item for item in self.violations()), self.violations()
        )

    def test_cancellation_specific_without_cancellation_is_caught(self):
        row = make_row(step=0, cancelled_window_pairs=0, residual_window_multiplicity=50)
        self.clean([row] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(
            any("zero cancelled windows but non-zero" in item for item in self.violations()),
            self.violations(),
        )

    def test_engine_mismatch_is_caught(self):
        write_artifacts(
            self.directory,
            [make_row(step=step) for step in range(3)],
            controls={"S1_append_only": {"engine_checks": 192, "engine_mismatches": 1}},
        )
        self.assertTrue(self.violations())

    def test_full_cost_below_stage_cost_is_caught(self):
        self.clean([make_row(step=0, candidate_f_us=50.0)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(self.violations())

    def test_affected_domain_over_bound_is_caught(self):
        self.clean([make_row(step=0, affected_new_starts=10_000)] + [make_row(step=s) for s in (1, 2)])
        self.assertTrue(self.violations())

    def test_duplicate_row_is_caught(self):
        self.clean([make_row(step=0) for _ in range(3)])
        self.assertTrue(self.violations())


if __name__ == "__main__":
    unittest.main()
