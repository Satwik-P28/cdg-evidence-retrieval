#!/usr/bin/env python3
"""Run one unittest suite and report exactly what happened to every test.

``python -m unittest`` prints a summary line and an exit status, but it does not
distinguish a test that ran from a test that was skipped, an expected failure or
an unexpected success.  For a reproduction entry point that difference matters:
a suite whose cases are all skipped still prints ``OK`` and exits 0.

This helper discovers the suite, runs it through a counting result class, and
writes the accounting as JSON.  It makes no policy decision -- what counts as an
authorised skip is decided by the caller (``scripts/reproduce.py``).

Usage:
    python3 scripts/repro_suite.py --start-directory tests --pattern 'test_*.py' \
        --json-out /tmp/suite.json

The JSON report has ``collected`` (cases discovered), ``run`` (cases started,
which includes skipped ones), ``passed`` (bodies that ran to completion),
``skipped``, ``expected_failures``, ``unexpected_successes``, ``failures`` and
``errors``, each list carrying the test id and, where relevant, the reason.
"""

from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path


def flatten(suite: unittest.TestSuite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


class AccountingResult(unittest.TextTestResult):
    """TextTestResult that keeps the identity of every non-passing test."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped_tests: list[dict] = []
        self.expected_failure_tests: list[dict] = []
        self.unexpected_success_tests: list[dict] = []
        self.failed_tests: list[dict] = []
        self.error_tests: list[dict] = []

    def addSkip(self, test, reason):  # noqa: N802 - unittest API
        super().addSkip(test, reason)
        self.skipped_tests.append({"test": test.id(), "reason": reason})

    def addExpectedFailure(self, test, err):  # noqa: N802 - unittest API
        super().addExpectedFailure(test, err)
        self.expected_failure_tests.append({"test": test.id()})

    def addUnexpectedSuccess(self, test):  # noqa: N802 - unittest API
        super().addUnexpectedSuccess(test)
        self.unexpected_success_tests.append({"test": test.id()})

    def addFailure(self, test, err):  # noqa: N802 - unittest API
        super().addFailure(test, err)
        self.failed_tests.append({"test": test.id(), "detail": self._exc_info_to_string(err, test)})

    def addError(self, test, err):  # noqa: N802 - unittest API
        super().addError(test, err)
        self.error_tests.append({"test": test.id(), "detail": self._exc_info_to_string(err, test)})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one unittest suite with explicit accounting.")
    parser.add_argument("--start-directory", type=Path, required=True)
    parser.add_argument("--pattern", default="test_*.py")
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args(argv)

    start = args.start_directory.resolve()
    if not start.is_dir():
        print(f"error: {start} is not a directory", file=sys.stderr)
        return 2

    loader = unittest.TestLoader()
    try:
        suite = loader.discover(str(start), pattern=args.pattern)
    except Exception as error:  # discovery imports the modules; report, never skip
        print(f"error: discovery failed: {error}", file=sys.stderr)
        return 1

    collected_cases = list(flatten(suite))
    runner = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=AccountingResult)
    result: AccountingResult = runner.run(suite)

    skipped = len(result.skipped_tests)
    expected_failures = len(result.expected_failure_tests)
    unexpected_successes = len(result.unexpected_success_tests)
    failures = len(result.failed_tests)
    errors = len(result.error_tests)
    passed = result.testsRun - skipped - expected_failures - failures - errors - unexpected_successes

    report = {
        "start_directory": str(start),
        "pattern": args.pattern,
        "collected": len(collected_cases),
        "run": result.testsRun,
        "passed": passed,
        "skipped": result.skipped_tests,
        "expected_failures": result.expected_failure_tests,
        "unexpected_successes": result.unexpected_success_tests,
        "failures": result.failed_tests,
        "errors": result.error_tests,
        "test_ids": [test.id() for test in collected_cases],
    }
    args.json_out.write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"accounting: collected={report['collected']} run={report['run']} "
        f"passed={passed} skipped={skipped} expected_failures={expected_failures} "
        f"unexpected_successes={unexpected_successes} failures={failures} errors={errors}",
        file=sys.stderr,
    )
    return 0 if failures == 0 and errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
