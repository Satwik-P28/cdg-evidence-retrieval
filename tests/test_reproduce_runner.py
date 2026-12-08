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
import copy
import importlib.util
import io
import json
import subprocess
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


def run_fixture_named(check_id: str, policy_entry) -> dict:
    with mock.patch.dict(reproduce.SUITE_POLICIES, {check_id: policy_entry}):
        return reproduce.run_unittest(check_id)


def run_fixture(policy_entry) -> dict:
    return run_fixture_named("fixture", policy_entry)


def native_check_record(
    *,
    collected: int = 177,
    run: int = 177,
    executed: int = 176,
    passed: int = 176,
    authorized: tuple[tuple[str, str], ...] = (),
    unauthorized: tuple[tuple[str, str], ...] = (),
    status: str = reproduce.PASS,
) -> dict:
    """An ``integrated-native`` check record with explicit accounting numbers."""
    return {
        "id": "integrated-native",
        "title": "fixture native suite",
        "tier": "native",
        "status": status,
        "detail": "fixture accounting",
        "seconds": 0.0,
        "output_tail": "",
        "artifacts": {
            "collected": collected,
            "run": run,
            "executed": executed,
            "passed": passed,
            "skipped": len(authorized) + len(unauthorized),
            "authorized_skips": [
                {"test": test, "reason": reason} for test, reason in authorized
            ],
            "unauthorized_skips": [
                {"test": test, "reason": reason} for test, reason in unauthorized
            ],
            "expected_failures": [],
            "unexpected_successes": [],
            "failures": [],
            "errors": [],
            "build_and_load_confirmed": True,
        },
    }


def native_figure(figure_set: list[dict] | None = None):
    source = figure_set if figure_set is not None else reproduce.FIGURES
    return copy.deepcopy(next(figure for figure in source if figure["id"] == "NATIVE"))


def resolve_native(record: dict, figure: dict | None = None) -> dict:
    entry = figure if figure is not None else native_figure()
    with mock.patch.object(reproduce, "FIGURES", [entry]):
        rows = reproduce.resolve_figures({"integrated-native": record})
    return rows[0]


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
            "exit_code": 0,
            "failed_checks": [],
            "missing_checks": [],
            "failed_figures": [],
            "omitted": [],
            "selected_required": 9,
            "total_required": 9,
        }
        defaults.update(kwargs)
        return reproduce.result_classification(**defaults)

    def message(self, classification, *, omitted=(), selected=9, exit_code=0):
        return reproduce.result_message(
            classification,
            exit_code=exit_code,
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
        classification = self.classify(exit_code=1, failed_checks=[{"id": "x"}])
        self.assertEqual(classification, "failed")

    def test_nonzero_exit_code_always_forces_failure(self):
        # The invariant the review asked for: no path may report a pass while
        # the process is about to exit nonzero.
        classification = self.classify(exit_code=1)
        self.assertEqual(classification, "failed")
        self.assertIn("reported problems (exit 1)", self.message(classification, exit_code=1))

    def test_failing_figure_forces_failure_even_when_every_check_passed(self):
        classification = self.classify(exit_code=1, failed_figures=["C1"])
        self.assertEqual(classification, "failed")

    def test_missing_prerequisite_exit_is_a_failure(self):
        classification = self.classify(exit_code=2, missing_checks=[{"id": "integrated-native"}])
        self.assertEqual(classification, "failed")
        self.assertIn("reported problems (exit 2)", self.message(classification, exit_code=2))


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

    def test_a_failing_figure_forces_a_failed_result_and_report(self):
        # End-to-end regression for the classification bug: every parent check
        # passes, one displayed number diverges.  The exit code, the printed
        # result line and summary.result must all say failed.
        def passing_parent() -> dict:
            return reproduce.check_result(
                "fixture-check",
                "fixture parent",
                "core",
                reproduce.PASS,
                "parent passed",
                0.0,
                "",
                {"value": 2},
            )

        entry = {
            "id": "fixture-check",
            "title": "fixture parent",
            "tier": "core",
            "action": passing_parent,
        }
        figure = {
            "id": "F",
            "claim": "fixture figure",
            "recorded": "1",
            "where": "nowhere",
            "suites": ["fixture-check"],
            "assertions": [
                {
                    "label": "value",
                    "path": "checks.fixture-check.artifacts.value",
                    "expected": 1,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temporary:
            report_path = Path(temporary) / "report.json"
            stdout = io.StringIO()
            with mock.patch.object(
                reproduce, "build_plan", return_value=[entry]
            ), mock.patch.object(reproduce, "FIGURES", [figure]), contextlib.redirect_stdout(
                stdout
            ):
                code = reproduce.main(["--json", str(report_path)])
            self.assertTrue(report_path.is_file(), stdout.getvalue()[-2000:])
            report = json.loads(report_path.read_text())

        printed = stdout.getvalue()
        summary = report["summary"]
        self.assertEqual(code, 1)
        self.assertEqual(summary["exit_code"], 1)
        self.assertEqual(summary["result"], "failed")
        self.assertEqual(summary["checks_failed"], [])
        self.assertEqual(summary["figures_failed"], ["F"])
        self.assertIn("RESULT: reproduction reported problems (exit 1)", printed)
        self.assertIn("figure failures:  1: F", printed)


class NativePartialStatusTests(unittest.TestCase):
    """The NATIVE figure must follow the accounting, not a hardcoded omission."""

    BIPS = (
        "test_external_corpus.ExternalCorpusTests."
        "test_bips_clone_has_distinct_histories_and_exact_token_identity"
    )

    def test_authorised_omission_makes_it_partially_verified(self):
        record = native_check_record(authorized=((self.BIPS, "needs the pinned BIPs clone"),))
        row = resolve_native(record)
        self.assertEqual(row["status"], reproduce.PARTIALLY_VERIFIED)
        self.assertTrue(all(assertion["ok"] for assertion in row["assertions"]))
        self.assertTrue(any(self.BIPS in note for note in row["partial"]))
        self.assertTrue(any("pinned BIPs clone" in note for note in row["partial"]))

    def test_full_execution_is_reproduced_not_partial(self):
        # Regression: the figure used to require exactly 176 passes, so a host
        # with the corpus (177/177) succeeded in the suite and failed the figure.
        record = native_check_record(collected=177, run=177, executed=177, passed=177)
        row = resolve_native(record)
        self.assertEqual(row["status"], reproduce.REPRODUCED)
        self.assertNotIn("partial", row)

    def test_partial_status_is_absent_without_an_omission(self):
        record = native_check_record(collected=177, run=177, executed=177, passed=177)
        self.assertEqual(reproduce.partial_omissions(native_figure(), {"integrated-native": record}), [])
        self.assertNotIn("partial", resolve_native(record))

    def test_unauthorised_skip_fails(self):
        record = native_check_record(
            executed=175,
            passed=175,
            unauthorized=(("test_x.Case.test_y", "no reason"),),
            status=reproduce.FAIL,
        )
        row = resolve_native(record)
        self.assertEqual(row["status"], reproduce.FAIL)

    def test_a_failing_case_fails_even_with_an_authorised_omission(self):
        record = native_check_record(
            executed=176,
            passed=175,
            authorized=((self.BIPS, "needs the pinned BIPs clone"),),
            status=reproduce.FAIL,
        )
        row = resolve_native(record)
        self.assertEqual(row["status"], reproduce.FAIL)

    def test_missing_toolchain_with_explicit_permission_is_blocked(self):
        record = native_check_record(status=reproduce.MISSING_PREREQ)
        record["detail"] = "sqlite3ext.h not found"
        row = resolve_native(record)
        self.assertEqual(row["status"], reproduce.BLOCKED)
        self.assertEqual(row["blocked_kind"], "prereq")

    def test_controlled_fixture_drives_the_partial_status_end_to_end(self):
        # A real, tiny suite: two cases execute and one is an authorised skip.
        # The status comes from the accounting record, not from the registry.
        authorized = {
            "test_partial_native.PartialNativeFixture."
            "test_gamma_requires_external_corpus": "fixture: external corpus absent"
        }
        record = run_fixture_named(
            "integrated-native",
            policy("partial_native", min_collected=3, min_passed=2, authorized=authorized),
        )
        self.assertEqual(record["status"], reproduce.PASS)
        self.assertEqual(record["artifacts"]["executed"], 2)
        self.assertEqual(len(record["artifacts"]["authorized_skips"]), 1)

        figure = native_figure()
        figure["assertions"] = [
            assertion
            for assertion in figure["assertions"]
            if "build_and_load_confirmed" not in assertion["path"]
        ]
        figure["assertions"][0]["expected"] = 3
        row = resolve_native(record, figure)
        self.assertEqual(row["status"], reproduce.PARTIALLY_VERIFIED)
        self.assertTrue(
            any("test_gamma_requires_external_corpus" in note for note in row["partial"])
        )

    def test_controlled_fixture_without_a_skip_is_reproduced(self):
        record = run_fixture_named(
            "integrated-native", policy("passing", min_collected=2, min_passed=2)
        )
        self.assertEqual(record["status"], reproduce.PASS)

        figure = native_figure()
        figure["assertions"] = [
            assertion
            for assertion in figure["assertions"]
            if "build_and_load_confirmed" not in assertion["path"]
        ]
        figure["assertions"][0]["expected"] = 2
        row = resolve_native(record, figure)
        self.assertEqual(row["status"], reproduce.REPRODUCED)
        self.assertNotIn("partial", row)


class OperationalErrorTests(unittest.TestCase):
    """Malformed inputs and harness failures become failed checks, not aborts."""

    def run_with(self, error: BaseException):
        entry = {
            "id": "probe-check",
            "title": "fixture check",
            "tier": "core",
            "action": mock.Mock(side_effect=error),
        }
        with tempfile.TemporaryDirectory() as temporary:
            report_path = Path(temporary) / "report.json"
            stdout = io.StringIO()
            with mock.patch.object(
                reproduce, "build_plan", return_value=[entry]
            ), mock.patch.object(reproduce, "FIGURES", []), contextlib.redirect_stdout(
                stdout
            ):
                code = reproduce.main(["--json", str(report_path)])
            written = report_path.is_file()
            report = json.loads(report_path.read_text()) if written else None
        return code, report, written, stdout.getvalue()

    def assert_failed_check(self, error, *needles, kind=None):
        code, report, written, printed = self.run_with(error)
        self.assertTrue(written, printed[-2000:])
        self.assertEqual(code, 1, printed[-2000:])
        check = report["checks"][0]
        self.assertEqual(check["status"], reproduce.FAIL)
        self.assertEqual(check["id"], "probe-check")
        for needle in needles:
            self.assertIn(needle, check["detail"])
        if kind is not None:
            self.assertIn(kind, check["detail"])
        # Never reinterpreted as an authorised omission or a missing prereq.
        self.assertEqual(report["summary"]["result"], "failed")
        self.assertEqual(report["summary"]["permitted_omissions"], [])
        self.assertEqual(report["summary"]["checks_skipped_allowed"], [])
        self.assertEqual(report["summary"]["checks_missing_prerequisite"], [])
        self.assertEqual(report["checks"][0]["status"], reproduce.FAIL)
        self.assertIn("not a permitted omission", check["detail"])

    def test_malformed_json_writes_a_failed_check_and_a_report(self):
        self.assert_failed_check(
            json.JSONDecodeError("Expecting value", '{"runs":', 9),
            "malformed JSON",
            "line 1 column 10",
            kind="JSONDecodeError",
        )

    def test_missing_artifact_field_writes_a_failed_check(self):
        self.assert_failed_check(KeyError("runs"), "missing expected field", "has no key 'runs'")

    def test_subprocess_timeout_writes_a_failed_check(self):
        self.assert_failed_check(
            subprocess.TimeoutExpired(["python3", "benchmark.py"], 900),
            "subprocess timeout",
            "did not finish within 900s",
        )

    def test_filesystem_failure_writes_a_failed_check(self):
        self.assert_failed_check(
            FileNotFoundError(2, "No such file or directory", "experiments/x.json"),
            "filesystem error",
            "experiments/x.json",
        )

    def test_unreadable_text_writes_a_failed_check(self):
        error = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        self.assert_failed_check(error, "unreadable text")

    def test_a_missing_prerequisite_is_still_a_prerequisite_not_a_failure(self):
        def missing() -> dict:
            raise reproduce.PrerequisiteError("no compiler")

        entry = {"id": "probe-check", "title": "fixture check", "tier": "core", "action": missing}
        with tempfile.TemporaryDirectory() as temporary:
            report_path = Path(temporary) / "report.json"
            with mock.patch.object(
                reproduce, "build_plan", return_value=[entry]
            ), mock.patch.object(reproduce, "FIGURES", []), contextlib.redirect_stdout(io.StringIO()):
                code = reproduce.main(["--json", str(report_path)])
            report = json.loads(report_path.read_text())
        self.assertEqual(code, 2)
        self.assertEqual(report["checks"][0]["status"], reproduce.MISSING_PREREQ)
        self.assertEqual(report["summary"]["result"], "failed")


if __name__ == "__main__":
    unittest.main()
