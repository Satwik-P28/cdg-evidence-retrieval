"""Negative controls for the documentation link and claim audit.

Each fixture under `fixtures/` is a miniature repository with a deliberately
broken document. A check that cannot fail is not a check, so every rule is
exercised against a wrong input: a dangling link, a number that disagrees with
its artifact, an unregistered measurement, a stale registry and a reappearing
withdrawn claim.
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


def run_fixture(name):
    base = FIXTURES / name
    return audit(base, base / "registry.json")


def findings(report, check):
    return [f for f in report.findings if f.check == check]


class CleanFixtureTests(unittest.TestCase):
    def test_clean_fixture_passes(self):
        report = run_fixture("clean")
        self.assertTrue(report.ok, render(report))
        self.assertGreaterEqual(report.links_checked, 2)
        self.assertEqual(report.claims_checked, 2)
        self.assertEqual(report.sources.get("artifact"), 2)

    def test_allowlist_covers_declared_numbers(self):
        report = run_fixture("clean")
        self.assertEqual(findings(report, "number"), [])
        self.assertEqual(sum(report.allowlist_hits.values()), 2)
        self.assertEqual(report.unused_allowlist, [])


class LinkTests(unittest.TestCase):
    def test_broken_relative_link_fails_with_location(self):
        report = run_fixture("broken_link")
        self.assertFalse(report.ok)
        broken = findings(report, "link")
        self.assertEqual(len(broken), 1)
        self.assertEqual(broken[0].doc, "docs/guide.md")
        self.assertEqual(broken[0].line, 3)
        self.assertIn("missing.md", broken[0].message)

    def test_external_links_and_anchors_are_ignored(self):
        base = FIXTURES / "clean"
        report = audit(base, base / "registry.json")
        self.assertEqual([f for f in report.findings if f.check == "link"], [])


class ClaimTests(unittest.TestCase):
    def test_wrong_number_reports_quoted_and_found(self):
        report = run_fixture("claim_mismatch")
        self.assertFalse(report.ok)
        mismatches = findings(report, "claim")
        self.assertEqual(len(mismatches), 1)
        text = mismatches[0].render()
        self.assertIn("docs/guide.md:3", text)
        self.assertIn("quoted 5,300,000", text)
        self.assertIn("the source gives 5210112", text)
        self.assertIn("artifacts/results.json", text)

    def test_unregistered_measurement_fails(self):
        report = run_fixture("unregistered")
        self.assertFalse(report.ok)
        unregistered = findings(report, "number")
        self.assertEqual(len(unregistered), 1)
        self.assertIn("42%", unregistered[0].message)
        self.assertEqual(unregistered[0].line, 5)
        self.assertEqual(render(report).count("RESULT: fail"), 1)

    def test_stale_registry_claim_fails(self):
        report = run_fixture("stale")
        self.assertFalse(report.ok)
        stale = findings(report, "registry")
        self.assertEqual(len(stale), 1)
        self.assertIn("expected 1 occurrence(s)", stale[0].message)

    def test_withdrawn_claim_reappearing_fails(self):
        report = run_fixture("forbidden")
        self.assertFalse(report.ok)
        forbidden = findings(report, "forbidden")
        self.assertEqual(len(forbidden), 1)
        self.assertIn("19.4x", forbidden[0].message)
        self.assertEqual(findings(report, "number"), [])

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
        self.assertFalse(audit(base, temp).ok)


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


if __name__ == "__main__":
    unittest.main()
