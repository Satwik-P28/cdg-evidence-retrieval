#!/usr/bin/env python3
"""Reproduce CDG's committed record from a clean checkout.

This is the maintenance-phase entry point.  It does three things and nothing
else:

1. prints the environment it actually ran in (Python, SQLite, FTS5, platform,
   git HEAD, compiler, SQLite extension header);
2. runs every check whose inputs are committed to this repository, verifying
   each check's prerequisites first;
3. prints a per-figure status table -- REPRODUCED, NOT REPRODUCIBLE WITHOUT
   DATA, or MISSING ARTIFACT -- and, with ``--json``, writes the same report as
   machine-readable JSON.

No check downloads a dataset, builds a corpus, calls a paid service or writes
inside the checkout.  A missing prerequisite is a loud failure that names the
command which fixes it; nothing is skipped silently.  The development escape
hatch ``CDG_ALLOW_MISSING_NATIVE=1`` is deliberately ignored here so a
reproduction cannot lose the native FTS5 contract without saying so.

Usage:
    ./scripts/reproduce.sh
    python3 scripts/reproduce.py --allow-missing-native
    python3 scripts/reproduce.py --json /tmp/cdg-reproduction.json

Documentation: docs/reproduction.md
"""

from __future__ import annotations

import argparse
import hashlib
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 12)
LOCKFILE = ROOT / "requirements-repro.lock"

RECONSTRUCT = ROOT / "research" / "validation" / "integrated-archive" / "reconstruct.py"
RECONSTRUCT_COMMITTED = (
    ROOT / "research" / "validation" / "integrated-archive" / "independent-reconstruction.json"
)
RECONSTRUCT_SOURCES = ROOT / "experiments"
ROUND32_RESULTS = ROOT / "experiments" / "round-32" / "results.json"
ROUND32_SOURCE_DIR = ROOT / "experiments" / "round-42" / "inputs"
ROUND32_INPUTS = [ROUND32_SOURCE_DIR / f"round{index}.md" for index in (24, 25, 26, 27, 28)]
ROUND30_RESULTS = ROOT / "experiments" / "round-30" / "contentless_all_results.json"
JOINT_AUDIT = ROOT / "experiments" / "joint-evidence" / "audit_results.py"
EDIT_IMPACT = ROOT / "experiments" / "edit-impact-audit"
GOVERNANCE = ROOT / "research-governance" / "reanalyze_claim.py"

PASS = "PASS"
FAIL = "FAIL"
MISSING_PREREQ = "MISSING PREREQUISITE"
MISSING_ARTIFACT = "MISSING ARTIFACT"
SKIPPED_ALLOWED = "SKIPPED (allowed)"

REPRODUCED = "REPRODUCED"
DATA_REQUIRED = "NOT REPRODUCIBLE WITHOUT DATA"
BLOCKED = "BLOCKED (system prerequisite)"
NOT_RUN = "NOT RUN (not selected)"

RAN_RE = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)

#: Minimum number of tests each suite must execute.  A count below the recorded
#: value means discovery silently lost cases, which this tool treats as failure.
EXPECTED_TESTS = {
    "strict-integrity": 26,
    "edit-impact-audit": 68,
    "round-32-tests": 9,
    "joint-evidence-tests": 72,
    "integrated-native": 177,
}


class PrerequisiteError(RuntimeError):
    """A required input, package or system tool is absent."""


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


def tests_executed(output: str) -> int | None:
    match = RAN_RE.search(output or "")
    return int(match.group(1)) if match else None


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
# environment
# --------------------------------------------------------------------------


def module_version(name: str) -> str | None:
    try:
        module = __import__(name)
    except Exception:
        return None
    return getattr(module, "__version__", "present")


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


def collect_environment() -> dict:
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
    return {
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "sqlite": sqlite3.sqlite_version,
        "sqlite_fts5": fts5_available(),
        "zstandard": module_version("zstandard"),
        "numpy": module_version("numpy"),
        "scipy": module_version("scipy"),
        "compiler": compiler_version,
        "sqlite3ext_h": str(header) if header else None,
        "git": git_head(),
        "lockfile": relative(LOCKFILE) if LOCKFILE.is_file() else None,
    }


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------


def check_archive_arithmetic() -> dict:
    """47 arithmetic checks over committed result JSON, plus determinism."""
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
    fresh_checks = json.loads(json.dumps(fresh["checks"], sort_keys=True))
    committed_checks = json.loads(json.dumps(committed["checks"], sort_keys=True))
    drifted = [
        entry["id"]
        for entry, reference in zip(fresh_checks, committed_checks)
        if entry != reference
    ]
    if len(fresh_checks) != len(committed_checks):
        drifted.append(f"check count {len(fresh_checks)} != committed {len(committed_checks)}")

    statuses = {check["id"]: check["status"] for check in fresh["checks"]}
    if failed or drifted or summary["failed"] or summary["unavailable"]:
        detail = (
            f"{summary['passed']}/{summary['total']} passed; failed={failed or 'none'}; "
            f"diverged from committed reconstruction={drifted or 'none'}"
        )
        return check_result(
            "archive-arithmetic",
            "Integrated-archive arithmetic (47 checks)",
            "core",
            FAIL,
            detail,
            seconds,
            json.dumps(fresh["check_summary"]),
            {"checks": statuses, "summary": summary},
        )
    detail = (
        f"{summary['passed']}/{summary['total']} checks PASS; output is identical to "
        f"the committed {relative(RECONSTRUCT_COMMITTED)}"
    )
    return check_result(
        "archive-arithmetic",
        "Integrated-archive arithmetic (47 checks)",
        "core",
        PASS,
        detail,
        seconds,
        "",
        {"checks": statuses, "summary": summary},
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
    ran = tests_executed(output)
    return check_result(
        "governance-self-test",
        "Claim-audit arithmetic negative controls",
        "core",
        PASS,
        f"{ran if ran is not None else 'self-test'} unit tests passed (3 negative controls: bad, missing, ratio)",
        seconds,
        output,
    )


def run_unittest(
    check_id: str,
    title: str,
    start_directory: Path,
    pattern: str,
    expected_key: str,
    tier: str,
    extra_env: dict[str, str] | None = None,
) -> dict:
    if not start_directory.is_dir():
        raise PrerequisiteError(f"missing directory {relative(start_directory)}")
    proc, seconds = execute(
        [sys.executable, "-m", "unittest", "discover", "-s", str(start_directory), "-p", pattern, "-v"],
        extra_env=extra_env,
        timeout=900,
    )
    output = proc.stdout + proc.stderr
    ran = tests_executed(output)
    expected = EXPECTED_TESTS[expected_key]
    if proc.returncode != 0:
        return check_result(
            check_id, title, tier, FAIL, f"suite exited {proc.returncode}^{' at ' + str(ran) + ' tests' if ran else ''}",
            seconds, output,
        )
    if ran is None or ran < expected:
        return check_result(
            check_id,
            title,
            tier,
            FAIL,
            f"only {ran} tests executed; {expected} are recorded, so discovery lost cases",
            seconds,
            output,
        )
    skipped = re.search(r"skipped=(\d+)", output)
    detail = f"{ran} tests passed" + (f" ({skipped.group(1)} skipped)" if skipped else "")
    return check_result(check_id, title, tier, PASS, detail, seconds, output)


def check_joint_audit() -> dict:
    if not JOINT_AUDIT.is_file():
        raise PrerequisiteError(f"missing {relative(JOINT_AUDIT)}")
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
    detail = (
        f"{len(data.get('checks_passed', []))} audit groups passed, 0 failed; "
        f"recomputed overall mean headroom {data['recomputed_overall_mean_headroom']:.6f} "
        f"over {len(families)} synthetic families and 2 pilot CSVs"
    )
    return check_result(
        "joint-evidence-audit",
        "R156 fail-closed recomputation from committed CSV",
        "core",
        PASS,
        detail,
        seconds,
        output,
        {"recomputed_overall_mean_headroom": data.get("recomputed_overall_mean_headroom")},
    )


def require_modules(*names: str) -> None:
    missing = [name for name in names if module_version(name) is None]
    if missing:
        raise PrerequisiteError(
            f"missing Python package(s): {', '.join(missing)}. Install the pinned environment with "
            f"`./scripts/reproduce.sh`, or `{sys.executable} -m pip install -r "
            f"{relative(LOCKFILE)}`."
        )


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
        {"full_rebuild_bytes": full_bytes, "cas_bytes": cas_bytes, "reduction_pct": reduction},
    )


def probe_round30() -> dict:
    """Report whether R30's recorded inputs exist in the checkout."""
    if not ROUND30_RESULTS.is_file():
        raise PrerequisiteError(f"missing {relative(ROUND30_RESULTS)}")
    recorded = json.loads(ROUND30_RESULTS.read_text())["512"]["input_bytes"]
    present = [path for path in ROUND32_INPUTS if path.is_file()]
    candidate_bytes = sum(path.stat().st_size for path in present)
    if len(present) == 5 and candidate_bytes == recorded:
        status = PASS
        detail = (
            f"the five committed round 24-28 reports total {candidate_bytes:,} B, matching the "
            f"{recorded:,} B recorded by R30; re-run experiments/round-30/contentless_bench.py to confirm"
        )
    else:
        status = MISSING_ARTIFACT
        detail = (
            f"R30 records {recorded:,} input bytes from five Round 29 research reports, but no "
            f"committed file or hash list identifies those bytes. The five committed round 24-28 "
            f"reports total {candidate_bytes:,} B and produce different totals, so the recorded "
            f"291,755 -> 197,547 B comparison cannot be rebuilt"
        )
    return check_result(
        "round-30-inputs",
        "R30 source-store footprint inputs",
        "record",
        status,
        detail,
        0.0,
    )


def check_native(allow_missing: bool) -> dict:
    """Native FTS5 retrieval contracts (tests/integrated)."""
    compiler = shutil.which("gcc") or shutil.which("cc")
    header = find_sqlite_header()
    problems = []
    if header is None:
        problems.append(
            "sqlite3ext.h not found: install the SQLite development headers "
            "(`sudo apt-get install libsqlite3-dev` on Debian/Ubuntu) or set "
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
    if header is None:  # unreachable; keeps type checkers and -O runs honest
        raise PrerequisiteError("sqlite3ext.h disappeared between checks")
    return run_unittest(
        "integrated-native",
        "Native FTS5 retrieval contracts (tests/integrated)",
        ROOT / "tests" / "integrated",
        "test_*.py",
        "integrated-native",
        "native",
        extra_env={"SQLITE3EXT_INCLUDE": str(header.parent), "CDG_REQUIRE_NATIVE": "1"},
    )


# --------------------------------------------------------------------------
# figure registry
# --------------------------------------------------------------------------

FIGURES: list[dict] = [
    {
        "id": "C1",
        "claim": "R151 complete archive, AP 74,364: bounded_anchor + per-revision index vs quotient index",
        "recorded": "220,334,630 -> 157,256,231 B (-28.63%)",
        "where": "research/validation/integrated-archive/claim-ledger.md#c1",
        "checks": ["r151_reported_28_63", "r151_total_pct"],
    },
    {
        "id": "C1-attr",
        "claim": "R151 attribution: index factor 99.35%, source factor 0.65%, interaction 0 B",
        "recorded": "-62,668,800 B / -409,599 B / 0 B",
        "where": "research/validation/integrated-archive/claim-ledger.md#c1",
        "checks": ["r151_additivity", "r151_quotient_identical"],
    },
    {
        "id": "C2",
        "claim": "R151 marginal anchor selection; payload unchanged by the index factor",
        "recorded": "payload 52,029,958 -> 51,804,679 B; frames 45,715 -> 41,535",
        "where": "research/validation/integrated-archive/claim-ledger.md#c2",
        "checks": ["r151_payload_preserved"],
    },
    {
        "id": "C3",
        "claim": "R148 bounded-anchor source payload vs compressed snapshots (AP 74,364)",
        "recorded": "77,308,655 -> 52,029,958 B (-32.6984%)",
        "where": "research/validation/integrated-archive/claim-ledger.md#c3",
        "checks": ["r148_payload_reduction"],
    },
    {
        "id": "C4",
        "claim": "R31/R32 byte-span receipts: exact reconstruction, corrupted-frame rejection, generation refusal",
        "recorded": "9 regression tests; 0 reconstruction mismatches",
        "where": "experiments/round-32/test_incremental.py",
        "suites": ["round-32-tests"],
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
    },
    {
        "id": "C6",
        "claim": "R129 complete archive vs compressed snapshots, CPython / BIPs",
        "recorded": "-43.16% / -37.02%",
        "where": "research/validation/integrated-archive/claim-ledger.md#c6",
        "checks": ["r129_cpython_snapshot", "r129_bips_snapshot"],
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
    },
    {
        "id": "C8",
        "claim": "R152 quotient index, AP raw vs per-revision (index-only) and CLARK",
        "recorded": "-45.1113% AP; +1.4970% CLARK; 41,282 distinct content rows",
        "where": "research/validation/integrated-archive/claim-ledger.md#c8",
        "checks": ["r152_ap_raw_reduction", "r152_ap_rows"],
        "recomputed": "CLARK +1.4970% is restated from committed JSON by reconstruct.py but has no assertion",
    },
    {
        "id": "C9",
        "claim": "R155 halo64 fragment/posting compaction on AP 74,364",
        "recorded": "-4.89% index bytes, 2.20x median / 4.44x p95 query time",
        "where": "research/validation/integrated-archive/claim-ledger.md#c9",
        "checks": ["r155_halo64_delta"],
    },
    {
        "id": "C10",
        "claim": "R142 Git-sourced archive vs same-round coalesced archive",
        "recorded": "214,888,975 B, -0.1399%, max decode 32.589655",
        "where": "research/validation/integrated-archive/claim-ledger.md#c10",
        "checks": ["r142_components", "r142_vs_cdg", "r142_decode"],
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
    },
    {
        "id": "X1",
        "claim": "Cross-build accounting identity and unallocated overhead",
        "recorded": "R152 index 79,261,696 + 26,189,856 unallocated + payload = R151 total; 184,320 B policy gap",
        "where": "research/validation/integrated-archive/claim-ledger.md",
        "checks": ["cross_build_identity", "unallocated_overhead", "policy_overhead_diff"],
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
    },
    {
        "id": "X3",
        "claim": "Unmeasured snapshot+quotient counterfactual, transferred-effect estimate",
        "recorded": "182,743,823 B (-17.10% vs arm A)",
        "where": "research/validation/integrated-archive/claim-ledger.md",
        "checks": ["missing_control_transfer"],
    },
    {
        "id": "P0.2A",
        "claim": "Phase 0.2A pooled family headrooms from committed measurements",
        "recorded": "240 rows, 30,720 checks, S1 4.9993%, S4 66.5821%",
        "where": "experiments/edit-impact-audit/results.json",
        "checks": ["phase02_rows", "phase02_queries", "phase02_s1", "phase02_s4"],
        "suites": ["edit-impact-audit"],
    },
    {
        "id": "R32",
        "claim": "Round 32 incremental historical storage (5 reports, 11 versions)",
        "recorded": "1,174,447 B CAS vs 4,602,314 B full rebuild (74.5% less)",
        "where": "research/rounds/round-32/report.md",
        "suites": ["round-32-benchmark"],
    },
    {
        "id": "R30",
        "claim": "Round 30 contentless source index at 512-byte frames",
        "recorded": "291,755 -> 197,547 B (-32.3%), 18 queries",
        "where": "research/rounds/round-30/report.md",
        "probe": "round-30-inputs",
    },
    {
        "id": "R156",
        "claim": "Phase 0.1 joint-layout oracle: synthetic headroom and corpus pilots",
        "recorded": "mean 12.44%; families 28.48/9.80/10.62/10.92/2.37%; QASPER/HotpotQA pilots",
        "where": "experiments/joint-evidence/results.json",
        "suites": ["joint-evidence-audit"],
    },
    {
        "id": "R156x",
        "claim": "Phase 0.1 harness unit and correction regressions",
        "recorded": "72 tests",
        "where": "experiments/joint-evidence/test_*.py",
        "suites": ["joint-evidence-tests"],
    },
    {
        "id": "NATIVE",
        "claim": "Native positional FTS5 contract, rank/count parity, receipts (tests/integrated)",
        "recorded": "177 tests, 0 failures, 0 skipped with the extension built",
        "where": "tests/integrated/",
        "suites": ["integrated-native"],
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
]


def resolve_figures(checks: dict[str, dict]) -> list[dict]:
    rows = []
    for figure in FIGURES:
        row = {
            "id": figure["id"],
            "claim": figure["claim"],
            "recorded": figure["recorded"],
            "where": figure["where"],
            "status": REPRODUCED,
            "evidence": [],
        }
        if "data" in figure:
            row["status"] = DATA_REQUIRED
            row["evidence"] = [figure["data"]]
            rows.append(row)
            continue
        if "probe" in figure:
            probe = checks.get(figure["probe"])
            row["status"] = probe["status"] if probe else MISSING_ARTIFACT
            row["evidence"] = [probe["detail"] if probe else "probe did not run"]
            rows.append(row)
            continue

        failing = []
        blocked = []
        skipped = []
        not_run = []
        for suite_id in figure.get("suites", []):
            suite = checks.get(suite_id)
            if suite is None:
                not_run.append(f"{suite_id}: not run in this invocation")
            elif suite["status"] == FAIL:
                failing.append(f"{suite_id}: {suite['detail']}")
            elif suite["status"] == MISSING_PREREQ:
                blocked.append(f"{suite_id}: {suite['detail']}")
            elif suite["status"] == SKIPPED_ALLOWED:
                skipped.append(f"{suite_id}: {suite['detail']}")
        assert_checks = figure.get("checks", [])
        asserted = checks.get("archive-arithmetic", {}).get("artifacts", {}).get("checks", {})
        for check_id in assert_checks:
            status = asserted.get(check_id)
            if status is None:
                not_run.append(f"{check_id}: not reported in this invocation")
            elif status != PASS:
                failing.append(f"{check_id}: {status}")

        if failing:
            row["status"] = FAIL
            row["evidence"] = failing
        elif blocked:
            row["status"] = BLOCKED
            row["evidence"] = blocked
            row["blocked_kind"] = "prereq"
        elif skipped:
            row["status"] = BLOCKED
            row["evidence"] = skipped
            row["blocked_kind"] = "allowed"
        elif not_run:
            row["status"] = NOT_RUN
            row["evidence"] = not_run
        else:
            evidence = [f"check:{c}" for c in assert_checks] + [f"suite:{s}" for s in figure.get("suites", [])]
            if figure.get("recomputed"):
                evidence.append(figure["recomputed"])
            row["evidence"] = evidence
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def print_environment(environment: dict) -> None:
    print("Environment")
    print("-----------")
    width = max(len(key) for key in environment)
    for key, value in environment.items():
        rendered = ", ".join(str(item) for item in value) if isinstance(value, list) else value
        print(f"  {key.ljust(width)}  {rendered}")
    if environment.get("python_implementation") != "CPython":
        print("  WARNING: recorded runs used CPython; other implementations are not covered.")
    if not environment.get("sqlite_fts5"):
        print("  WARNING: this Python's sqlite3 has no FTS5; several checks will fail loudly.")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproduce the CDG record from files committed to this repository.",
    )
    parser.add_argument("--json", type=Path, default=None, help="write the full report as JSON")
    parser.add_argument(
        "--allow-missing-native",
        action="store_true",
        help="downgrade the missing sqlite3ext.h/gcc prerequisite to a loud warning (development only)",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=None,
        help="run only the named check(s); repeatable (see the check ids in this script)",
    )
    args = parser.parse_args(argv)

    if sys.version_info < MIN_PYTHON:
        print(
            f"ERROR: Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required "
            f"(pyproject.toml requires-python); this is {platform.python_version()}.",
            file=sys.stderr,
        )
        return 2

    environment = collect_environment()
    print_environment(environment)

    selected = set(args.only) if args.only else None
    checks: list[dict] = []

    plan: list[tuple[str, str, str, object]] = [
        (
            "archive-arithmetic",
            "Integrated-archive arithmetic (47 checks)",
            "core",
            check_archive_arithmetic,
        ),
        (
            "governance-self-test",
            "Claim-audit arithmetic negative controls",
            "core",
            check_governance,
        ),
        (
            "strict-integrity",
            "Strict evidence-integrity negative controls",
            "core",
            lambda: run_unittest(
                "strict-integrity",
                "Strict evidence-integrity negative controls",
                ROOT / "tests",
                "test_strict_evidence_integrity.py",
                "strict-integrity",
                "core",
            ),
        ),
        (
            "edit-impact-audit",
            "Phase 0.2A audit and opportunity suites",
            "core",
            lambda: run_unittest(
                "edit-impact-audit",
                "Phase 0.2A audit and opportunity suites",
                EDIT_IMPACT,
                "test_*.py",
                "edit-impact-audit",
                "core",
            ),
        ),
        (
            "joint-evidence-audit",
            "R156 fail-closed recomputation from committed CSV",
            "core",
            check_joint_audit,
        ),
        (
            "round-32-benchmark",
            "R32 numerical benchmark from five pinned inputs",
            "committed-input",
            check_round32,
        ),
        (
            "round-32-tests",
            "R31/R32 versioned-store and receipt regressions",
            "committed-input",
            lambda: run_unittest(
                "round-32-tests",
                "R31/R32 versioned-store and receipt regressions",
                ROOT / "experiments" / "round-32",
                "test_*.py",
                "round-32-tests",
                "committed-input",
            ),
        ),
        (
            "joint-evidence-tests",
            "R156 harness and correction regressions",
            "committed-input",
            lambda: run_unittest(
                "joint-evidence-tests",
                "R156 harness and correction regressions",
                ROOT / "experiments" / "joint-evidence",
                "test_*.py",
                "joint-evidence-tests",
                "committed-input",
            ),
        ),
        (
            "integrated-native",
            "Native FTS5 retrieval contracts (tests/integrated)",
            "native",
            lambda: check_native(args.allow_missing_native),
        ),
        (
            "round-30-inputs",
            "R30 source-store footprint inputs",
            "record",
            probe_round30,
        ),
    ]

    for check_id, title, tier, action in plan:
        if selected and check_id not in selected:
            continue
        try:
            checks.append(action())
        except PrerequisiteError as error:
            checks.append(check_result(check_id, title, tier, MISSING_PREREQ, str(error), 0.0))

    by_id = {check["id"]: check for check in checks}
    figures = resolve_figures(by_id)

    print_checks(checks)
    print_figures(figures)

    reproduced = [row for row in figures if row["status"] == REPRODUCED]
    data_required = [row for row in figures if row["status"] == DATA_REQUIRED]
    missing = [row for row in figures if row["status"] == MISSING_ARTIFACT]
    failed_rows = [row for row in figures if row["status"] == FAIL]
    blocked_rows = [row for row in figures if row["status"] == BLOCKED]
    blocked_prereq = [row for row in blocked_rows if row.get("blocked_kind") == "prereq"]
    blocked_allowed = [row for row in blocked_rows if row.get("blocked_kind") == "allowed"]
    not_run_rows = [row for row in figures if row["status"] == NOT_RUN]

    required_checks = [check for check in checks if check["tier"] != "record"]
    probes = [check for check in checks if check["tier"] == "record"]
    passed_checks = [check for check in required_checks if check["status"] == PASS]
    allowed_checks = [check for check in required_checks if check["status"] == SKIPPED_ALLOWED]

    print("Summary")
    print("-------")
    print(f"  required checks: {len(passed_checks)}/{len(required_checks)} passed"
          + (f" ({len(allowed_checks)} allowed skip)" if allowed_checks else ""))
    for probe in probes:
        print(f"  record probe:    {probe['id']} -> {probe['status']}")
    print(f"  figures:         {len(reproduced)} reproduced, {len(data_required)} need data, "
          f"{len(missing)} missing artifact, {len(failed_rows)} failed, "
          f"{len(blocked_prereq)} blocked, {len(blocked_allowed)} blocked by allowed skip"
          + (f", {len(not_run_rows)} not selected" if not_run_rows else ""))
    print()
    print("Reproduction does not cover")
    print("---------------------------")
    for item in CANNOT_COVER:
        print(f"  - {item}")

    exit_code = 0
    if any(check["status"] == FAIL for check in required_checks):
        exit_code = 1
    if any(check["status"] == MISSING_PREREQ for check in required_checks):
        exit_code = 2
    if any(row["status"] == FAIL for row in figures):
        exit_code = exit_code or 1
    if blocked_prereq:
        exit_code = exit_code or 2

    if args.json:
        report = {
            "generated_by": "scripts/reproduce.py",
            "scope": (
                "Committed-artifact reproduction only. No dataset download, corpus build, "
                "network call or paid resource."
            ),
            "environment": environment,
            "checks": checks,
            "figures": figures,
            "summary": {
                "checks_passed": sum(1 for c in checks if c["status"] == PASS),
                "checks_total": len(checks),
                "figures_reproduced": [row["id"] for row in reproduced],
                "figures_data_required": [row["id"] for row in data_required],
                "figures_missing_artifact": [row["id"] for row in missing],
                "figures_failed": [row["id"] for row in failed_rows],
                "figures_blocked": [row["id"] for row in blocked_rows],
                "figures_not_selected": [row["id"] for row in not_run_rows],
                "checks_skipped_allowed": [check["id"] for check in allowed_checks],
                "exit_code": exit_code,
            },
            "not_covered": CANNOT_COVER,
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
        print()
        print(f"report written to {args.json}")

    if exit_code == 0:
        print()
        print("RESULT: every check that can be decided from committed files passed.")
    else:
        print()
        print(f"RESULT: reproduction reported problems (exit {exit_code}).")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
