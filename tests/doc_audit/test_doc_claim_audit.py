"""Negative controls for the documentation link and claim audit.

Each fixture under `fixtures/` is a miniature repository with one deliberately
wrong thing in it. A check that cannot fail is not a check, so every rule is
exercised against an adversarial input:

    broken_link       a relative link whose target does not exist
    claim_mismatch    a quoted number that disagrees with its artifact
    unregistered      a measurement with no binding
    stale             a registry quote the document no longer contains
    forbidden         withdrawn wording that reappeared
    units             measurement units outside the old token set (GB, s)
    new_doc           a new consolidation document nobody registered
    contextless       an allowlisted token used outside its declared context
    unit_truncated    a quote that stops before the unit, leaving it unverified
    rounding          a registry value rounded past the printed precision
    sign_unquoted     a quote that starts after the sign, leaving it unverified
    duplicate_quote   a repeated sentence the registry counts once
    forbidden_readme  withdrawn wording in README, outside the audited docs
    artifact_drift    an artifact changed under a claim that still verifies
    invalid           a registry that is structurally wrong in several ways
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.doc_claim_audit import audit, render

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "doc_claim_audit.py"
WORKFLOW = REPO / ".github" / "workflows" / "docs-claim-audit.yml"


def run_fixture(name):
    base = FIXTURES / name
    return audit(base, base / "registry.json")


def findings(report, check):
    return [f for f in report.findings if f.check == check]


class CleanFixtureTests(unittest.TestCase):
    def test_clean_fixture_passes(self):
        report = run_fixture("clean")
        self.assertTrue(report.ok, render(report))
        self.assertEqual(report.links_checked, 2)
        self.assertEqual(report.claims_checked, 2)
        self.assertEqual(report.sources.get("artifact"), 2)

    def test_contextual_exceptions_are_counted_and_exhausted(self):
        report = run_fixture("clean")
        self.assertEqual(findings(report, "number"), [])
        self.assertEqual(report.measured_exception, {"not-a-measurement": 2})
        self.assertEqual(report.measured_uncovered, 0)
        self.assertEqual(report.unused_exceptions, [])


class LinkTests(unittest.TestCase):
    def test_broken_relative_link_fails_with_location(self):
        report = run_fixture("broken_link")
        broken = findings(report, "link")
        self.assertEqual(len(broken), 1)
        self.assertEqual(broken[0].doc, "docs/guide.md")
        self.assertEqual(broken[0].line, 3)
        self.assertIn("missing.md", broken[0].message)

    def test_external_links_and_anchors_are_ignored(self):
        report = run_fixture("clean")
        self.assertEqual(findings(report, "link"), [])


class ClaimTests(unittest.TestCase):
    def test_wrong_number_reports_quoted_and_found(self):
        report = run_fixture("claim_mismatch")
        mismatches = findings(report, "claim")
        self.assertEqual(len(mismatches), 1)
        text = mismatches[0].render()
        self.assertIn("docs/guide.md:3", text)
        self.assertIn("quoted 5,300,000", text)
        self.assertIn("the source gives 5210112", text)
        self.assertIn("artifacts/results.json", text)

    def test_artifact_change_under_a_claim_fails(self):
        """An artifact edit is caught the moment the audit runs on it."""
        report = run_fixture("artifact_drift")
        self.assertFalse(report.ok)
        text = findings(report, "claim")[0].render()
        self.assertIn("quoted 5,210,112", text)
        self.assertIn("the source gives 5210113", text)

    def test_unregistered_measurement_fails(self):
        report = run_fixture("unregistered")
        unregistered = findings(report, "number")
        self.assertEqual(len(unregistered), 1)
        self.assertIn("42%", unregistered[0].message)
        self.assertEqual(unregistered[0].line, 5)

    def test_stale_registry_claim_fails(self):
        report = run_fixture("stale")
        stale = findings(report, "registry")
        self.assertEqual(len(stale), 1)
        self.assertIn("quote occurs 0 time(s)", stale[0].message)

    def test_missing_artifact_fails_closed(self):
        base = FIXTURES / "claim_mismatch"
        registry = json.loads((base / "registry.json").read_text())
        registry["artifacts"]["@a"] = "artifacts/absent.json"
        temp = base / "registry-absent.json"
        temp.write_text(json.dumps(registry))
        self.addCleanup(temp.unlink)
        report = audit(base, temp)
        self.assertFalse(report.ok)
        self.assertTrue(any("source could not be read" in f.message for f in findings(report, "claim")))

    def test_sign_is_not_ignored(self):
        base = FIXTURES / "claim_mismatch"
        registry = json.loads((base / "registry.json").read_text())
        registry["claims"][0]["sites"][0]["value"] = "-5,300,000"
        temp = base / "registry-sign.json"
        temp.write_text(json.dumps(registry))
        self.addCleanup(temp.unlink)
        report = audit(base, temp)
        self.assertFalse(report.ok)
        self.assertTrue(any("does not equal the declared token" in f.message
                            for f in findings(report, "registry")))


class UnitScanningTests(unittest.TestCase):
    """Item 3: units the old scan ignored are now measurements."""

    def test_gb_and_seconds_are_measurements(self):
        report = run_fixture("units")
        uncovered = findings(report, "number")
        self.assertEqual([f.message for f in uncovered][0], "measurement '2.5 GB' is not traceable")
        self.assertEqual([f.message for f in uncovered][1], "measurement '180 s' is not traceable")
        self.assertEqual(report.measured_uncovered, 2)

    def test_non_measurement_tokens_are_accounted_for(self):
        report = run_fixture("units")
        self.assertEqual(report.measurements + report.non_measurement_total, 2)
        self.assertIn("RESULT: fail", render(report))


class DocumentDiscoveryTests(unittest.TestCase):
    """Item 6: a new consolidation document is audited without registration."""

    def test_new_document_is_discovered_and_fails_closed(self):
        report = run_fixture("new_doc")
        self.assertEqual(report.documents,
                         ["docs/consolidation/README.md", "docs/consolidation/new-report.md"])
        uncovered = findings(report, "number")
        self.assertEqual(len(uncovered), 1)
        self.assertEqual(uncovered[0].doc, "docs/consolidation/new-report.md")
        self.assertIn("42%", uncovered[0].message)


class ContextualExceptionTests(unittest.TestCase):
    """Item 2: an exception covers a context, not a document."""

    def test_token_outside_its_context_fails(self):
        report = run_fixture("contextless")
        self.assertFalse(report.ok)
        outside = findings(report, "exception")
        self.assertEqual(len(outside), 1)
        self.assertIn("appears outside its declared context", outside[0].message)
        uncovered = findings(report, "number")
        self.assertEqual(len(uncovered), 1)
        self.assertIn("declared by exception 'threshold-20'", uncovered[0].detail)

    def test_unused_exception_is_reported(self):
        base = FIXTURES / "contextless"
        registry = json.loads((base / "registry.json").read_text())
        registry["exceptions"][0]["context"] = "The 20% threshold was not met"
        temp = base / "registry-unused.json"
        temp.write_text(json.dumps(registry))
        self.addCleanup(temp.unlink)
        report = audit(base, temp)
        self.assertFalse(report.ok)
        self.assertTrue(any("appears outside" in f.message for f in findings(report, "exception")))


class BindingValidationTests(unittest.TestCase):
    """Item 5: exact token, unit, sign and occurrence count."""

    def test_quote_stopping_before_a_unit_fails(self):
        report = run_fixture("unit_truncated")
        self.assertFalse(report.ok)
        registry = findings(report, "registry")
        self.assertTrue(any("quote stops before a unit" in f.message for f in registry), render(report))
        self.assertTrue(any("5,210,112 MB" in f.message for f in findings(report, "number")))

    def test_value_rounded_past_the_printed_token_fails(self):
        report = run_fixture("rounding")
        self.assertFalse(report.ok)
        registry = findings(report, "registry")
        self.assertTrue(any("does not appear in its quote" in f.message for f in registry), render(report))
        self.assertEqual([f.message for f in findings(report, "number")],
                         ["measurement '12.04%' is not traceable"])

    def test_quote_starting_after_a_sign_fails(self):
        report = run_fixture("sign_unquoted")
        self.assertFalse(report.ok)
        registry = findings(report, "registry")
        self.assertTrue(any("quote begins at a sign" in f.message for f in registry), render(report))
        self.assertTrue(any("+1.50%" in f.message for f in findings(report, "number")))

    def test_duplicate_quote_breaks_the_declared_count(self):
        report = run_fixture("duplicate_quote")
        self.assertFalse(report.ok)
        registry = findings(report, "registry")
        self.assertTrue(any("quote occurs 2 time(s)" in f.message for f in registry), render(report))

    def test_structurally_invalid_registry_fails(self):
        report = run_fixture("invalid")
        self.assertFalse(report.ok)
        messages = " | ".join(f.message for f in findings(report, "registry"))
        for expected in ("unknown registry key 'allowlist'",
                         "source kind must be 'json' or 'literal'",
                         "duplicate claim id",
                         "unknown site key 'unit'",
                         "kind must be one of"):
            self.assertIn(expected, messages)


class ForbiddenTests(unittest.TestCase):
    def test_withdrawn_claim_reappearing_fails(self):
        report = run_fixture("forbidden")
        forbidden = findings(report, "forbidden")
        self.assertEqual(len(forbidden), 1)
        self.assertIn("19.4x", forbidden[0].message)
        self.assertEqual(findings(report, "number"), [])

    def test_readme_is_scanned_by_forbidden_rules(self):
        report = run_fixture("forbidden_readme")
        forbidden = findings(report, "forbidden")
        self.assertEqual(len(forbidden), 1)
        self.assertEqual(forbidden[0].doc, "README.md")
        self.assertIn("19.4x", forbidden[0].message)


class CliTests(unittest.TestCase):
    def cli(self, fixture):
        base = FIXTURES / fixture
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(base),
             "--registry", str(base / "registry.json")],
            capture_output=True, text=True,
        )

    def test_cli_exit_zero_on_clean_fixture(self):
        result = self.cli("clean")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: pass", result.stdout)

    def test_cli_exit_one_on_mismatch(self):
        result = self.cli("claim_mismatch")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RESULT: fail", result.stdout)
        self.assertIn("the source gives 5210112", result.stdout)


class WorkflowTriggerTests(unittest.TestCase):
    """Item 1: nothing that can change a claim may skip the audit.

    The workflow deliberately has no `paths:` filter, because the things that can
    break a claim — an artifact, the claim ledger, a deleted link target — live
    outside `docs/`. These assertions fail if someone narrows the trigger again.
    """

    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_pull_request_has_no_path_filter(self):
        block = self.text.split("on:", 1)[1].split("\npermissions:", 1)[0]
        self.assertIn("pull_request:", block)
        self.assertNotIn("paths:", block)

    def test_push_to_main_and_manual_dispatch_are_configured(self):
        block = self.text.split("on:", 1)[1].split("\npermissions:", 1)[0]
        self.assertIn("branches: [main]", block)
        self.assertIn("workflow_dispatch:", block)

    def test_job_runs_the_tests_and_the_audit(self):
        self.assertIn("tests.doc_audit.test_doc_claim_audit", self.text)
        self.assertIn("scripts/doc_claim_audit.py", self.text)
        self.assertNotIn("continue-on-error", self.text)

    def test_no_other_workflow_is_touched_by_this_job(self):
        for path in (REPO / ".github" / "workflows").glob("*.yml"):
            if path.name == WORKFLOW.name:
                continue
            self.assertNotIn("doc_claim_audit", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
