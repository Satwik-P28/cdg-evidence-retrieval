#!/usr/bin/env python3
"""Corruption tests for the fail-closed audit (review issue B5).

Each test copies the committed artifacts, damages exactly one thing, and asserts
that ``audit_results.audit`` reports a violation and that ``main`` would exit
nonzero.  A clean copy must pass, so the tests also pin that the shipped
artifacts are internally consistent.
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import audit_results

HERE = Path(__file__).resolve().parent
ARTIFACTS = (
    "protocol.json",
    "results.json",
    "oracle_headroom.csv",
    "pilot_qasper.csv",
    "pilot_hotpotqa.csv",
)


def copy_artifacts(destination: Path) -> None:
    for name in ARTIFACTS:
        shutil.copy(HERE / name, destination / name)


def rewrite_rows(path: Path, mutate) -> None:
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    mutate(rows)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


class AuditCorruptionTests(unittest.TestCase):
    def audit_with(self, *, mutate_csv=None, mutate_results=None) -> dict:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            copy_artifacts(directory)
            if mutate_csv is not None:
                rewrite_rows(directory / "oracle_headroom.csv", mutate_csv)
            if mutate_results is not None:
                payload = json.loads((directory / "results.json").read_text())
                mutate_results(payload)
                (directory / "results.json").write_text(json.dumps(payload))
            return audit_results.audit(directory)

    def assertFails(self, report: dict) -> None:
        self.assertFalse(report["ok"], "corrupted artifacts were accepted")
        self.assertTrue(report["violations"], "audit failed without naming a violation")
        self.assertGreater(report["total_checks_failed"], 0)

    # -- the shipped artifacts must be consistent -------------------------- #

    def test_shipped_artifacts_pass(self):
        report = self.audit_with()
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["violations"], [])

    # -- each corruption must be caught ------------------------------------ #

    def test_altered_joint_objective_is_caught(self):
        def mutate(rows):
            rows[0]["J_joint"] = str(float(rows[0]["J_joint"]) * 0.5)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_altered_headroom_column_is_caught(self):
        def mutate(rows):
            rows[5]["headroom"] = str(float(rows[5]["headroom"]) + 0.01)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_altered_conventional_headroom_is_caught(self):
        def mutate(rows):
            rows[7]["headroom_conventional"] = "0.0"

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_altered_incremental_coaccess_is_caught(self):
        def mutate(rows):
            rows[9]["incremental_coaccess"] = "0.5"

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_duplicate_instance_budget_key_is_caught(self):
        def mutate(rows):
            rows.append(dict(rows[0]))

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_missing_budget_cell_is_caught(self):
        def mutate(rows):
            victim = rows[0]["instance_id"]
            for index, row in enumerate(rows):
                if row["instance_id"] == victim and row["budget_factor"] == "1.5":
                    del rows[index]
                    return

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_invalid_witness_count_is_caught(self):
        def mutate(rows):
            rows[3]["witness_complete_r33_exact"] = str(int(rows[3]["witness_total"]) + 1)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_nonfinite_objective_is_caught(self):
        def mutate(rows):
            rows[4]["J_r34_repair"] = "nan"

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_missing_arm_column_is_caught(self):
        def mutate(rows):
            for row in rows:
                row["J_strong_sequential"] = ""

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_objective_ordering_violation_is_caught(self):
        def mutate(rows):
            row = rows[0]
            row["J_joint"] = str(float(row["J_independent"]) * 1.5)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_altered_committed_summary_is_caught(self):
        def mutate(payload):
            payload["summary"]["budget_curve"]["2.0"]["mean_headroom"] = 0.99

        self.assertFails(self.audit_with(mutate_results=mutate))

    def test_altered_protocol_digest_is_caught(self):
        def mutate(payload):
            payload["protocol_sha256"] = "0" * 64

        self.assertFails(self.audit_with(mutate_results=mutate))

    # -- review C2: derived-metric, ordering, coverage and feasibility gaps -- #

    def test_nan_in_each_derived_metric_is_caught(self):
        """`nan > tolerance` is False, so NaN must be rejected before comparing."""
        for column in ("headroom", "headroom_conventional", "incremental_coaccess"):
            with self.subTest(column=column):
                def mutate(rows, column=column):
                    rows[2][column] = "nan"

                self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_nan_in_extreme_derived_metric_is_caught(self):
        def mutate(rows):
            for row in rows:
                row["incremental_coaccess"] = "nan"

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_missing_incremental_coaccess_column_is_caught(self):
        def mutate(rows):
            for row in rows:
                row.pop("incremental_coaccess", None)

        report = self.audit_with(mutate_csv=mutate)
        self.assertFails(report)
        self.assertTrue(report["synthetic_main_rows"]["missing_columns"])

    def test_removing_all_budget_rows_for_one_instance_is_caught(self):
        def mutate(rows):
            victim = rows[0]["instance_id"]
            rows[:] = [row for row in rows if row["instance_id"] != victim]

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_conventional_oracle_worse_than_independent_is_caught(self):
        def mutate(rows):
            row = rows[0]
            row["J_joint_conventional"] = str(float(row["J_independent"]) * 1.05)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_nonfinite_budget_factor_is_caught(self):
        for value in ("inf", "-inf", "nan"):
            with self.subTest(value=value):
                def mutate(rows, value=value):
                    rows[1]["budget_factor"] = value

                self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_selected_layout_exceeding_its_cap_is_caught(self):
        def mutate(rows):
            row = rows[0]
            cap = float(row["budget_factor"]) * float(row["storage_min_bytes"])
            row["storage_joint"] = str(cap * 2.0)

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_nonpositive_storage_is_caught(self):
        def mutate(rows):
            rows[0]["storage_joint"] = "0"

        self.assertFails(self.audit_with(mutate_csv=mutate))

    def test_dropped_family_is_caught(self):
        def mutate(rows):
            rows[:] = [row for row in rows if row["family"] != "paper_like"]

        self.assertFails(self.audit_with(mutate_csv=mutate))


if __name__ == "__main__":
    unittest.main()
