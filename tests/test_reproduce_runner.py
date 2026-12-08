"""Regression tests for the reproduction runner (scripts/reproduce.py).

These cover the fail-closed behaviour the entry point promises: explicit test
accounting, figure status resolution, prerequisite handling, the dependency
contract, R30 input provenance and report generation.  They are fast; the heavy
suites the runner drives are exercised by ``./scripts/reproduce.sh`` itself.

Run with:
    python3 -m unittest discover -s tests -p test_reproduce_runner.py -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "reproduction_fixtures"

SPEC = importlib.util.spec_from_file_location("cdg_reproduce", ROOT / "scripts" / "reproduce.py")
reproduce = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = reproduce  # dataclasses resolve annotations through sys.modules
SPEC.loader.exec_module(reproduce)


def policy(directory: str, *, min_collected: int, min_passed: int, authorized: dict | None = None):
    return reproduce.SuitePolicy(
        start=FIXTURES / directory,
        pattern="test_*.py",
        min_collected=min_collected,
        min_passed=min_passed,
        title=f"fixture {directory}",
        tier="core",
        authorized_skips=authorized or {},
    )


def run_fixture(policy_entry) -> dict:
    with mock.patch.dict(reproduce.SUITE_POLICIES, {"fixture": policy_entry}):
        return reproduce.run_unittest("fixture")


def fixture_checks(
    status: str = reproduce.PASS,
    *,
    assertions: dict | None = None,
    reconstruction: dict | None = None,
) -> dict:
    return {
        "archive-arithmetic": {
            "id": "archive-arithmetic",
            "title": "fixture parent",
            "tier": "core",
            "status": status,
            "detail": "fixture parent detail",
            "seconds": 0.0,
            "output_tail": "",
            "artifacts": {
                "checks": assertions if assertions is not None else {"c1": reproduce.PASS},
                "reconstruction": reconstruction if reconstruction is not None else {"value": 1},
            },
        }
    }


def fixture_figure(**overrides) -> dict:
    figure = {
        "id": "F",
        "claim": "fixture figure",
        "recorded": "1",
        "where": "nowhere",
        "checks": ["c1"],
        "assertions": [
            {"label": "value", "path": "reconstruction.value", "expected": 1},
        ],
    }
    figure.update(overrides)
    return figure


def resolve(figure: dict, checks: dict, *, selected=None, reconstruction=None) -> dict:
    with mock.patch.object(reproduce, "FIGURES", [figure]):
        rows = reproduce.resolve_figures(
            checks,
            reconstruction=reconstruction if reconstruction is not None else {"value": 1},
            selected=selected,
        )
    return rows[0]


class SuiteAccountingTests(unittest.TestCase):
    def test_all_skipped_suite_cannot_pass(self):
        result = run_fixture(policy("all_skipped", min_collected=3, min_passed=3))
        self.assertEqual(result["status"], reproduce.FAIL)
        self.assertEqual(result["artifacts"]["passed"], 0)
        self.assertEqual(result["artifacts"]["skipped"], 3)
        self.assertEqual(result["artifacts"]["unauthorized_skips"].__len__(), 3)
        self.assertIn("unauthorised skip", result["detail"])

    def test_authorized_skips_are_permitted_omissions(self):
        authorized = {
            "test_all_skipped.AllSkipped.test_alpha": "fixture reason",
            "test_all_skipped.AllSkipped.test_beta": "fixture reason",
            "test_all_skipped.AllSkipped.test_gamma": "fixture reason",
        }
        result = run_fixture(
            policy("all_skipped", min_collected=3, min_passed=0, authorized=authorized)
        )
        self.assertEqual(result["status"], reproduce.PASS)
        self.assertEqual(result["artifacts"]["unauthorized_skips"], [])
        self.assertEqual(len(result["artifacts"]["authorized_skips"]), 3)
        self.assertIn("permitted omission", result["detail"])

    def test_partial_authorization_still_fails(self):
        authorized = {"test_all_skipped.AllSkipped.test_alpha": "fixture reason"}
        result = run_fixture(
            policy("all_skipped", min_collected=3, min_passed=0, authorized=authorized)
        )
        self.assertEqual(result["status"], reproduce.FAIL)
        self.assertEqual(len(result["artifacts"]["unauthorized_skips"]), 2)

    def test_expected_failure_is_rejected(self):
        result = run_fixture(policy("expected_failure", min_collected=2, min_passed=1))
        self.assertEqual(result["status"], reproduce.FAIL)
        self.assertEqual(len(result["artifacts"]["expected_failures"]), 1)
        self.assertIn("expected-failure", result["detail"])

    def test_passing_suite_reports_exact_counts(self):
        result = run_fixture(policy("passing", min_collected=2, min_passed=2))
        self.assertEqual(result["status"], reproduce.PASS)
        counts = result["artifacts"]
        self.assertEqual((counts["collected"], counts["run"], counts["passed"]), (2, 2, 2))
        self.assertEqual(counts["skipped"], 0)

    def test_collected_loss_is_a_failure(self):
        result = run_fixture(policy("passing", min_collected=10, min_passed=2))
        self.assertEqual(result["status"], reproduce.FAIL)
        self.assertIn("discovery lost cases", result["detail"])

    def test_execution_floor_is_a_failure(self):
        result = run_fixture(policy("passing", min_collected=2, min_passed=5))
        self.assertEqual(result["status"], reproduce.FAIL)
        self.assertIn("required to have executed", result["detail"])


class FigureResolutionTests(unittest.TestCase):
    def test_positive_status_requires_a_passing_parent(self):
        row = resolve(fixture_figure(), fixture_checks())
        self.assertEqual(row["status"], reproduce.REPRODUCED)
        self.assertEqual(len(row["assertions"]), 1)
        self.assertTrue(row["assertions"][0]["ok"])

    def test_failed_parent_blocks_positive_status_even_when_assertions_pass(self):
        # Every individual assertion is PASS, but the reconstruction comparison
        # as a whole failed: the dependent figure must not be REPRODUCED.
        checks = fixture_checks(
            reproduce.FAIL,
            assertions={"c1": reproduce.PASS},
            reconstruction={"value": 1},
        )
        row = resolve(fixture_figure(), checks)
        self.assertEqual(row["status"], reproduce.FAIL)
        self.assertTrue(any("parent check failed" in note for note in row["evidence"]))

    def test_missing_prerequisite_blocks_the_figure(self):
        row = resolve(fixture_figure(), fixture_checks(reproduce.MISSING_PREREQ))
        self.assertEqual(row["status"], reproduce.BLOCKED)
        self.assertEqual(row["blocked_kind"], "prereq")

    def test_allowed_skip_blocks_the_figure(self):
        row = resolve(fixture_figure(), fixture_checks(reproduce.SKIPPED_ALLOWED))
        self.assertEqual(row["status"], reproduce.BLOCKED)
        self.assertEqual(row["blocked_kind"], "allowed")

    def test_unknown_parent_status_is_rejected(self):
        row = resolve(fixture_figure(), fixture_checks("OK"))
        self.assertEqual(row["status"], reproduce.FAIL)
        self.assertTrue(any("unrecognised check status" in note for note in row["evidence"]))

    def test_unselected_parent_is_not_run(self):
        row = resolve(fixture_figure(), {}, selected={"something-else"})
        self.assertEqual(row["status"], reproduce.NOT_RUN)

    def test_selected_parent_that_did_not_run_is_a_failure(self):
        row = resolve(fixture_figure(), {}, selected={"archive-arithmetic"})
        self.assertEqual(row["status"], reproduce.FAIL)

    def test_assertion_drift_fails_the_figure(self):
        row = resolve(fixture_figure(), fixture_checks(), reconstruction={"value": 2})
        self.assertEqual(row["status"], reproduce.FAIL)
        self.assertFalse(row["assertions"][0]["ok"])

    def test_declared_check_missing_from_parent_output_fails(self):
        row = resolve(fixture_figure(), fixture_checks(assertions={}))
        self.assertEqual(row["status"], reproduce.FAIL)
        self.assertTrue(any("did not report this assertion" in note for note in row["evidence"]))

    def test_unknown_assertion_status_is_rejected(self):
        row = resolve(fixture_figure(), fixture_checks(assertions={"c1": "MAYBE"}))
        self.assertEqual(row["status"], reproduce.FAIL)

    def test_figure_without_declared_evidence_fails(self):
        figure = fixture_figure(checks=[], assertions=[])
        row = resolve(figure, fixture_checks())
        self.assertEqual(row["status"], reproduce.FAIL)
        self.assertIn("no evidence", row["evidence"][0])

    def test_unselected_probe_is_not_run_not_missing(self):
        figure = {"id": "P", "claim": "probe", "recorded": "x", "where": "nowhere", "probe": "p1"}
        row = resolve(figure, {}, selected={"other"})
        self.assertEqual(row["status"], reproduce.NOT_RUN)

    def test_missing_artifact_probe_is_reported_as_missing(self):
        figure = {"id": "P", "claim": "probe", "recorded": "x", "where": "nowhere", "probe": "p1"}
        checks = {
            "p1": {
                "id": "p1",
                "status": reproduce.MISSING_ARTIFACT,
                "detail": "inputs unidentified",
                "tier": "record",
                "title": "probe",
                "seconds": 0.0,
                "output_tail": "",
                "artifacts": {},
            }
        }
        row = resolve(figure, checks)
        self.assertEqual(row["status"], reproduce.MISSING_ARTIFACT)


class ReconstructionComparisonTests(unittest.TestCase):
    def test_committed_file_matches_a_fresh_reconstruction(self):
        with tempfile.TemporaryDirectory() as temporary:
            fresh_path = Path(temporary) / "fresh.json"
            proc, _ = reproduce.execute(
                [reproduce.sys.executable, str(reproduce.RECONSTRUCT), "--out", str(fresh_path)],
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            fresh = json.loads(fresh_path.read_text())
        committed = json.loads(reproduce.RECONSTRUCT_COMMITTED.read_text())
        self.assertEqual(reproduce.deterministic_differences(fresh, committed), [])

    def test_a_changed_deterministic_field_is_reported(self):
        fresh = {"checks": [{"id": "a", "status": "PASS"}], "r151": {"total": 1}}
        committed = json.loads(json.dumps(fresh))
        fresh["r151"]["total"] = 2
        differences = reproduce.deterministic_differences(fresh, committed)
        self.assertTrue(any("r151.total" in entry for entry in differences))

    def test_host_dependent_sections_are_excluded(self):
        fresh = {"environment": {"python": "3.12.3"}, "availability": {"platform": "a"}, "r151": 1}
        committed = {"environment": {"python": "3.11.0"}, "availability": {"platform": "b"}, "r151": 1}
        self.assertEqual(reproduce.deterministic_differences(fresh, committed), [])


class Round30ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.inputs = sorted((FIXTURES / "round30_size_only" / "inputs").glob("input_*.txt"))
        self.assertEqual(len(self.inputs), 5)
        recorded = json.loads(reproduce.ROUND30_RESULTS.read_text())["512"]["input_bytes"]
        self.recorded_bytes = recorded

    def test_fixture_matches_the_recorded_size_exactly(self):
        size = sum(path.stat().st_size for path in self.inputs)
        self.assertEqual(size, self.recorded_bytes)

    def test_size_matching_unrelated_files_are_not_accepted(self):
        result = reproduce.probe_round30(candidates=self.inputs)
        self.assertEqual(result["status"], reproduce.MISSING_ARTIFACT)
        self.assertFalse(result["artifacts"]["provenance_found"])
        self.assertIn("Byte-count equality is not identity", result["detail"])

    def test_wrong_digests_are_not_accepted(self):
        provenance = {f"input_{index}": "0" * 64 for index in range(1, 6)}
        result = reproduce.probe_round30(candidates=self.inputs, provenance=provenance)
        self.assertEqual(result["status"], reproduce.MISSING_ARTIFACT)
        self.assertIn("do not match the input digests", result["detail"])

    def test_authenticated_digests_do_pass(self):
        provenance = {
            f"input_{index}": reproduce.sha256(path)
            for index, path in enumerate(self.inputs, start=1)
        }
        result = reproduce.probe_round30(candidates=self.inputs, provenance=provenance)
        self.assertEqual(result["status"], reproduce.PASS)
        self.assertTrue(result["artifacts"]["provenance_found"])

    def test_missing_candidate_files_are_not_accepted(self):
        provenance = {f"input_{index}": "a" * 64 for index in range(1, 6)}
        result = reproduce.probe_round30(candidates=[], provenance=provenance)
        self.assertEqual(result["status"], reproduce.MISSING_ARTIFACT)

    def test_real_checkout_reports_inputs_unidentified(self):
        result = reproduce.probe_round30()
        self.assertEqual(result["status"], reproduce.MISSING_ARTIFACT)
        self.assertFalse(result["artifacts"]["provenance_found"])


class EnvironmentContractTests(unittest.TestCase):
    def test_version_mismatch_is_refused(self):
        with mock.patch.object(reproduce, "installed_version", return_value="0.24.0"):
            with self.assertRaises(reproduce.PrerequisiteError) as caught:
                reproduce.require_modules("zstandard")
        message = str(caught.exception)
        self.assertIn("0.24.0", message)
        self.assertIn("0.25.0", message)

    def test_missing_package_is_refused(self):
        with mock.patch.object(reproduce, "installed_version", return_value=None):
            with self.assertRaises(reproduce.PrerequisiteError) as caught:
                reproduce.require_modules("numpy")
        self.assertIn("missing Python package numpy", str(caught.exception))

    def test_lock_rejects_ranges(self):
        with tempfile.TemporaryDirectory() as temporary:
            lock = Path(temporary) / "requirements.txt"
            lock.write_text("numpy>=1.0\n")
            with self.assertRaises(reproduce.PrerequisiteError):
                reproduce.load_lock_pins(lock)

    def test_real_lock_is_version_pinned_without_hashes(self):
        pins = reproduce.load_lock_pins()
        self.assertEqual(pins["zstandard"], "0.25.0")
        contract = reproduce.dependency_contract(pins)
        self.assertEqual(contract["mode"], "version-pinned")
        self.assertFalse(contract["hashes_recorded"])


class NativePrerequisiteTests(unittest.TestCase):
    def test_missing_toolchain_is_an_allowed_skip_only_with_the_flag(self):
        with mock.patch.object(reproduce, "find_sqlite_header", return_value=None), mock.patch.object(
            reproduce.shutil, "which", return_value=None
        ):
            result = reproduce.check_native(allow_missing=True)
            self.assertEqual(result["status"], reproduce.SKIPPED_ALLOWED)
            with self.assertRaises(reproduce.PrerequisiteError):
                reproduce.check_native(allow_missing=False)


class ResultClassificationTests(unittest.TestCase):
    def classify(self, **kwargs):
        defaults = {
            "failed_checks": [],
            "missing_checks": [],
            "omitted": [],
            "selected_required": 9,
            "total_required": 9,
        }
        defaults.update(kwargs)
        return reproduce.result_classification(**defaults)

    def message(self, classification, *, omitted=(), selected=9):
        return reproduce.result_message(
            classification,
            exit_code=0,
            passed_checks=selected,
            total_required=9,
            selected_required=selected,
            omitted=list(omitted),
        )

    def test_complete_pass(self):
        classification = self.classify()
        self.assertEqual(classification, "complete")
        self.assertIn("complete pass", self.message(classification))

    def test_partial_execution(self):
        classification = self.classify(selected_required=2)
        self.assertEqual(classification, "partial")
        self.assertIn("partial execution", self.message(classification, selected=2))

    def test_permitted_omission(self):
        classification = self.classify(omitted=["integrated-native"])
        self.assertEqual(classification, "permitted-omissions")
        message = self.message(classification, omitted=["integrated-native"])
        self.assertIn("pass with permitted omissions", message)
        self.assertIn("BLOCKED", message)

    def test_suite_level_authorised_skip_is_a_permitted_omission(self):
        classification = self.classify(omitted=["integrated-native: test_bips_clone"])
        self.assertEqual(classification, "permitted-omissions")

    def test_partial_with_omission(self):
        classification = self.classify(selected_required=2, omitted=["integrated-native"])
        self.assertEqual(classification, "partial-with-omissions")
        message = self.message(classification, omitted=["integrated-native"], selected=2)
        self.assertIn("partial execution with permitted omissions", message)

    def test_failure_is_not_a_pass(self):
        classification = self.classify(failed_checks=[{"id": "x"}])
        self.assertEqual(classification, "failed")


class ReportGenerationTests(unittest.TestCase):
    def test_partial_invocation_writes_a_report_and_says_so(self):
        with tempfile.TemporaryDirectory() as temporary:
            report_path = Path(temporary) / "report.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = reproduce.main(
                    ["--only", "round-30-inputs", "--json", str(report_path)]
                )
            self.assertEqual(code, 0, stdout.getvalue()[-2000:])
            report = json.loads(report_path.read_text())
        summary = report["summary"]
        self.assertEqual(summary["result"], "partial")
        self.assertEqual(summary["checks_selected"], 0)
        self.assertEqual(summary["checks_total"], 9)
        self.assertIn("R30", summary["figures_missing_artifact"])
        self.assertIn("C1", summary["figures_not_selected"])
        self.assertEqual(summary["exit_code"], 0)
        self.assertIn("partial execution", summary["result_message"])
        self.assertEqual(summary["permitted_omissions"], [])
        self.assertEqual(report["environment"]["dependency_contract"]["mode"], "version-pinned")

    def test_unknown_only_identifier_is_refused(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = reproduce.main(["--only", "not-a-check"])
        self.assertEqual(code, 2)
        self.assertIn("unknown --only identifier", stderr.getvalue())

    def test_list_checks_prints_every_id(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = reproduce.main(["--list-checks"])
        self.assertEqual(code, 0)
        printed = stdout.getvalue()
        for check_id in ("archive-arithmetic", "integrated-native", "round-30-inputs"):
            self.assertIn(check_id, printed)


if __name__ == "__main__":
    unittest.main()
