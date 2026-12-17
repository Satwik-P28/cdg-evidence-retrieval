#!/usr/bin/env python3
"""Regression guard for the experiment dependency declaration (issue #151 item 1).

The Phase 0.1 joint-evidence harness (``experiments/joint-evidence/``) needs
``scipy`` for its ILP validation path (``scipy.optimize.milp``, present from
1.9) and ``zstandard`` for real frame bytes. Both are optional: a plain
``pip install -e .`` must stay dependency-free, and a clean environment must be
able to obtain the harness dependencies from a declared, pinned extra instead of
a manual ``pip install scipy``.

These are metadata checks only. They run without scipy, zstandard or the native
FTS5 extension installed, so they fail in exactly the situation the issue
describes rather than being skipped alongside it.
"""

from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS_EXTRA = "experiments"
# Lowest scipy release that provides scipy.optimize.milp; the harness raises
# SolverDependencyMissing("... requires scipy>=1.9 ...") below this.
MINIMUM_SCIPY = (1, 9)
PINNED = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>\d+(?:\.\d+)+)$")


def project_metadata() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]


def versions(requirements: list[str]) -> dict[str, str]:
    """Map distribution name to pinned version, failing on anything unpinned."""
    pinned: dict[str, str] = {}
    for requirement in requirements:
        match = PINNED.match(requirement.strip())
        if match is None:
            raise AssertionError(
                f"requirement {requirement!r} is not exactly pinned as name==version"
            )
        pinned[match.group("name").lower()] = match.group("version")
    return pinned


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class ExperimentDependencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project = project_metadata()
        self.extras = self.project.get("optional-dependencies", {})

    def test_scipy_is_not_a_default_dependency(self):
        defaults = {canonical(requirement.split("==")[0].split()[0]) for requirement in
                    self.project.get("dependencies", [])}
        self.assertNotIn(
            "scipy",
            defaults,
            "scipy must stay optional: the package itself does not import it and a "
            "default dependency would make every install pay for the ILP path",
        )

    def test_experiments_extra_is_declared(self):
        self.assertIn(
            EXPERIMENTS_EXTRA,
            self.extras,
            "the Phase 0.1 harness dependencies must come from a declared extra so a "
            "clean environment does not need a manual install (issue #151 item 1)",
        )

    def test_experiments_extra_declares_scipy_and_zstandard(self):
        pinned = versions(self.extras.get(EXPERIMENTS_EXTRA, []))
        self.assertIn("scipy", pinned, "the ILP validation path needs scipy")
        self.assertIn("zstandard", pinned, "the harness charges real Zstd frame bytes")

    def test_every_experiment_requirement_is_exactly_pinned(self):
        for requirement in self.extras.get(EXPERIMENTS_EXTRA, []):
            self.assertRegex(
                requirement.strip(),
                PINNED,
                f"{requirement!r} must carry an exact '==' pin, not a range",
            )

    def test_scipy_pin_satisfies_the_milp_floor(self):
        pinned = versions(self.extras.get(EXPERIMENTS_EXTRA, []))
        declared = tuple(int(part) for part in pinned["scipy"].split("."))
        self.assertGreaterEqual(
            declared[: len(MINIMUM_SCIPY)],
            MINIMUM_SCIPY,
            f"scipy {pinned['scipy']} predates scipy.optimize.milp, which the harness "
            f"requires at >= {'.'.join(str(part) for part in MINIMUM_SCIPY)}",
        )

    def test_zstandard_pin_matches_the_compressed_extra(self):
        experiments = versions(self.extras.get(EXPERIMENTS_EXTRA, []))
        compressed = versions(self.extras.get("compressed", []))
        self.assertEqual(
            experiments["zstandard"],
            compressed["zstandard"],
            "the harness and the compressed extra must agree on the tested zstandard pin",
        )


if __name__ == "__main__":
    unittest.main()
