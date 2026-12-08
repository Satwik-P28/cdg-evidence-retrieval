#!/usr/bin/env python3
"""Reproduce CDG's committed record from a clean checkout.

This is the maintenance-phase entry point.  It does three things and nothing
else:

1. prints the environment it actually ran in and the dependency contract it
   enforced (Python, SQLite, FTS5, platform, git HEAD, compiler, SQLite
   extension header, pinned package versions);
2. runs every check whose inputs are committed to this repository, verifying
   each check's prerequisites first and accounting for every test a suite
   collects, runs, passes, skips or expects to fail;
3. prints a per-figure status table -- REPRODUCED, PARTIALLY VERIFIED, NOT
   REPRODUCIBLE WITHOUT DATA, MISSING ARTIFACT, BLOCKED, NOT RUN or FAIL -- and,
   with ``--json``, writes the same report as machine-readable JSON.

No check downloads a dataset, builds a corpus, calls a paid service or writes
inside the checkout.  A missing prerequisite is a loud failure that names the
command which fixes it; nothing is skipped silently.  The development escape
hatch ``CDG_ALLOW_MISSING_NATIVE=1`` is deliberately ignored here so a
reproduction cannot lose the native FTS5 contract without saying so.

Fail-closed rules, in the order they apply:

* an unknown check status or an unknown ``--only`` identifier is an error, not a
  default;
* a figure is never REPRODUCED unless every check it depends on passed in this
  invocation, and every recorded number it displays is asserted against the
  regenerated data;
* a suite that skips, expects failures, or executes fewer cases than recorded is
  a failure; only skips listed in ``SuitePolicy.authorized_skips`` (with a
  reason) are reported as permitted omissions;
* packages are checked against the exact versions in
  ``requirements-repro.lock`` before a check uses them, so a direct invocation
  with the wrong environment cannot report success;
* a check that raises an expected operational error -- malformed JSON, a missing
  artifact field, a subprocess timeout or a filesystem failure -- becomes an
  explicit failed check with a diagnostic, so the run still finishes and still
  writes the requested report.  Such an error is never re-labelled as a
  permitted omission;
* a figure failure forces a failed result classification, so the exit code, the
  printed result line and the JSON ``summary.result`` can never disagree.

Usage:
    ./scripts/reproduce.sh
    python3 scripts/reproduce.py --allow-missing-native
    python3 scripts/reproduce.py --json /tmp/cdg-reproduction.json

Documentation: docs/reproduction.md
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 12)
LOCKFILE = ROOT / "requirements-repro.lock"
SUITE_RUNNER = ROOT / "scripts" / "repro_suite.py"

RECONSTRUCT = ROOT / "research" / "validation" / "integrated-archive" / "reconstruct.py"
RECONSTRUCT_COMMITTED = (
    ROOT / "research" / "validation" / "integrated-archive" / "independent-reconstruction.json"
)
RECONSTRUCT_SOURCES = ROOT / "experiments"
ROUND32_RESULTS = ROOT / "experiments" / "round-32" / "results.json"
ROUND32_SOURCE_DIR = ROOT / "experiments" / "round-42" / "inputs"
ROUND32_INPUTS = [ROUND32_SOURCE_DIR / f"round{index}.md" for index in (24, 25, 26, 27, 28)]
ROUND30_RESULTS = ROOT / "experiments" / "round-30" / "contentless_all_results.json"
ROUND30_INPUT_DIR = ROOT / "experiments" / "round-30" / "inputs"
JOINT_AUDIT = ROOT / "experiments" / "joint-evidence" / "audit_results.py"
EDIT_IMPACT = ROOT / "experiments" / "edit-impact-audit"
GOVERNANCE = ROOT / "research-governance" / "reanalyze_claim.py"

PASS = "PASS"
FAIL = "FAIL"
MISSING_PREREQ = "MISSING PREREQUISITE"
MISSING_ARTIFACT = "MISSING ARTIFACT"
SKIPPED_ALLOWED = "SKIPPED (allowed)"
KNOWN_STATUSES = frozenset({PASS, FAIL, MISSING_PREREQ, MISSING_ARTIFACT, SKIPPED_ALLOWED})

REPRODUCED = "REPRODUCED"
PARTIALLY_VERIFIED = "PARTIALLY VERIFIED"
DATA_REQUIRED = "NOT REPRODUCIBLE WITHOUT DATA"
BLOCKED = "BLOCKED (system prerequisite)"
NOT_RUN = "NOT RUN (not selected)"

RAN_RE = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

#: Reconstruction sections that describe the host, not the record.  Everything
#: else in the regenerated file must equal the committed file exactly.
RECONSTRUCTION_HOST_DEPENDENT = ("environment", "availability")

#: A check's status that makes a dependent figure non-positive.
BLOCKING_STATUSES = (MISSING_PREREQ, SKIPPED_ALLOWED)


class PrerequisiteError(RuntimeError):
    """A required input, package or system tool is absent or pinned to another version."""


#: Exceptions a check may raise when a committed artifact is malformed, a field it
#: needs is absent or a child process or the filesystem misbehaves.  They are
#: expected operational failures: the run records them against the check and
#: continues, so the report is still produced.  ``PrerequisiteError`` is handled
#: separately (a missing prerequisite, not a broken one).
OPERATIONAL_ERRORS: tuple[type[BaseException], ...] = (
    subprocess.TimeoutExpired,
    json.JSONDecodeError,
    UnicodeDecodeError,
    FileNotFoundError,
    PermissionError,
    OSError,
    KeyError,
    IndexError,
    TypeError,
    ValueError,
)


def _short(value: object, limit: int = 160) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "..."


def describe_operational_error(error: BaseException) -> tuple[str, str]:
    """Name an expected operational exception and say what to do about it."""
    if isinstance(error, subprocess.TimeoutExpired):
        command = error.cmd if isinstance(error.cmd, str) else " ".join(str(part) for part in error.cmd or [])
        return (
            "subprocess timeout",
            f"`{_short(command)}` did not finish within {error.timeout}s; run it directly to see "
            "whether it is hung or the host is simply slower than this timeout allows",
        )
    if isinstance(error, json.JSONDecodeError):
        return (
            "malformed JSON",
            f"a committed artifact is not valid JSON at line {error.lineno} column {error.colno} "
            f"({error.msg}): {_short(error.doc)}",
        )
    if isinstance(error, UnicodeDecodeError):
        return (
            "unreadable text",
            f"a committed file is not valid {error.encoding} at byte {error.start} "
            f"({error.reason}); the checkout is corrupt or the file is not text",
        )
    if isinstance(error, KeyError):
        return (
            "missing expected field",
            f"a committed artifact has no key {error.args[0]!r}; the file no longer has the "
            "shape this check requires",
        )
    if isinstance(error, (IndexError, LookupError)):
        return (
            "missing expected field",
            f"{error}; the committed artifact no longer has the shape this check requires",
        )
    if isinstance(error, FileNotFoundError):
        return ("filesystem error", f"required path {error.filename!r} does not exist")
    if isinstance(error, PermissionError):
        return ("filesystem error", f"permission denied for {error.filename!r}")
    if isinstance(error, OSError):
        return (
            "filesystem error",
            f"{error.strerror or error}" + (f" ({error.filename})" if error.filename else ""),
        )
    if isinstance(error, TypeError):
        return (
            "unexpected artifact shape",
            f"{error}; a committed value is not the type this check expects",
        )
    return (
        "unexpected value",
        f"{error}; a committed value is not the value this check expects",
    )


def operational_failure(entry: dict, error: BaseException, seconds: float = 0.0) -> dict:
    """Record an expected operational exception as a failed check, never as an omission."""
    kind, explanation = describe_operational_error(error)
    captured = getattr(error, "stdout", None) or getattr(error, "stderr", None)
    if isinstance(captured, bytes):
        captured = captured.decode("utf-8", "replace")
    return check_result(
        entry["id"],
        entry["title"],
        entry["tier"],
        FAIL,
        f"{kind} ({type(error).__name__}): {explanation}. The check did not complete, so it is "
        "failed; this is not a permitted omission",
        seconds,
        captured if isinstance(captured, str) else f"{type(error).__name__}: {error}",
    )


# --------------------------------------------------------------------------
# process helpers
# --------------------------------------------------------------------------


def child_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    # The reproduction must not inherit the development skip for native FTS5.
    env.pop("CDG_ALLOW_MISSING_NATIVE", None)
    env.pop("CDG_REQUIRE_NATIVE", None)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + existing if existing else "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def execute(
    argv: list[str],
    *,
    cwd: Path = ROOT,
    extra_env: dict[str, str] | None = None,
    timeout: int = 900,
) -> tuple[subprocess.CompletedProcess, float]:
    started = time.monotonic()
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        env=child_environment(extra_env),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc, time.monotonic() - started


def tail(text: str, lines: int = 25) -> str:
    stripped = [line for line in (text or "").strip().splitlines() if line.strip()]
    return "\n".join(stripped[-lines:])


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def check_result(
    check_id: str,
    title: str,
    tier: str,
    status: str,
    detail: str,
    seconds: float,
    output: str = "",
    artifacts: dict | None = None,
) -> dict:
    if status not in KNOWN_STATUSES:
        raise ValueError(f"check {check_id} produced unknown status {status!r}")
    return {
        "id": check_id,
        "title": title,
        "tier": tier,
        "status": status,
        "detail": detail,
        "seconds": round(seconds, 2),
        "output_tail": tail(output),
        "artifacts": artifacts or {},
    }


# --------------------------------------------------------------------------
# environment and the dependency contract
# --------------------------------------------------------------------------


def installed_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        pass
    try:
        module = __import__(name)
    except Exception:
        return None
    return getattr(module, "__version__", "present")


def load_lock_pins(path: Path = LOCKFILE) -> dict[str, str]:
    """Parse ``name==version`` pins from the reproduction lock.

    Raises if the lock is absent or contains anything that is not an exact pin,
    because a range would silently make the environment contract unverifiable.
    """
    if not path.is_file():
        raise PrerequisiteError(f"missing dependency lock {relative(path)}")
    pins: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "==" not in line or ";" in line or ">=" in line or "~=" in line:
            raise PrerequisiteError(
                f"{relative(path)} line {raw.strip()!r} is not an exact `name==version` pin; "
                "the reproduction environment must be fully pinned"
            )
        name, version = line.split("==", 1)
        pins[name.strip().replace("_", "-").lower()] = version.strip()
    if not pins:
        raise PrerequisiteError(f"{relative(path)} contains no pins")
    return pins


def fts5_available() -> bool:
    try:
        connection = sqlite3.connect(":memory:")
        try:
            connection.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
        finally:
            connection.close()
        return True
    except sqlite3.Error:
        return False


def find_sqlite_header() -> Path | None:
    candidates: list[Path] = []
    for variable in ("SQLITE3EXT_INCLUDE", "SQLITE_AMALGAMATION"):
        value = os.environ.get(variable)
        if value:
            candidates.append(Path(value))
    candidates += [Path("/usr/include"), Path("/usr/local/include"), Path("/usr/include/sqlite3")]
    pkg_config = shutil.which("pkg-config")
    if pkg_config:
        try:
            flags = subprocess.run(
                [pkg_config, "--cflags", "sqlite3"], capture_output=True, text=True, timeout=15
            ).stdout
            for token in flags.split():
                if token.startswith("-I"):
                    candidates.append(Path(token[2:]))
        except (subprocess.SubprocessError, OSError):
            pass
    for directory in candidates:
        header = directory / "sqlite3ext.h"
        if header.is_file():
            return header
    return None


def git_head() -> str:
    git = shutil.which("git")
    if not git:
        return "git unavailable"
    try:
        head = subprocess.run(
            [git, "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, timeout=15
        ).stdout.strip()
        dirty = subprocess.run(
            [git, "status", "--porcelain"], cwd=str(ROOT), capture_output=True, text=True, timeout=15
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return "git unavailable"
    if not head:
        return "not a git checkout"
    return head + (" (dirty worktree)" if dirty else " (clean worktree)")


def dependency_contract(pins: dict[str, str]) -> dict:
    observed = {}
    for name, pinned in pins.items():
        installed = installed_version(name)
        observed[name] = {
            "pinned": pinned,
            "installed": installed,
            "match": installed == pinned,
        }
    return {
        "lockfile": relative(LOCKFILE),
        "mode": "version-pinned",
        "hashes_recorded": False,
        "note": (
            "requirements-repro.lock pins exact versions but records no hashes, so this is a "
            "version-pinned environment, not a fully hash-locked one"
        ),
        "packages": observed,
    }


def collect_environment(pins: dict[str, str]) -> dict:
    compiler = shutil.which("gcc") or shutil.which("cc")
    compiler_version = None
    if compiler:
        try:
            compiler_version = subprocess.run(
                [compiler, "--version"], capture_output=True, text=True, timeout=15
            ).stdout.splitlines()[0]
        except (subprocess.SubprocessError, OSError):
            compiler_version = "version unavailable"
    header = find_sqlite_header()
    observed = {name: installed_version(name) for name in pins}
    return {
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "sqlite": sqlite3.sqlite_version,
        "sqlite_fts5": fts5_available(),
        "zstandard": observed.get("zstandard"),
        "numpy": observed.get("numpy"),
        "scipy": observed.get("scipy"),
        "compiler": compiler_version,
        "sqlite3ext_h": str(header) if header else None,
        "git": git_head(),
        "lockfile": relative(LOCKFILE) if LOCKFILE.is_file() else None,
        "dependency_contract": dependency_contract(pins),
    }


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------


def deterministic_differences(fresh: dict, committed: dict) -> list[str]:
    """Field-level differences between two reconstruction files.

    ``environment`` and ``availability`` describe the host that ran the tool, so
    they are excluded by name.  Everything else -- the 47 checks, every byte
    total, every derived percentage and the input inventory -- must match.
    """
    differences: list[str] = []

    def walk(left, right, path: str) -> None:
        if type(left) is not type(right):
            differences.append(f"{path}: type {type(left).__name__} != {type(right).__name__}")
            return
        if isinstance(left, dict):
            for key in sorted(set(left) | set(right)):
                if key not in left:
                    differences.append(f"{path}.{key}: absent from regenerated")
                elif key not in right:
                    differences.append(f"{path}.{key}: absent from committed")
                else:
                    walk(left[key], right[key], f"{path}.{key}")
        elif isinstance(left, list):
            if len(left) != len(right):
                differences.append(f"{path}: length {len(left)} != {len(right)}")
                return
            for index, (a, b) in enumerate(zip(left, right)):
                walk(a, b, f"{path}[{index}]")
        elif left != right:
            differences.append(f"{path}: {left!r} != {right!r}")

    for key in sorted(set(fresh) | set(committed)):
        if key in RECONSTRUCTION_HOST_DEPENDENT:
            continue
        if key not in fresh:
            differences.append(f"{key}: absent from regenerated")
        elif key not in committed:
            differences.append(f"{key}: absent from committed")
        else:
            walk(fresh[key], committed[key], key)
    return differences


def check_archive_arithmetic() -> dict:
    """47 arithmetic checks over committed result JSON, plus a full comparison."""
    if not RECONSTRUCT.is_file():
        raise PrerequisiteError(f"missing {relative(RECONSTRUCT)}")
    if not RECONSTRUCT_COMMITTED.is_file():
        raise PrerequisiteError(f"missing {relative(RECONSTRUCT_COMMITTED)}")
    with tempfile.TemporaryDirectory(prefix="cdg-repro-") as temporary:
        fresh_path = Path(temporary) / "reconstruction.json"
        proc, seconds = execute(
            [sys.executable, str(RECONSTRUCT), "--out", str(fresh_path)],
            timeout=300,
        )
        output = proc.stdout + proc.stderr
        if proc.returncode != 0:
            return check_result(
                "archive-arithmetic",
                "Integrated-archive arithmetic (47 checks)",
                "core",
                FAIL,
                f"reconstruct.py exited {proc.returncode}; run it directly to see the missing input",
                seconds,
                output,
            )
        fresh = json.loads(fresh_path.read_text())

    committed = json.loads(RECONSTRUCT_COMMITTED.read_text())
    summary = fresh["check_summary"]
    failed = [check["id"] for check in fresh["checks"] if check["status"] != PASS]
    differences = deterministic_differences(fresh, committed)
    statuses = {check["id"]: check["status"] for check in fresh["checks"]}
    compared_sections = len(set(fresh) | set(committed)) - len(RECONSTRUCTION_HOST_DEPENDENT)
    artifacts = {
        "checks": statuses,
        "summary": summary,
        "differences": differences,
        "sections_compared": compared_sections,
        "excluded_sections": list(RECONSTRUCTION_HOST_DEPENDENT),
        "reconstruction": {
            key: value for key, value in fresh.items() if key not in RECONSTRUCTION_HOST_DEPENDENT
        },
    }
    if failed or differences or summary["failed"] or summary["unavailable"]:
        detail = (
            f"{summary['passed']}/{summary['total']} passed; failed={failed or 'none'}; "
            f"{len(differences)} deterministic field(s) differ from the committed file"
            + (f": {'; '.join(differences[:6])}" if differences else "")
        )
        return check_result(
            "archive-arithmetic",
            "Integrated-archive arithmetic (47 checks)",
            "core",
            FAIL,
            detail,
            seconds,
            json.dumps(fresh["check_summary"]),
            artifacts,
        )
    detail = (
        f"{summary['passed']}/{summary['total']} checks PASS; all {compared_sections} deterministic "
        f"sections (checks, byte totals, percentages, input inventory) equal "
        f"{relative(RECONSTRUCT_COMMITTED)}; environment and availability excluded as host-dependent"
    )
    return check_result(
        "archive-arithmetic",
        "Integrated-archive arithmetic (47 checks)",
        "core",
        PASS,
        detail,
        seconds,
        "",
        artifacts,
    )


def check_governance() -> dict:
    if not GOVERNANCE.is_file():
        raise PrerequisiteError(f"missing {relative(GOVERNANCE)}")
    proc, seconds = execute([sys.executable, str(GOVERNANCE), "--self-test"], timeout=120)
    output = proc.stdout + proc.stderr
    if proc.returncode != 0:
        return check_result(
            "governance-self-test",
            "Claim-audit arithmetic negative controls",
            "core",
            FAIL,
            f"reanalyze_claim.py --self-test exited {proc.returncode}",
            seconds,
            output,
        )
    ran = RAN_RE.search(output)
    executed = int(ran.group(1)) if ran else None
    skipped = re.search(r"skipped=(\d+)", output)
    skipped_count = int(skipped.group(1)) if skipped else 0
    if skipped_count:
        return check_result(
            "governance-self-test",
            "Claim-audit arithmetic negative controls",
            "core",
            FAIL,
            f"self-test skipped {skipped_count} case(s); negative controls must all execute",
            seconds,
            output,
        )
    if executed is None or executed < 3:
        return check_result(
            "governance-self-test",
            "Claim-audit arithmetic negative controls",
            "core",
            FAIL,
            f"self-test executed {executed if executed is not None else 'no reported'} tests; "
            "3 negative controls are recorded",
            seconds,
            output,
        )
    return check_result(
        "governance-self-test",
        "Claim-audit arithmetic negative controls",
        "core",
        PASS,
        f"{executed} unit tests executed and passed (3 negative controls: bad, missing, ratio); 0 skipped",
        seconds,
        output,
        {"collected": executed, "passed": executed, "skipped": 0},
    )


@dataclass(frozen=True)
class SuitePolicy:
    """What a suite must do to count as passed, and which skips are permitted."""

    start: Path
    pattern: str
    min_collected: int
    min_passed: int
    title: str
    tier: str
    authorized_skips: dict[str, str] = field(default_factory=dict)


SUITE_POLICIES: dict[str, SuitePolicy] = {
    "strict-integrity": SuitePolicy(
        ROOT / "tests",
        "test_strict_evidence_integrity.py",
        26,
        26,
        "Strict evidence-integrity negative controls",
        "core",
    ),
    "edit-impact-audit": SuitePolicy(
        EDIT_IMPACT, "test_*.py", 68, 68, "Phase 0.2A audit and opportunity suites", "core"
    ),
    "round-32-tests": SuitePolicy(
        ROOT / "experiments" / "round-32",
        "test_*.py",
        9,
        9,
        "R31/R32 versioned-store and receipt regressions",
        "committed-input",
    ),
    "joint-evidence-tests": SuitePolicy(
        ROOT / "experiments" / "joint-evidence",
        "test_*.py",
        72,
        72,
        "R156 harness and correction regressions",
        "committed-input",
    ),
    "integrated-native": SuitePolicy(
        ROOT / "tests" / "integrated",
        "test_*.py",
        177,
        176,
        "Native FTS5 retrieval contracts (tests/integrated)",
        "native",
        authorized_skips={
            "test_external_corpus.ExternalCorpusTests."
            "test_bips_clone_has_distinct_histories_and_exact_token_identity": (
                "requires the pinned BIPs Git clone under .scratch-pinned/bips "
                "(external data; acquisition is out of scope for this entry point)"
            )
        },
    ),
}


def run_unittest(check_id: str, extra_env: dict[str, str] | None = None) -> dict:
    """Run one suite and enforce its policy on collected/executed/passing counts."""
    policy = SUITE_POLICIES[check_id]
    if not policy.start.is_dir():
        raise PrerequisiteError(f"missing directory {relative(policy.start)}")
    if not SUITE_RUNNER.is_file():
        raise PrerequisiteError(f"missing suite accounting helper {relative(SUITE_RUNNER)}")
    with tempfile.TemporaryDirectory(prefix="cdg-suite-") as temporary:
        report_path = Path(temporary) / "suite.json"
        proc, seconds = execute(
            [
                sys.executable,
                str(SUITE_RUNNER),
                "--start-directory",
                str(policy.start),
                "--pattern",
                policy.pattern,
                "--json-out",
                str(report_path),
            ],
            extra_env=extra_env,
            timeout=900,
        )
        output = proc.stdout + proc.stderr
        if not report_path.is_file():
            return check_result(
                check_id,
                policy.title,
                policy.tier,
                FAIL,
                f"suite runner produced no accounting report (exit {proc.returncode})",
                seconds,
                output,
            )
        report = json.loads(report_path.read_text())

    collected = int(report["collected"])
    run = int(report["run"])
    passed = int(report["passed"])
    skipped = report["skipped"]
    expected_failures = report["expected_failures"]
    unexpected_successes = report["unexpected_successes"]
    failures = report["failures"]
    errors = report["errors"]
    executed = run - len(skipped)
    unauthorized = [entry for entry in skipped if entry["test"] not in policy.authorized_skips]
    authorized = [entry for entry in skipped if entry["test"] in policy.authorized_skips]

    counts = {
        "collected": collected,
        "run": run,
        "executed": executed,
        "passed": passed,
        "skipped": len(skipped),
        "authorized_skips": [dict(entry, reason=policy.authorized_skips[entry["test"]]) for entry in authorized],
        "unauthorized_skips": unauthorized,
        "expected_failures": expected_failures,
        "unexpected_successes": unexpected_successes,
        "failures": failures,
        "errors": errors,
        "minimum_collected": policy.min_collected,
        "minimum_passed": policy.min_passed,
    }
    summary = (
        f"{collected} collected, {run} run, {passed} passed, {len(skipped)} skipped "
        f"({len(authorized)} authorised, {len(unauthorized)} unauthorised), "
        f"{len(expected_failures)} expected failure(s), {len(errors)} error(s)"
    )

    def failed(detail: str) -> dict:
        return check_result(
            check_id, policy.title, policy.tier, FAIL, f"{detail} ({summary})", seconds, output, counts
        )

    if failures or errors or proc.returncode != 0:
        return failed(f"suite failed: {len(failures)} failure(s), {len(errors)} error(s)")
    if unauthorized:
        return failed(
            "unauthorised skip(s): "
            + ", ".join(f"{entry['test']} ({entry['reason']})" for entry in unauthorized)
        )
    if expected_failures:
        return failed(
            "expected-failure case(s) are known-broken and cannot count as passing: "
            + ", ".join(entry["test"] for entry in expected_failures)
        )
    if unexpected_successes:
        return failed(
            "unexpected success(es): " + ", ".join(entry["test"] for entry in unexpected_successes)
        )
    if collected < policy.min_collected:
        return failed(
            f"only {collected} tests collected; {policy.min_collected} are recorded, so discovery "
            "lost cases"
        )
    if passed < policy.min_passed:
        return failed(
            f"only {passed} tests passed; {policy.min_passed} are required to have executed"
        )
    detail = (
        f"{collected} collected, {passed} passed, 0 failed, {len(unauthorized)} unauthorised skips"
        + (
            "; permitted omission: "
            + "; ".join(
                f"{entry['test']} ({policy.authorized_skips[entry['test']]})" for entry in authorized
            )
            if authorized
            else ""
        )
    )
    return check_result(check_id, policy.title, policy.tier, PASS, detail, seconds, output, counts)


def check_joint_audit() -> dict:
    if not JOINT_AUDIT.is_file():
        raise PrerequisiteError(f"missing {relative(JOINT_AUDIT)}")
    require_modules("numpy", "scipy")
    with tempfile.TemporaryDirectory(prefix="cdg-repro-") as temporary:
        report = Path(temporary) / "audit.json"
        proc, seconds = execute([sys.executable, str(JOINT_AUDIT), "--json-out", str(report)], timeout=300)
        output = proc.stdout + proc.stderr
        if proc.returncode != 0 or not report.is_file():
            return check_result(
                "joint-evidence-audit",
                "R156 fail-closed recomputation from committed CSV",
                "core",
                FAIL,
                f"audit_results.py exited {proc.returncode}",
                seconds,
                output,
            )
        data = json.loads(report.read_text())
    if not data.get("ok") or data.get("total_checks_failed"):
        return check_result(
            "joint-evidence-audit",
            "R156 fail-closed recomputation from committed CSV",
            "core",
            FAIL,
            f"audit reported ok={data.get('ok')} failed={data.get('total_checks_failed')}",
            seconds,
            output,
        )
    families = data.get("synthetic_families", {})
    family_pct = {
        name: row["mean_headroom"] * 100.0
        for name, row in families.items()
        if isinstance(row, dict) and "mean_headroom" in row
    }
    detail = (
        f"{len(data.get('checks_passed', []))} audit groups passed, 0 failed; "
        f"recomputed overall mean headroom {data['recomputed_overall_mean_headroom']:.6f} "
        f"over {len(family_pct)} synthetic families and 2 pilot CSVs"
    )
    return check_result(
        "joint-evidence-audit",
        "R156 fail-closed recomputation from committed CSV",
        "core",
        PASS,
        detail,
        seconds,
        output,
        {
            "overall_mean_headroom": data.get("recomputed_overall_mean_headroom"),
            "family_mean_pct": family_pct,
        },
    )


def require_modules(*names: str) -> None:
    """Require each package to be installed at exactly the version the lock pins."""
    pins = load_lock_pins()
    problems = []
    for name in names:
        observed = installed_version(name)
        pinned = pins.get(name)
        if observed is None:
            problems.append(
                f"missing Python package {name}; install the pinned environment with "
                f"`./scripts/reproduce.sh` (or `{sys.executable} -m pip install -r "
                f"{relative(LOCKFILE)}`)"
            )
        elif pinned is None:
            problems.append(f"{name} is installed ({observed}) but is not pinned in {relative(LOCKFILE)}")
        elif observed != pinned:
            problems.append(
                f"{name} {observed} is installed but {relative(LOCKFILE)} pins {pinned}; this is an "
                "unsupported environment, not a reproduction"
            )
    if problems:
        raise PrerequisiteError("; ".join(problems))


def require_fts5() -> None:
    if not fts5_available():
        raise PrerequisiteError(
            "this Python's sqlite3 module has no FTS5 support; install a Python built against "
            "SQLite with FTS5 enabled (the checks cannot run without it)"
        )


def check_round32() -> dict:
    """Re-execute R32 from its five SHA-256-pinned committed inputs."""
    require_modules("zstandard")
    require_fts5()
    if not ROUND32_RESULTS.is_file():
        raise PrerequisiteError(f"missing {relative(ROUND32_RESULTS)}")
    committed = json.loads(ROUND32_RESULTS.read_text())

    for index, path in enumerate(ROUND32_INPUTS, start=1):
        if not path.is_file():
            raise PrerequisiteError(
                f"missing R32 input {relative(path)}; results.json records report_{index:02d}.md "
                f"with sha256 {committed['source_hashes'][f'report_{index:02d}.md']}"
            )
        digest = sha256(path)
        recorded = committed["source_hashes"][f"report_{index:02d}.md"]
        if digest != recorded:
            return check_result(
                "round-32-benchmark",
                "R32 numerical benchmark from five pinned inputs",
                "committed-input",
                FAIL,
                f"{relative(path)} has sha256 {digest}, results.json records {recorded}",
                0.0,
                "",
            )

    with tempfile.TemporaryDirectory(prefix="cdg-repro-") as temporary:
        output_path = Path(temporary) / "round-32.json"
        benchmark = ROOT / "experiments" / "round-32" / "benchmark.py"
        proc, seconds = execute(
            [sys.executable, str(benchmark), "--files", *[str(p) for p in ROUND32_INPUTS],
             "--out", str(output_path)],
            timeout=900,
        )
        if proc.returncode != 0 or not output_path.is_file():
            return check_result(
                "round-32-benchmark",
                "R32 numerical benchmark from five pinned inputs",
                "committed-input",
                FAIL,
                f"benchmark exited {proc.returncode}",
                seconds,
                proc.stdout + proc.stderr,
            )
        fresh = json.loads(output_path.read_text())

    mismatches: list[str] = []
    steps_compared = 0
    for expected, observed in zip(committed["runs"], fresh["runs"]):
        for field in ("mode", "frame_size", "source_count", "initial_source_bytes", "updates"):
            if expected[field] != observed[field]:
                mismatches.append(f"{expected['mode']}:{field} {expected[field]} != {observed[field]}")
        if len(expected["history"]) != len(observed["history"]):
            mismatches.append(
                f"{expected['mode']}: history length {len(expected['history'])} != {len(observed['history'])}"
            )
            continue
        for left, right in zip(expected["history"], observed["history"]):
            steps_compared += 1
            for field in ("step", "changed"):
                if left[field] != right[field]:
                    mismatches.append(f"{expected['mode']}:step {left['step']}:{field}")
            for arm in ("full", "cas"):
                for field in ("stored_bytes", "written_bytes"):
                    if left[arm][field] != right[arm][field]:
                        mismatches.append(
                            f"{expected['mode']}:step {left['step']}:{arm}.{field} "
                            f"{left[arm][field]} != {right[arm][field]}"
                        )
    if len(committed["runs"]) != len(fresh["runs"]):
        mismatches.append("run count differs")

    if mismatches:
        return check_result(
            "round-32-benchmark",
            "R32 numerical benchmark from five pinned inputs",
            "committed-input",
            FAIL,
            "; ".join(mismatches[:6]) + (" ..." if len(mismatches) > 6 else ""),
            seconds,
            "",
        )

    final = {run["mode"]: run for run in committed["runs"]}["replace"]
    last = final["history"][-1]
    full_bytes = last["full"]["stored_bytes"]
    cas_bytes = last["cas"]["stored_bytes"]
    reduction = (cas_bytes - full_bytes) / full_bytes * 100.0
    detail = (
        f"{steps_compared} step records byte-identical to results.json "
        f"(stored/written bytes, both arms, both modes); replace run: full rebuild "
        f"{full_bytes:,} B vs CAS {cas_bytes:,} B ({reduction:.2f}%)"
    )
    return check_result(
        "round-32-benchmark",
        "R32 numerical benchmark from five pinned inputs",
        "committed-input",
        PASS,
        detail,
        seconds,
        "",
        {
            "full_rebuild_bytes": full_bytes,
            "cas_bytes": cas_bytes,
            "reduction_pct": reduction,
            "steps_compared": steps_compared,
        },
    )


_DEFAULT_PROVENANCE = object()


def round30_provenance() -> dict[str, str] | None:
    """Return the five input digests R30 recorded, if it recorded any.

    Only a real digest list counts as provenance.  R30 currently records input
    *sizes* and nothing that identifies the bytes, so this returns ``None``.
    """
    if not ROUND30_RESULTS.is_file():
        return None
    document = json.loads(ROUND30_RESULTS.read_text())
    containers = [document]
    if isinstance(document.get("512"), dict):
        containers.append(document["512"])
    for container in containers:
        for key in ("source_hashes", "input_hashes", "input_sha256"):
            recorded = container.get(key)
            if isinstance(recorded, dict) and len(recorded) == 5:
                if all(isinstance(value, str) and SHA256_RE.match(value) for value in recorded.values()):
                    return dict(recorded)
            if isinstance(recorded, list) and len(recorded) == 5:
                if all(isinstance(value, str) and SHA256_RE.match(value) for value in recorded):
                    return {f"input_{index + 1}": value for index, value in enumerate(recorded)}
    return None


def probe_round30(
    candidates: list[Path] | None = None,
    provenance: dict[str, str] | None | object = _DEFAULT_PROVENANCE,
) -> dict:
    """Report whether R30's recorded inputs can be *authenticated* in this checkout.

    Size equality is never accepted as identity: five unrelated files of the
    right total size would satisfy it.  A positive result requires a recorded
    digest list and candidate files whose digests are exactly that list.
    """
    if not ROUND30_RESULTS.is_file():
        raise PrerequisiteError(f"missing {relative(ROUND30_RESULTS)}")
    recorded = json.loads(ROUND30_RESULTS.read_text())["512"]["input_bytes"]
    recorded_provenance = round30_provenance() if provenance is _DEFAULT_PROVENANCE else provenance
    paths = candidates
    if paths is None and recorded_provenance:
        paths = [ROUND30_INPUT_DIR / name for name in recorded_provenance]
    paths = list(paths or [])
    present = [path for path in paths if path.is_file()]
    size_total = sum(path.stat().st_size for path in present)

    if recorded_provenance is None:
        detail = (
            f"R30 records {recorded:,} input bytes from five Round 29 research reports and no "
            "digest list, so no file in this checkout can be authenticated as those bytes. "
            "Byte-count equality is not identity -- five unrelated files of the same total size "
            "would satisfy it -- so the recorded 291,755 -> 197,547 B comparison remains "
            "unidentified and cannot be rebuilt"
        )
        if present:
            detail += f" ({len(present)} candidate file(s) totalling {size_total:,} B were considered and rejected)"
        status = MISSING_ARTIFACT
    elif len(present) != 5:
        detail = (
            f"R30 recorded digests for five inputs, but {len(present)} of 5 candidate file(s) "
            f"exist ({', '.join(relative(path) for path in paths) or 'no candidates'}); "
            "the inputs are not available"
        )
        status = MISSING_ARTIFACT
    else:
        expected = set(recorded_provenance.values())
        observed = {sha256(path) for path in present}
        if observed == expected:
            status = PASS
            detail = (
                f"all five R30 inputs match the digests recorded in "
                f"{relative(ROUND30_RESULTS)} ({size_total:,} B); re-run "
                "experiments/round-30/contentless_bench.py to confirm the footprint"
            )
        else:
            status = MISSING_ARTIFACT
            detail = (
                "the five candidate files do not match the input digests recorded by R30; "
                f"{len(observed & expected)} of 5 digests agree"
            )
    return check_result(
        "round-30-inputs",
        "R30 source-store footprint inputs",
        "record",
        status,
        detail,
        0.0,
        "",
        {"recorded_input_bytes": recorded, "provenance_found": recorded_provenance is not None},
    )


def check_native(allow_missing: bool, extension_path: Path | None = None) -> dict:
    """Build the native FTS5 extension, load it, then run tests/integrated."""
    compiler = shutil.which("gcc") or shutil.which("cc")
    header = find_sqlite_header()
    problems = []
    if header is None:
        problems.append(
            "sqlite3ext.h not found: install the SQLite development headers "
            "(`sudo apt-get install libsqlite3-dev` on Debian/Ubuntu), build the pinned "
            "amalgamation (docs/reproduction.md §3) or set "
            "SQLITE3EXT_INCLUDE=<directory containing sqlite3ext.h>"
        )
    if compiler is None:
        problems.append("no C compiler found: install gcc (the extension is compiled from benchmarks/integrated/phrasecount.c)")
    if problems:
        message = "; ".join(problems)
        if allow_missing:
            return check_result(
                "integrated-native",
                "Native FTS5 retrieval contracts (tests/integrated)",
                "native",
                SKIPPED_ALLOWED,
                f"--allow-missing-native: {message}",
                0.0,
            )
        raise PrerequisiteError(message)

    with tempfile.TemporaryDirectory(prefix="cdg-native-") as temporary:
        output = extension_path or (Path(temporary) / "phrasecount.so")
        build_script = ROOT / "scripts" / "build_fts_extension.sh"
        if not build_script.is_file():
            raise PrerequisiteError(f"missing extension build script {relative(build_script)}")
        build, seconds = execute(
            ["bash", str(build_script), str(output)],
            extra_env={"SQLITE3EXT_INCLUDE": str(header.parent)},
            timeout=300,
        )
        if build.returncode != 0 or not output.is_file():
            return check_result(
                "integrated-native",
                "Native FTS5 retrieval contracts (tests/integrated)",
                "native",
                FAIL,
                f"the native extension failed to build (exit {build.returncode}); "
                "the native tier cannot be skipped silently",
                seconds,
                build.stdout + build.stderr,
            )
        try:
            connection = sqlite3.connect(":memory:")
            try:
                connection.enable_load_extension(True)
                connection.load_extension(str(output))
                connection.execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
                connection.execute("INSERT INTO probe VALUES ('a a a a a')")
                loaded = connection.execute(
                    "SELECT phrase_count(probe) FROM probe WHERE probe MATCH ?", ('"a a"',)
                ).fetchone()
            finally:
                connection.close()
        except sqlite3.Error as error:
            return check_result(
                "integrated-native",
                "Native FTS5 retrieval contracts (tests/integrated)",
                "native",
                FAIL,
                f"the extension built but did not load: {error}",
                seconds,
                "",
            )
        if loaded != (4,):
            return check_result(
                "integrated-native",
                "Native FTS5 retrieval contracts (tests/integrated)",
                "native",
                FAIL,
                f"load probe returned {loaded!r}; expected (4,) for a repeated bigram",
                seconds,
                "",
            )
        report = run_unittest(
            "integrated-native",
            extra_env={
                "SQLITE3EXT_INCLUDE": str(header.parent),
                "CDG_FTS_EXTENSION": str(output),
                "CDG_REQUIRE_NATIVE": "1",
            },
        )
        report["seconds"] = round(report["seconds"] + seconds, 2)
        report["artifacts"].update(
            {
                "extension_built": True,
                "extension_sha256": sha256(output),
                "extension_bytes": output.stat().st_size,
                "extension_header": str(header),
                "compiler": compiler,
                "load_probe": "phrase_count('a a' over 'a a a a a') = 4",
                "build_and_load_confirmed": True,
            }
        )
        if loaded == (4,) and report["status"] == PASS:
            report["detail"] += "; extension built, loaded and count probe = 4"
        return report


# --------------------------------------------------------------------------
# figure registry
# --------------------------------------------------------------------------

A = "assertions"
FIGURES: list[dict] = [
    {
        "id": "C1",
        "claim": "R151 complete archive, AP 74,364: bounded_anchor + per-revision index vs quotient index",
        "recorded": "220,334,630 -> 157,256,231 B (-28.63%)",
        "where": "research/validation/integrated-archive/claim-ledger.md#c1",
        "checks": ["r151_reported_28_63", "r151_total_pct"],
        "assertions": [
            {"label": "arm A total bytes", "path": "reconstruction.r151.74364.arms.A_revision_bounded_anchor.total_bytes", "expected": 220334630},
            {"label": "arm D total bytes", "path": "reconstruction.r151.74364.arms.D_quotient_marginal.total_bytes", "expected": 157256231},
            {"label": "D vs A percentage", "path": "reconstruction.r151.74364.factorial.total_effect_pct_of_A", "expected": -28.6284, "tol": 0.001},
        ],
    },
    {
        "id": "C1-attr",
        "claim": "R151 attribution: index factor 99.35%, source factor 0.65%, interaction 0 B",
        "recorded": "-62,668,800 B / -409,599 B / 0 B",
        "where": "research/validation/integrated-archive/claim-ledger.md#c1",
        "checks": ["r151_additivity", "r151_quotient_identical"],
        "assertions": [
            {"label": "index main-effect bytes", "path": "reconstruction.r151.74364.factorial.quotient_main_effect_bytes", "expected": -62668800},
            {"label": "source main-effect bytes", "path": "reconstruction.r151.74364.factorial.source_policy_main_effect_bytes", "expected": -409599},
            {"label": "interaction bytes", "path": "reconstruction.r151.74364.factorial.interaction_bytes", "expected": 0},
            {"label": "index share of effect %", "path": "reconstruction.r151.74364.factorial.quotient_share_of_total_effect_pct", "expected": 99.35, "tol": 0.01},
            {"label": "source share of effect %", "path": "reconstruction.r151.74364.factorial.source_policy_share_of_total_effect_pct", "expected": 0.65, "tol": 0.01},
        ],
    },
    {
        "id": "C2",
        "claim": "R151 marginal anchor selection; payload unchanged by the index factor",
        "recorded": "payload 52,029,958 -> 51,804,679 B; frames 45,715 -> 41,535",
        "where": "research/validation/integrated-archive/claim-ledger.md#c2",
        "checks": ["r151_payload_preserved"],
        "assertions": [
            {"label": "arm A payload bytes", "path": "reconstruction.r151.74364.arms.A_revision_bounded_anchor.payload_bytes", "expected": 52029958},
            {"label": "arm B payload bytes", "path": "reconstruction.r151.74364.arms.B_revision_marginal.payload_bytes", "expected": 51804679},
            {"label": "arm A unique frames", "path": "reconstruction.r151.74364.arms.A_revision_bounded_anchor.unique_frames", "expected": 45715},
            {"label": "arm B unique frames", "path": "reconstruction.r151.74364.arms.B_revision_marginal.unique_frames", "expected": 41535},
            {"label": "arm A mean decode", "path": "reconstruction.r151.74364.decode.A.0", "expected": 1.642834, "tol": 1e-06},
            {"label": "arm B mean decode", "path": "reconstruction.r151.74364.decode.B.0", "expected": 1.337043, "tol": 1e-06},
        ],
    },
    {
        "id": "C3",
        "claim": "R148 bounded-anchor source payload vs compressed snapshots (AP 74,364)",
        "recorded": "77,308,655 -> 52,029,958 B (-32.6984%)",
        "where": "research/validation/integrated-archive/claim-ledger.md#c3",
        "checks": ["r148_payload_reduction"],
        "assertions": [
            {"label": "snapshot payload bytes", "path": "reconstruction.source_compression.depth0_payload", "expected": 77308655},
            {"label": "bounded-anchor payload bytes", "path": "reconstruction.source_compression.bounded_anchor_payload", "expected": 52029958},
            {"label": "payload reduction %", "path": "reconstruction.source_compression.payload_reduction_pct", "expected": -32.6984, "tol": 0.001},
        ],
    },
    {
        "id": "C4",
        "claim": "R31/R32 byte-span receipts: exact reconstruction, corrupted-frame rejection, generation refusal",
        "recorded": "9 regression tests; 0 reconstruction mismatches",
        "where": "experiments/round-32/test_incremental.py",
        "suites": ["round-32-tests"],
        "assertions": [
            {"label": "regression tests collected", "path": "checks.round-32-tests.artifacts.collected", "expected": 9},
            {"label": "regression tests passed", "path": "checks.round-32-tests.artifacts.passed", "expected": 9},
            {"label": "byte-exact step records re-executed", "path": "checks.round-32-benchmark.artifacts.steps_compared", "expected": 22},
        ],
    },
    {
        "id": "C5",
        "claim": "R153/R151 latency: quotient median, p95, batch and ingestion",
        "recorded": "+2.2959% median, -7.6928% p95, -3.7929% batch, -17.10% ingestion",
        "where": "research/validation/integrated-archive/claim-ledger.md#c5",
        "checks": [
            "r153_legacy",
            "r153_fast",
            "r153_quotient",
            "r153_quotient_slower",
            "r151_ingestion_bounded",
            "r151_ingestion_marginal",
        ],
        "assertions": [
            {"label": "quotient vs fast median %", "path": "reconstruction.r153_latency.reconciliation.fast_revision_vs_quotient_pct", "expected": 2.2959, "tol": 1e-04},
            {"label": "quotient vs revision p95 %", "path": "reconstruction.r153_latency.reconciliation.p95_quotient_vs_revision_pct", "expected": -7.6928, "tol": 1e-04},
            {"label": "quotient vs revision batch %", "path": "reconstruction.r153_latency.reconciliation.batch_quotient_vs_revision_pct", "expected": -3.7929, "tol": 1e-04},
            {"label": "ingestion change, bounded %", "path": "reconstruction.r153_latency.ingestion.quotient_vs_revision_under_bounded_pct", "expected": -17.10, "tol": 0.01},
            {"label": "ingestion change, marginal %", "path": "reconstruction.r153_latency.ingestion.quotient_vs_revision_under_marginal_pct", "expected": -17.10, "tol": 0.01},
            {"label": "legacy median (ms)", "path": "reconstruction.r153_latency.reconciliation.r153_legacy_median_us", "expected": 21.7108, "tol": 0.001, "scale": 0.001},
            {"label": "fast revision median (ms)", "path": "reconstruction.r153_latency.reconciliation.r153_fast_revision_median_us", "expected": 1.102988, "tol": 1e-06, "scale": 0.001},
        ],
    },
    {
        "id": "C6",
        "claim": "R129 complete archive vs compressed snapshots, CPython / BIPs",
        "recorded": "-43.16% / -37.02%",
        "where": "research/validation/integrated-archive/claim-ledger.md#c6",
        "checks": ["r129_cpython_snapshot", "r129_bips_snapshot"],
        "assertions": [
            {"label": "CPython vs snapshot %", "path": "reconstruction.git_rounds.cpython.snapshot_comparison.delta_pct", "expected": -43.16, "tol": 0.01},
            {"label": "BIPs vs snapshot %", "path": "reconstruction.git_rounds.bips.snapshot_comparison.delta_pct", "expected": -37.02, "tol": 0.01},
        ],
    },
    {
        "id": "C7",
        "claim": "R130 matched controls on both authentic histories",
        "recorded": "-1.32/-1.44 (anchor8), +1.11/+1.48 (prev8), -24.29/-19.57 (prev_budget)",
        "where": "research/validation/integrated-archive/claim-ledger.md#c7",
        "checks": [
            "r130_cpython_anchor8",
            "r130_bips_anchor8",
            "r130_cpython_prev8",
            "r130_bips_prev8",
            "r130_cpython_prev_budget",
            "r130_bips_prev_budget",
        ],
        "assertions": [
            {"label": "CPython vs anchor8 %", "path": "reconstruction.git_rounds.cpython.comparisons.anchor8.delta_pct_vs_incumbent", "expected": -1.32, "tol": 0.02},
            {"label": "BIPs vs anchor8 %", "path": "reconstruction.git_rounds.bips.comparisons.anchor8.delta_pct_vs_incumbent", "expected": -1.44, "tol": 0.02},
            {"label": "CPython vs prev8 %", "path": "reconstruction.git_rounds.cpython.comparisons.prev8.delta_pct_vs_incumbent", "expected": 1.11, "tol": 0.02},
            {"label": "BIPs vs prev8 %", "path": "reconstruction.git_rounds.bips.comparisons.prev8.delta_pct_vs_incumbent", "expected": 1.48, "tol": 0.02},
            {"label": "CPython vs prev_budget %", "path": "reconstruction.git_rounds.cpython.comparisons.prev_budget.delta_pct_vs_incumbent", "expected": -24.29, "tol": 0.02},
            {"label": "BIPs vs prev_budget %", "path": "reconstruction.git_rounds.bips.comparisons.prev_budget.delta_pct_vs_incumbent", "expected": -19.57, "tol": 0.02},
        ],
    },
    {
        "id": "C8",
        "claim": "R152 quotient index, AP raw vs per-revision (index-only) and CLARK",
        "recorded": "-45.1113% AP; +1.4970% CLARK; 41,282 distinct content rows",
        "where": "research/validation/integrated-archive/claim-ledger.md#c8",
        "checks": ["r152_ap_raw_reduction", "r152_ap_rows"],
        "assertions": [
            {"label": "AP raw vs revision index %", "path": "reconstruction.r152_compressed_index.r152_ap_74364.reduction_pct.raw_vs_revision", "expected": -45.1113, "tol": 1e-04},
            {"label": "AP distinct content rows", "path": "reconstruction.r152_compressed_index.r152_ap_74364.index_rows.raw", "expected": 41282},
            {"label": "CLARK raw vs revision index %", "path": "reconstruction.r152_compressed_index.r152_clark_1161.reduction_pct.raw_vs_revision", "expected": 1.4970, "tol": 1e-04},
        ],
    },
    {
        "id": "C9",
        "claim": "R155 halo64 fragment/posting compaction on AP 74,364",
        "recorded": "-4.89% index bytes, 2.20x median / 4.44x p95 query time",
        "where": "research/validation/integrated-archive/claim-ledger.md#c9",
        "checks": ["r155_halo64_delta"],
        "assertions": [
            {"label": "halo64 vs raw index %", "path": "reconstruction.fragment_rounds.r155_ap_74364.arms.halo64.delta_pct_vs_raw", "expected": -4.89, "tol": 0.01},
            {"label": "halo64 query median ratio", "path": "derived.c9_query_median_ratio", "expected": 2.20, "tol": 0.01},
            {"label": "halo64 query p95 ratio", "path": "derived.c9_query_p95_ratio", "expected": 4.44, "tol": 0.01},
        ],
    },
    {
        "id": "C10",
        "claim": "R142 Git-sourced archive vs same-round coalesced archive",
        "recorded": "214,888,975 B, -0.1399%, max decode 32.589655",
        "where": "research/validation/integrated-archive/claim-ledger.md#c10",
        "checks": ["r142_components", "r142_vs_cdg", "r142_decode"],
        "assertions": [
            {"label": "component sum bytes", "path": "reconstruction.r142_git_archive.component_sum", "expected": 214888975},
            {"label": "vs coalesced archive %", "path": "reconstruction.r142_git_archive.git_vs_cdg_pct", "expected": -0.1399, "tol": 1e-04},
            {"label": "maximum decode ratio", "path": "reconstruction.r142_git_archive.git_max_decode", "expected": 32.589655, "tol": 1e-05},
        ],
    },
    {
        "id": "C12",
        "claim": "Manifest redundancy of the authentic cohorts",
        "recorded": "CPython 1.2900% bytes / 1.1268% revisions; BIPs 0.1638% / 0.2532%; AP 44.4866%",
        "where": "research/validation/integrated-archive/claim-ledger.md#c12",
        "checks": [
            "manifest_cpython_share",
            "manifest_bips_share",
            "manifest_cpython_revshare",
            "manifest_ap_revshare",
            "manifest_cpython_dup",
            "manifest_bips_dup",
            "manifest_sha_agree",
        ],
        "assertions": [
            {"label": "CPython repeated byte share %", "path": "reconstruction.manifest_redundancy.cpython.repeated_byte_share_pct", "expected": 1.2900, "tol": 0.001},
            {"label": "CPython duplicate revision share %", "path": "reconstruction.manifest_redundancy.cpython.duplicate_revision_share_pct", "expected": 1.1268, "tol": 0.001},
            {"label": "BIPs repeated byte share %", "path": "reconstruction.manifest_redundancy.bips.repeated_byte_share_pct", "expected": 0.1638, "tol": 0.001},
            {"label": "BIPs duplicate revision share %", "path": "reconstruction.manifest_redundancy.bips.duplicate_revision_share_pct", "expected": 0.2532, "tol": 0.001},
            {"label": "AP duplicate revision share %", "path": "reconstruction.manifest_redundancy.ap_74364.duplicate_revision_share_pct", "expected": 44.4866, "tol": 0.001},
        ],
    },
    {
        "id": "X1",
        "claim": "Cross-build accounting identity and unallocated overhead",
        "recorded": "R152 index 79,261,696 + 26,189,856 unallocated + payload = R151 total; 184,320 B policy gap",
        "where": "research/validation/integrated-archive/claim-ledger.md",
        "checks": ["cross_build_identity", "unallocated_overhead", "policy_overhead_diff"],
        "assertions": [
            {"label": "R152 raw index bytes", "path": "reconstruction.cross_build_accounting.identity_terms.0", "expected": 79261696},
            {"label": "unallocated overhead bytes", "path": "reconstruction.cross_build_accounting.identity_terms.1", "expected": 26189856},
            {"label": "identity sum bytes", "path": "reconstruction.cross_build_accounting.identity_sum", "expected": 157256231},
            {"label": "identity target bytes", "path": "reconstruction.cross_build_accounting.identity_target", "expected": 157256231},
            {"label": "policy overhead gap bytes", "path": "reconstruction.cross_build_accounting.policy_overhead_difference", "expected": 184320},
        ],
    },
    {
        "id": "X2",
        "claim": "Cross-round identities (R151 A = R148; payload = R149; rows = R152; frozen manifests)",
        "recorded": "6 identities",
        "where": "research/validation/integrated-archive/independent-reconstruction.json",
        "checks": [
            "x_r151_r148",
            "x_r151_r149",
            "x_r151_r152_rows",
            "x_index_identity",
            "x_manifest",
            "x_r129_r130",
        ],
        "assertions": [
            {"label": "R151 A = R148 archive", "path": "reconstruction.cross_round.r151_vs_r148_archive.equal", "expected": True},
            {"label": "R151 payload = R149 payload", "path": "reconstruction.cross_round.r151_vs_r149_payload.equal", "expected": True},
            {"label": "R151 rows = R152 rows", "path": "reconstruction.cross_round.r151_vs_r152_rows.equal", "expected": True},
            {"label": "R152/R154/R155 index identical", "path": "reconstruction.cross_round.r152_vs_r154_vs_r155.all_equal", "expected": True},
            {"label": "R151-R155 manifest identical", "path": "reconstruction.cross_round.manifest_identity.all_equal", "expected": True},
            {"label": "R129/R130 CPython manifest frozen", "path": "reconstruction.cross_round.r129_r130_manifests.cpython.equal", "expected": True},
            {"label": "R129/R130 BIPs manifest frozen", "path": "reconstruction.cross_round.r129_r130_manifests.bips.equal", "expected": True},
        ],
    },
    {
        "id": "X3",
        "claim": "Unmeasured snapshot+quotient counterfactual, transferred-effect estimate",
        "recorded": "182,743,823 B (-17.10% vs arm A)",
        "where": "research/validation/integrated-archive/claim-ledger.md",
        "checks": ["missing_control_transfer"],
        "assertions": [
            {"label": "transferred-effect estimate bytes", "path": "reconstruction.missing_control.estimate_effect_transfer.value", "expected": 182743823},
            {"label": "estimate vs arm A %", "path": "reconstruction.missing_control.estimate_effect_transfer.relative_to_arm_a_pct", "expected": -17.10, "tol": 0.05},
        ],
    },
    {
        "id": "P0.2A",
        "claim": "Phase 0.2A pooled family headrooms from committed measurements",
        "recorded": "240 rows, 30,720 checks, S1 4.9993%, S4 66.5821%",
        "where": "experiments/edit-impact-audit/results.json",
        "checks": ["phase02_rows", "phase02_queries", "phase02_s1", "phase02_s4"],
        "suites": ["edit-impact-audit"],
        "assertions": [
            {"label": "measurement rows", "path": "reconstruction.phase_0_2a_corroboration.rows", "expected": 240},
            {"label": "query checks", "path": "reconstruction.phase_0_2a_corroboration.query_checks", "expected": 30720},
            {"label": "S1 pooled effect %", "path": "reconstruction.phase_0_2a_corroboration.families.S1_append_only.pooled_e", "expected": 4.9993, "tol": 0.001},
            {"label": "S4 pooled factor %", "path": "reconstruction.phase_0_2a_corroboration.families.S4_rewrite.pooled_f", "expected": 66.5821, "tol": 0.001},
        ],
    },
    {
        "id": "R32",
        "claim": "Round 32 incremental historical storage (5 reports, 11 versions)",
        "recorded": "1,174,447 B CAS vs 4,602,314 B full rebuild (74.5% less)",
        "where": "research/rounds/round-32/report.md",
        "suites": ["round-32-benchmark"],
        "assertions": [
            {"label": "full rebuild bytes", "path": "checks.round-32-benchmark.artifacts.full_rebuild_bytes", "expected": 4602314},
            {"label": "CAS bytes", "path": "checks.round-32-benchmark.artifacts.cas_bytes", "expected": 1174447},
            {"label": "reduction %", "path": "checks.round-32-benchmark.artifacts.reduction_pct", "expected": -74.48, "tol": 0.01},
        ],
    },
    {
        "id": "R30",
        "claim": "Round 30 contentless source index at 512-byte frames",
        "recorded": "291,755 -> 197,547 B (-32.3%), 18 queries",
        "where": "research/rounds/round-30/report.md",
        "probe": "round-30-inputs",
        "partial": [
            "the recorded byte totals are not asserted: no input in this checkout can be "
            "authenticated as the five Round 29 reports R30 measured",
        ],
    },
    {
        "id": "R156",
        "claim": "Phase 0.1 joint-layout oracle: synthetic headroom and corpus pilots",
        "recorded": "mean 12.44%; families 28.48/9.80/10.62/10.92/2.37%; QASPER/HotpotQA pilots",
        "where": "experiments/joint-evidence/results.json",
        "suites": ["joint-evidence-audit"],
        "assertions": [
            {"label": "overall mean headroom %", "path": "checks.joint-evidence-audit.artifacts.overall_mean_headroom", "expected": 12.4375, "tol": 0.001, "scale": 100.0},
            {"label": "uniform family mean %", "path": "checks.joint-evidence-audit.artifacts.family_mean_pct.uniform", "expected": 28.48, "tol": 0.01},
            {"label": "clustered family mean %", "path": "checks.joint-evidence-audit.artifacts.family_mean_pct.clustered", "expected": 9.80, "tol": 0.01},
            {"label": "mixed family mean %", "path": "checks.joint-evidence-audit.artifacts.family_mean_pct.mixed", "expected": 10.62, "tol": 0.01},
            {"label": "redundant family mean %", "path": "checks.joint-evidence-audit.artifacts.family_mean_pct.redundant", "expected": 10.92, "tol": 0.01},
            {"label": "paper_like family mean %", "path": "checks.joint-evidence-audit.artifacts.family_mean_pct.paper_like", "expected": 2.37, "tol": 0.01},
        ],
    },
    {
        "id": "R156x",
        "claim": "Phase 0.1 harness unit and correction regressions",
        "recorded": "72 tests",
        "where": "experiments/joint-evidence/test_*.py",
        "suites": ["joint-evidence-tests"],
        "assertions": [
            {"label": "tests collected", "path": "checks.joint-evidence-tests.artifacts.collected", "expected": 72},
            {"label": "tests passed", "path": "checks.joint-evidence-tests.artifacts.passed", "expected": 72},
        ],
    },
    {
        "id": "NATIVE",
        "claim": "Native positional FTS5 contract, rank/count parity, receipts (tests/integrated)",
        "recorded": "177 tests when the native extension is built",
        "where": "tests/integrated/",
        "suites": ["integrated-native"],
        "assertions": [
            {"label": "tests collected", "path": "checks.integrated-native.artifacts.collected", "expected": 177},
            {
                "label": "every executed case passed",
                "path": "checks.integrated-native.artifacts.passed",
                "equals_path": "checks.integrated-native.artifacts.executed",
            },
            {"label": "unauthorised skips", "path": "checks.integrated-native.artifacts.unauthorized_skips", "expected": []},
            {"label": "extension built and loaded", "path": "checks.integrated-native.artifacts.build_and_load_confirmed", "expected": True},
        ],
        # No omission is hardcoded: the figure is PARTIALLY VERIFIED only if this
        # invocation actually skipped something the policy authorised.  With the
        # pinned BIPs clone present all 177 execute and it is REPRODUCED.
        "partial_rule": {
            "check": "integrated-native",
            "field": "authorized_skips",
            "explain": (
                "177 cases are collected; the authorised omission(s) below are data-dependent "
                "gaps, so the executed subset is verified and the omitted contract is not"
            ),
        },
    },
    {
        "id": "R25",
        "claim": "R25 multihop evidence discovery: 46/100 vs 33/100 at top 2; 84/100 vs 62/100 at top 5",
        "recorded": "100 curated HotpotQA-derived questions",
        "where": "research/rounds/round-25/report.md",
        "data": (
            "requires the 100-question HotpotQA-derived source from OpenSPG/KAG blob "
            "7dbdf068a437f0577043667ffee3a20f0a602154; bridge_probe.py requires --data and no "
            "dataset is committed. Acquisition is out of scope for this entry point."
        ),
    },
    {
        "id": "R54-R59",
        "claim": "Split-held-out HotpotQA retrieval, sentence budgets and mixture controls",
        "recorded": "R54 212 vs 168 at top 2; R59 187 vs 183, p=0.618",
        "where": "research/living-record-rounds-33-59.md",
        "data": "requires the SHA-locked official HotpotQA distractor dev corpus, downloaded transiently by the workflow and never committed.",
    },
    {
        "id": "R66-R79",
        "claim": "Reader, RAGTruth and NLI verification rounds",
        "recorded": "R68 22 vs 24 exact matches, p=0.50; R72 F1 0.365; R76 F1 0.4590",
        "where": "research/living-record-rounds-33-79.md",
        "data": "requires upstream datasets and pinned model weights (HotpotQA, RAGTruth, tinyroberta-squad2, nli-deberta, LettuceDetect); none are committed and model downloads are out of scope.",
    },
    {
        "id": "R107-R125",
        "claim": "Posting-list codec and temporal index rounds",
        "recorded": "R108 130,129 B vs 187,580 B (QASPER); R112 native FTS5 3,084,288 B vs BARM-R 4,915,200 B",
        "where": "research/living-record-rounds-19-32.md",
        "data": "requires the SHA-locked QASPER, SciFact and W3C Versions corpora plus the compiled native FTS5 extension; the result JSON is committed, the corpora are not.",
    },
    {
        "id": "ARCH",
        "claim": "Rebuilding any committed archive (R129/R130/R142/R147-R155) from its corpus",
        "recorded": "archive bytes, decode amplification, crash stages",
        "where": "docs/consolidation/engineering-capabilities.md",
        "data": (
            "requires the authentic source trees (AP, CLARK, CPython, BIPs Git histories), which "
            "reconstruct.py records as absent, and the compiled FTS5 extension. Only the arithmetic "
            "restatement from committed JSON is reproduced here."
        ),
    },
]

CANNOT_COVER = [
    "Any archive rebuild: no generated SQLite archive and no authentic corpus is committed, so byte totals are restated, not re-executed.",
    "External dataset rounds (HotpotQA, RAGTruth, QASPER, SciFact, W3C Versions): acquisition and downloads are out of scope.",
    "Model-inference rounds (R66-R79): pinned weights are not committed and no CPU/GPU inference is run here.",
    "Timing and device behaviour: committed JSON holds summaries and, for round 32, per-step byte counts; latency arrays and warm/cold device I/O are host-dependent and are not re-measured.",
    "Environment metadata from the original runs (CPU model, OS build, Git version): only the current environment is recorded.",
    "GitHub Actions artifacts referenced by round reports: not reachable from a checkout and not fetched.",
    "One native case (the BIPs external-corpus contract) needs a pinned Git clone that is external data; it is reported as a permitted omission, never as a pass.",
]


# --------------------------------------------------------------------------
# figure resolution
# --------------------------------------------------------------------------


def resolve_pointer(document, pointer: str):
    """Resolve ``a.b.0.c`` against nested dicts/lists; raise LookupError if absent."""
    current = document
    for segment in pointer.split("."):
        if isinstance(current, dict):
            if segment not in current:
                raise LookupError(f"{pointer}: no key {segment!r}")
            current = current[segment]
        elif isinstance(current, list):
            try:
                index = int(segment)
            except ValueError:
                raise LookupError(f"{pointer}: {segment!r} is not a list index") from None
            if not -len(current) <= index < len(current):
                raise LookupError(f"{pointer}: index {index} out of range")
            current = current[index]
        else:
            raise LookupError(f"{pointer}: {segment!r} descends into {type(current).__name__}")
    return current


def derive_metrics(reconstruction: dict) -> dict:
    derived: dict = {}
    try:
        arms = reconstruction["fragment_rounds"]["r155_ap_74364"]["arms"]
        halo, raw = arms["halo64"]["query"], arms["raw"]["query"]
        derived["c9_query_median_ratio"] = halo["median_us"] / raw["median_us"]
        derived["c9_query_p95_ratio"] = halo["p95_us"] / raw["p95_us"]
    except (KeyError, TypeError, ZeroDivisionError):
        pass
    return derived


def figure_context(reconstruction: dict | None, checks: dict[str, dict]) -> dict:
    return {
        "reconstruction": reconstruction or {},
        "checks": checks,
        "derived": derive_metrics(reconstruction or {}),
    }


def evaluate_assertions(figure: dict, context: dict) -> list[dict]:
    results = []
    for assertion in figure.get("assertions", []):
        entry = {
            "label": assertion["label"],
            "path": assertion["path"],
            "expected": assertion.get("expected"),
            "observed": None,
            "ok": False,
        }
        try:
            observed = resolve_pointer(context, assertion["path"])
        except LookupError as error:
            entry["problem"] = str(error)
            results.append(entry)
            continue
        entry["observed"] = observed
        # An ``equals_path`` assertion compares two values from this invocation
        # (for example passed == executed) instead of a recorded constant, so the
        # figure can state an accounting invariant that holds for both 176/177
        # with an authorised omission and 177/177 with none.
        if "equals_path" in assertion:
            try:
                counterpart = resolve_pointer(context, assertion["equals_path"])
            except LookupError as error:
                entry["problem"] = str(error)
                results.append(entry)
                continue
            entry["expected"] = counterpart
            entry["compared_with"] = assertion["equals_path"]
            entry["ok"] = type(observed) is type(counterpart) and observed == counterpart
            results.append(entry)
            continue
        expected = assertion.get("expected")
        scale = assertion.get("scale", 1)
        if isinstance(observed, (int, float)) and not isinstance(observed, bool) and scale != 1:
            observed = observed * scale
            entry["scaled_observed"] = observed
        tolerance = assertion.get("tol", 0)
        if isinstance(expected, bool):
            entry["ok"] = bool(observed) is expected
        elif isinstance(expected, (int, float)):
            entry["ok"] = (
                isinstance(observed, (int, float))
                and not isinstance(observed, bool)
                and abs(observed - expected) <= tolerance
            )
        else:
            entry["ok"] = observed == expected
        results.append(entry)
    return results


def _parent_status(figure: dict, check_id: str, checks: dict[str, dict], selected: set[str] | None) -> str:
    """Status of one check a figure depends on, with NOT RUN distinguished from broken."""
    check = checks.get(check_id)
    if check is None:
        if selected is not None and check_id not in selected:
            return NOT_RUN
        return FAIL
    return check["status"]


def partial_omissions(figure: dict, checks: dict) -> list[str]:
    """Omissions this invocation actually made, read from a check's accounting.

    A figure is PARTIALLY VERIFIED only when the suite really skipped something
    the policy authorised in this run.  Nothing is declared partial up front, so
    a host that supplies the external corpus (and therefore executes every case)
    reaches REPRODUCED rather than a stale hardcoded gap.
    """
    rule = figure.get("partial_rule")
    if not rule:
        return []
    entries = (
        checks.get(rule["check"], {})
        .get("artifacts", {})
        .get(rule.get("field", "authorized_skips"), [])
    )
    if not entries:
        return []
    notes = [rule["explain"]] if rule.get("explain") else []
    for entry in entries:
        if isinstance(entry, dict):
            reason = f" -- {entry['reason']}" if entry.get("reason") else ""
            notes.append(f"{entry.get('test', 'authorised omission')}{reason}")
        else:
            notes.append(str(entry))
    return notes


def resolve_figures(
    checks: dict[str, dict],
    *,
    reconstruction: dict | None = None,
    selected: set[str] | None = None,
) -> list[dict]:
    """Classify every figure.  Positive status requires a passing parent check."""
    context = figure_context(reconstruction, checks)
    rows = []
    for figure in FIGURES:
        row = {
            "id": figure["id"],
            "claim": figure["claim"],
            "recorded": figure["recorded"],
            "where": figure["where"],
            "status": REPRODUCED,
            "evidence": [],
            "assertions": [],
        }
        if "data" in figure:
            row["status"] = DATA_REQUIRED
            row["evidence"] = [figure["data"]]
            rows.append(row)
            continue

        if "probe" in figure:
            probe_id = figure["probe"]
            probe = checks.get(probe_id)
            if probe is None:
                row["status"] = NOT_RUN if (selected is not None and probe_id not in selected) else FAIL
                row["evidence"] = [
                    f"{probe_id}: not run in this invocation" if row["status"] == NOT_RUN
                    else f"{probe_id}: a required probe did not run"
                ]
            elif probe["status"] not in KNOWN_STATUSES:
                row["status"] = FAIL
                row["evidence"] = [f"{probe_id}: unrecognised check status {probe['status']!r}"]
            elif probe["status"] == PASS:
                row["status"] = REPRODUCED
                row["evidence"] = [f"probe:{probe_id}: {probe['detail']}"]
            elif probe["status"] == FAIL:
                row["status"] = FAIL
                row["evidence"] = [f"{probe_id}: {probe['detail']}"]
            elif probe["status"] == MISSING_ARTIFACT:
                row["status"] = MISSING_ARTIFACT
                row["evidence"] = [probe["detail"]]
            else:  # MISSING_PREREQ or SKIPPED_ALLOWED
                row["status"] = BLOCKED
                row["blocked_kind"] = "prereq" if probe["status"] == MISSING_PREREQ else "allowed"
                row["evidence"] = [f"{probe_id}: {probe['detail']}"]
            if figure.get("partial"):
                row["partial"] = list(figure["partial"])
                if row["status"] == REPRODUCED:
                    row["status"] = PARTIALLY_VERIFIED
            rows.append(row)
            continue

        parents: list[str] = list(figure.get("suites", []))
        if figure.get("checks") or any(
            assertion["path"].startswith("reconstruction.") for assertion in figure.get("assertions", [])
        ):
            parents.append("archive-arithmetic")
        # Assertions that read another check's artifacts depend on that check too,
        # so an unselected dependency is NOT RUN rather than silently unresolvable.
        for assertion in figure.get("assertions", []):
            if assertion["path"].startswith("checks."):
                parents.append(assertion["path"].split(".")[1])
        # De-duplicate while keeping order.
        parents = list(dict.fromkeys(parents))

        failing: list[str] = []
        blocked: list[str] = []
        blocked_downgrades: list[str] = []
        not_run: list[str] = []
        for parent_id in parents:
            status = _parent_status(figure, parent_id, checks, selected)
            if status == NOT_RUN:
                not_run.append(f"{parent_id}: not run in this invocation")
            elif status == FAIL:
                failing.append(f"{parent_id}: parent check failed")
            elif status in BLOCKING_STATUSES:
                (blocked if status == MISSING_PREREQ else blocked_downgrades).append(
                    f"{parent_id}: {checks[parent_id]['detail']}"
                )
            elif status not in KNOWN_STATUSES:
                failing.append(f"{parent_id}: unrecognised check status {status!r}")
            # PASS falls through.

        if failing:
            row["status"] = FAIL
            row["evidence"] = failing
            rows.append(row)
            continue
        if blocked:
            row["status"] = BLOCKED
            row["blocked_kind"] = "prereq"
            row["evidence"] = blocked
            rows.append(row)
            continue
        if blocked_downgrades:
            row["status"] = BLOCKED
            row["blocked_kind"] = "allowed"
            row["evidence"] = blocked_downgrades
            rows.append(row)
            continue
        if not_run:
            row["status"] = NOT_RUN
            row["evidence"] = not_run
            rows.append(row)
            continue

        asserted = checks.get("archive-arithmetic", {}).get("artifacts", {}).get("checks", {})
        for check_id in figure.get("checks", []):
            status = asserted.get(check_id)
            if status is None:
                failing.append(f"{check_id}: the parent check did not report this assertion")
            elif status not in KNOWN_STATUSES:
                failing.append(f"{check_id}: unrecognised assertion status {status!r}")
            elif status != PASS:
                failing.append(f"{check_id}: {status}")

        results = evaluate_assertions(figure, context)
        row["assertions"] = results
        for result in results:
            if not result["ok"]:
                observed = result.get("scaled_observed", result["observed"])
                failing.append(
                    f"{result['label']}: expected {result['expected']!r}, observed {observed!r}"
                    + (f" ({result['problem']})" if result.get("problem") else "")
                )

        if failing:
            row["status"] = FAIL
            row["evidence"] = failing
            rows.append(row)
            continue
        if not figure.get("checks") and not figure.get("suites") and not figure.get("assertions"):
            row["status"] = FAIL
            row["evidence"] = ["no evidence is declared for this figure"]
            rows.append(row)
            continue

        evidence = [
            f"assertion:{a['label']} = {a.get('scaled_observed', a['observed'])!r}" for a in results
        ]
        evidence += [f"check:{c}" for c in figure.get("checks", [])]
        evidence += [f"suite:{s}" for s in figure.get("suites", [])]
        row["evidence"] = evidence
        omissions = partial_omissions(figure, checks)
        declared = list(figure.get("partial") or [])
        if omissions or declared:
            row["status"] = PARTIALLY_VERIFIED
            row["partial"] = declared + omissions
        else:
            row["status"] = REPRODUCED
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def print_environment(environment: dict) -> None:
    print("Environment")
    print("-----------")
    rendered = {key: value for key, value in environment.items() if key != "dependency_contract"}
    width = max(len(key) for key in rendered)
    for key, value in rendered.items():
        text = ", ".join(str(item) for item in value) if isinstance(value, list) else value
        print(f"  {key.ljust(width)}  {text}")
    contract = environment.get("dependency_contract", {})
    print(
        f"  {'dependencies'.ljust(width)}  {contract.get('mode')} from "
        f"{contract.get('lockfile')}; hashes recorded={contract.get('hashes_recorded')}"
    )
    if environment.get("python_implementation") != "CPython":
        print("  WARNING: recorded runs used CPython; other implementations are not covered.")
    if not environment.get("sqlite_fts5"):
        print("  WARNING: this Python's sqlite3 has no FTS5; several checks will fail loudly.")
    mismatched = [
        f"{name} {row['installed']} != pinned {row['pinned']}"
        for name, row in contract.get("packages", {}).items()
        if not row["match"]
    ]
    for entry in mismatched:
        print(f"  WARNING: {entry}; checks that import it will refuse to run.")
    print()


def print_checks(checks: list[dict]) -> None:
    print("Checks")
    print("------")
    width = max(len(check["id"]) for check in checks)
    for check in checks:
        mark = {
            PASS: "PASS",
            FAIL: "FAIL",
            MISSING_PREREQ: "MISS-PREREQ",
            MISSING_ARTIFACT: "MISS-ARTIFACT",
            SKIPPED_ALLOWED: "ALLOWED-SKIP",
        }.get(check["status"], check["status"])
        print(f"  [{mark:^12}] {check['id'].ljust(width)}  {check['detail']}")
        if check["status"] in (FAIL, MISSING_PREREQ) and check.get("output_tail"):
            for line in check["output_tail"].splitlines()[-8:]:
                print(f"                | {line}")
    print()


def print_figures(rows: list[dict]) -> None:
    print("Recorded figures")
    print("----------------")
    if not rows:
        print("  (none declared in this invocation)")
        print()
        return
    width = max(len(row["id"]) for row in rows)
    status_width = max(len(row["status"]) for row in rows)
    for row in rows:
        print(f"  {row['status'].ljust(status_width)}  {row['id'].ljust(width)}  {row['recorded']}")
    print()
    for row in rows:
        if row["status"] != REPRODUCED:
            print(f"  {row['id']}: {row['claim']}")
            for note in row["evidence"][:4]:
                print(f"    - {note}")
            print()


def result_classification(
    *,
    exit_code: int,
    failed_checks: list[dict],
    missing_checks: list[dict],
    failed_figures: list[str],
    omitted: list[str],
    selected_required: int,
    total_required: int,
) -> str:
    # A nonzero exit code always means the run failed.  Figure failures are part
    # of that: a divergent displayed number fails the reproduction even when
    # every parent check passed, so exit code, printed result and JSON agree.
    if exit_code != 0 or failed_checks or missing_checks or failed_figures:
        return "failed"
    partial = selected_required < total_required
    omissions = bool(omitted)
    if partial and omissions:
        return "partial-with-omissions"
    if partial:
        return "partial"
    if omissions:
        return "permitted-omissions"
    return "complete"


def result_message(
    classification: str,
    *,
    exit_code: int,
    passed_checks: int,
    total_required: int,
    selected_required: int,
    omitted: list[str],
) -> str:
    omissions = ", ".join(omitted)
    if classification == "failed":
        return f"RESULT: reproduction reported problems (exit {exit_code})."
    if classification == "complete":
        return (
            f"RESULT: complete pass -- all {total_required} required checks passed in this "
            "invocation with no permitted omissions."
        )
    if classification == "partial":
        return (
            f"RESULT: partial execution -- {selected_required} of {total_required} required checks "
            "were selected with --only; figures that depend on the others are NOT RUN and are not "
            "evidence of a pass."
        )
    if classification == "partial-with-omissions":
        return (
            f"RESULT: partial execution with permitted omissions -- {selected_required} of "
            f"{total_required} required checks were selected and {omissions} was permitted to be "
            "skipped; neither the unselected checks nor the skipped contract were verified."
        )
    return (
        f"RESULT: pass with permitted omissions -- {passed_checks}/{total_required} required checks "
        f"passed; explicitly permitted but unverified: {omissions}. Those omissions are reported "
        "BLOCKED or PARTIALLY VERIFIED and are not evidence that the omitted contract holds."
    )


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def build_plan(allow_missing_native: bool) -> list[dict]:
    return [
        {"id": "archive-arithmetic", "title": "Integrated-archive arithmetic (47 checks)", "tier": "core", "action": check_archive_arithmetic},
        {"id": "governance-self-test", "title": "Claim-audit arithmetic negative controls", "tier": "core", "action": check_governance},
        {"id": "strict-integrity", "title": SUITE_POLICIES["strict-integrity"].title, "tier": "core", "action": lambda: run_unittest("strict-integrity")},
        {"id": "edit-impact-audit", "title": SUITE_POLICIES["edit-impact-audit"].title, "tier": "core", "action": lambda: run_unittest("edit-impact-audit")},
        {"id": "joint-evidence-audit", "title": "R156 fail-closed recomputation from committed CSV", "tier": "core", "action": check_joint_audit},
        {"id": "round-32-benchmark", "title": "R32 numerical benchmark from five pinned inputs", "tier": "committed-input", "action": check_round32},
        {"id": "round-32-tests", "title": SUITE_POLICIES["round-32-tests"].title, "tier": "committed-input", "action": lambda: run_unittest("round-32-tests")},
        {"id": "joint-evidence-tests", "title": SUITE_POLICIES["joint-evidence-tests"].title, "tier": "committed-input", "action": lambda: run_unittest("joint-evidence-tests")},
        {"id": "integrated-native", "title": SUITE_POLICIES["integrated-native"].title, "tier": "native", "action": lambda: check_native(allow_missing_native)},
        {"id": "round-30-inputs", "title": "R30 source-store footprint inputs", "tier": "record", "action": probe_round30},
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproduce the CDG record from files committed to this repository.",
    )
    parser.add_argument("--json", type=Path, default=None, help="write the full report as JSON")
    parser.add_argument(
        "--allow-missing-native",
        action="store_true",
        help="downgrade the missing sqlite3ext.h/gcc prerequisite to a loud permitted omission (development only)",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=None,
        help="run only the named check(s); repeatable (see --list-checks)",
    )
    parser.add_argument("--list-checks", action="store_true", help="print the check ids and exit")
    args = parser.parse_args(argv)

    plan = build_plan(args.allow_missing_native)
    plan_ids = [entry["id"] for entry in plan]
    if args.list_checks:
        for entry in plan:
            print(f"{entry['id']}\t{entry['tier']}\t{entry['title']}")
        return 0

    if sys.version_info < MIN_PYTHON:
        print(
            f"ERROR: Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required "
            f"(pyproject.toml requires-python); this is {platform.python_version()}.",
            file=sys.stderr,
        )
        return 2

    selected = set(args.only) if args.only else None
    if selected:
        unknown = sorted(selected - set(plan_ids))
        if unknown:
            print(
                f"ERROR: unknown --only identifier(s): {', '.join(unknown)}.\n"
                f"Valid check ids: {', '.join(plan_ids)}",
                file=sys.stderr,
            )
            return 2

    try:
        pins = load_lock_pins()
    except PrerequisiteError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except OPERATIONAL_ERRORS as error:
        kind, explanation = describe_operational_error(error)
        print(f"ERROR: cannot read the dependency contract: {kind}: {explanation}", file=sys.stderr)
        return 2
    environment = collect_environment(pins)
    print_environment(environment)

    checks: list[dict] = []
    started = time.monotonic()
    for entry in plan:
        if selected and entry["id"] not in selected:
            continue
        check_started = time.monotonic()
        try:
            checks.append(entry["action"]())
        except PrerequisiteError as error:
            checks.append(check_result(entry["id"], entry["title"], entry["tier"], MISSING_PREREQ, str(error), 0.0))
        except OPERATIONAL_ERRORS as error:
            # A malformed artifact, a missing field, a timed-out child process or
            # a filesystem error must not abort the run before the requested
            # report exists, and must not be read as a permitted omission.
            checks.append(operational_failure(entry, error, time.monotonic() - check_started))

    by_id = {check["id"]: check for check in checks}
    reconstruction = by_id.get("archive-arithmetic", {}).get("artifacts", {}).get("reconstruction")
    figures = resolve_figures(by_id, reconstruction=reconstruction, selected=selected)

    print_checks(checks)
    print_figures(figures)

    required_checks = [check for check in checks if check["tier"] != "record"]
    probes = [check for check in checks if check["tier"] == "record"]
    total_required = len([entry for entry in plan if entry["tier"] != "record"])
    passed_checks = [check for check in required_checks if check["status"] == PASS]
    allowed_checks = [check for check in required_checks if check["status"] == SKIPPED_ALLOWED]
    failed_checks = [check for check in required_checks if check["status"] == FAIL]
    missing_checks = [check for check in required_checks if check["status"] == MISSING_PREREQ]

    omitted = [check["id"] for check in allowed_checks]
    omitted_details = list(omitted)
    for check in passed_checks:
        skips = check["artifacts"].get("authorized_skips", [])
        if skips:
            omitted.append(f"{check['id']} ({len(skips)} authorised skip)")
            omitted_details += [f"{check['id']}: {entry['test']} -- {entry['reason']}" for entry in skips]

    by_status = {}
    for row in figures:
        by_status.setdefault(row["status"], []).append(row)
    failed_figures = [row["id"] for row in figures if row["status"] == FAIL]
    prereq_blocked_figures = [row["id"] for row in figures if row.get("blocked_kind") == "prereq"]

    print("Summary")
    print("-------")
    print(
        f"  required checks:  {len(passed_checks)}/{len(required_checks)} passed"
        + (f"; {len(failed_checks)} failed" if failed_checks else "")
        + (f"; {len(missing_checks)} missing prerequisite" if missing_checks else "")
    )
    if failed_figures:
        print(f"  figure failures:  {len(failed_figures)}: {', '.join(failed_figures)}")
    if omitted:
        print(f"  permitted omissions: {len(omitted)} declared (not verified): {', '.join(omitted)}")
    for probe in probes:
        print(f"  record probe:     {probe['id']} -> {probe['status']}")
    print(
        "  figures:          "
        + ", ".join(f"{len(rows)} {status.lower()}" for status, rows in by_status.items())
    )
    print()

    exit_code = 0
    if failed_checks or failed_figures:
        exit_code = 1
    if missing_checks or prereq_blocked_figures:
        exit_code = 2

    classification = result_classification(
        exit_code=exit_code,
        failed_checks=failed_checks,
        missing_checks=missing_checks,
        failed_figures=failed_figures,
        omitted=omitted,
        selected_required=len(required_checks),
        total_required=total_required,
    )
    if (classification == "failed") is not (exit_code != 0):
        raise AssertionError(
            f"result classification {classification!r} disagrees with exit code {exit_code}; "
            "a nonzero exit code must always be reported as a failure"
        )
    message = result_message(
        classification,
        exit_code=exit_code,
        passed_checks=len(passed_checks),
        total_required=total_required,
        selected_required=len(required_checks),
        omitted=omitted,
    )

    print("Reproduction does not cover")
    print("---------------------------")
    for item in CANNOT_COVER:
        print(f"  - {item}")

    if args.json:
        report = {
            "generated_by": "scripts/reproduce.py",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "scope": (
                "Committed-artifact reproduction only. No dataset download, corpus build, "
                "network call or paid resource."
            ),
            "environment": environment,
            "checks": checks,
            "figures": figures,
            "summary": {
                "result": classification,
                "result_message": message,
                "checks_passed": len(passed_checks),
                "checks_selected": len(required_checks),
                "checks_total": total_required,
                "checks_failed": [check["id"] for check in failed_checks],
                "checks_missing_prerequisite": [check["id"] for check in missing_checks],
                "checks_skipped_allowed": [check["id"] for check in allowed_checks],
                "permitted_omissions": omitted_details,
                "figures_reproduced": [row["id"] for row in figures if row["status"] == REPRODUCED],
                "figures_partially_verified": [row["id"] for row in figures if row["status"] == PARTIALLY_VERIFIED],
                "figures_data_required": [row["id"] for row in figures if row["status"] == DATA_REQUIRED],
                "figures_missing_artifact": [row["id"] for row in figures if row["status"] == MISSING_ARTIFACT],
                "figures_blocked": [row["id"] for row in figures if row["status"] == BLOCKED],
                "figures_not_selected": [row["id"] for row in figures if row["status"] == NOT_RUN],
                "figures_failed": [row["id"] for row in figures if row["status"] == FAIL],
                "seconds": round(time.monotonic() - started, 2),
                "exit_code": exit_code,
            },
            "not_covered": CANNOT_COVER,
        }
        try:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2) + "\n")
        except OSError as error:
            kind, explanation = describe_operational_error(error)
            print(
                f"ERROR: cannot write the JSON report to {args.json}: {kind}: {explanation}",
                file=sys.stderr,
            )
            return exit_code or 1
        print()
        print(f"report written to {args.json}")

    print()
    print(message)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
