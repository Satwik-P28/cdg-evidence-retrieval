#!/usr/bin/env python3
"""Integrated benchmark runner: exact-count latency and complete durable bytes.

The runner builds every arm on the same corpus, verifies every timed answer
against :mod:`cdg.oracle`, then measures 9 paired blocks with randomized arm
order.  Peak RSS and build time come from a separate build-only subprocess per
arm so one arm cannot hide behind another's allocations.

Usage::

    python benchmarks/integrated/run.py --corpus real_git --out /tmp/report.json
    python benchmarks/integrated/run.py --corpus real_git --arm cdg --build-only

``CDG_FTS_EXTENSION`` points at a prebuilt ``phrasecount.so``;
``SQLITE3EXT_INCLUDE`` points at a directory containing ``sqlite3ext.h`` so the
vendored extension can be compiled.  A build produced by
``scripts/build_fts_extension.sh`` in ``.tools/fts5/phrasecount.so`` is
discovered automatically.  Without any of these, the FTS5 arm is reported as
blocked rather than replaced.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import random
import resource
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import corpus as corpus_module  # noqa: E402
from baselines import ARM_NAMES, BaselineError, build_arm  # noqa: E402
from cdg import tokenizer  # noqa: E402
import cdg.oracle as oracle  # noqa: E402

PROTOCOL = HERE / "protocol.json"
DEFAULT_REPEATS = 9
EXTENSION_ENV = "CDG_FTS_EXTENSION"
INCLUDE_ENV = "SQLITE3EXT_INCLUDE"
BUILT_EXTENSION = ROOT / ".tools" / "fts5" / "phrasecount.so"


def extension_path(work: Path) -> Path | None:
    configured = os.environ.get(EXTENSION_ENV)
    if configured and Path(configured).exists():
        return Path(configured)
    if BUILT_EXTENSION.exists():
        return BUILT_EXTENSION
    include = os.environ.get(INCLUDE_ENV)
    candidates = [include, "/usr/include", "/usr/local/include", "/usr/include/sqlite3"]
    header_dir = next(
        (Path(candidate) for candidate in candidates if candidate and (Path(candidate) / "sqlite3ext.h").exists()),
        None,
    )
    if header_dir is None:
        return None
    target = work / "phrasecount.so"
    source = HERE / "phrasecount.c"
    try:
        completed = subprocess.run(
            ["gcc", "-O2", "-fPIC", "-shared", "-I", str(header_dir), str(source), "-o", str(target)],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        print("gcc not found; FTS5 baseline will be marked blocked", file=sys.stderr)
        return None
    if completed.returncode != 0:
        # A build failure blocks the baseline; it must not silently fall back to
        # a weaker counter, and it must not abort the whole comparison.
        print(f"FTS5 extension build failed: {completed.stderr.strip()}", file=sys.stderr)
        return None
    return target


def expected_answers(corpus):
    expected = {}
    for phrase in corpus.queries:
        tokens = tokenizer.tokenize_phrase(phrase)
        counts = {}
        for revision in corpus.active_revisions:
            count = oracle.count_occurrences(revision.tokens, tokens)
            if count:
                counts[revision.key] = count
        expected[phrase] = counts
    return expected


def environment() -> dict:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "sqlite": sqlite3.sqlite_version,
        "git": subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip(),
        "zstandard": "yes" if importlib.util.find_spec("zstandard") else "no",
    }


def build_probe(arm_name: str, corpus_name: str) -> dict:
    """Build one arm in a fresh process; report build seconds, RSS and bytes."""
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--corpus",
        corpus_name,
        "--arm",
        arm_name,
        "--build-only",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=900)
    if completed.returncode != 0:
        return {"blocked": (completed.stderr or completed.stdout).strip().splitlines()[-1:] or ["unknown"]}
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"blocked": ["build probe produced no JSON"]}


def measure(corpus, arms, repeats: int, seed: int, protocol_sha: str) -> dict:
    expected = expected_answers(corpus)
    query_tokens = {phrase: tokenizer.tokenize_phrase(phrase) for phrase in corpus.queries}
    rng = random.Random(seed)
    results = {name: {"blocks": [], "totals": []} for name in arms}
    orders: list[list[str]] = []
    checked = 0
    for block in range(repeats):
        order = list(arms)
        rng.shuffle(order)
        for name in order:
            arm = arms[name]
            samples = []
            started = time.perf_counter_ns()
            for phrase in corpus.queries:
                start = time.perf_counter_ns()
                got = arm.count(phrase, query_tokens[phrase])
                elapsed = time.perf_counter_ns() - start
                samples.append(elapsed)
                if got != expected[phrase]:
                    raise AssertionError(
                        f"{name} mismatch for {phrase!r}: expected {expected[phrase]}, got {got}"
                    )
                checked += 1
            total = time.perf_counter_ns() - started
            results[name]["blocks"].append(samples)
            results[name]["totals"].append(total)
        orders.append(order)
    report = {
        "corpus": corpus_module.describe(corpus),
        "queries": list(corpus.queries),
        "repeats": repeats,
        "seed": seed,
        "protocol_sha256": protocol_sha,
        "answers_checked": checked,
        "arms": results,
        "arm_order": orders,
        "environment": environment(),
    }
    return report


def percentiles(values, points=(50, 95, 99)):
    ordered = sorted(values)
    return {
        f"p{point}": ordered[min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))]
        for point in points
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="real_git")
    parser.add_argument("--arm", default=None, choices=ARM_NAMES)
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--arms", default=",".join(ARM_NAMES))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    corpus = corpus_module.load(args.corpus)
    work = Path(tempfile.mkdtemp(prefix="cdg-bench-"))
    try:
        extension = extension_path(work)
        if args.build_only:
            if not args.arm:
                parser.error("--build-only requires --arm")
            try:
                arm = build_arm(args.arm, corpus, work, extension)
                started = time.perf_counter()
                arm.build()
                build_seconds = time.perf_counter() - started
                payload = {
                    "arm": args.arm,
                    "build_seconds": build_seconds,
                    "peak_rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "storage": arm.storage(),
                }
                arm.close()
                print(json.dumps(payload, sort_keys=True))
                return 0
            except BaselineError as exc:
                print(json.dumps({"arm": args.arm, "blocked": str(exc)}, sort_keys=True))
                return 0

        protocol_sha = hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()
        names = [name for name in args.arms.split(",") if name]
        arms = {}
        build_info = {}
        for name in names:
            try:
                arm = build_arm(name, corpus, work, extension)
            except BaselineError as exc:
                build_info[name] = {"blocked": str(exc)}
                continue
            started = time.perf_counter()
            try:
                arm.build()
            except BaselineError as exc:
                build_info[name] = {"blocked": str(exc)}
                arm.close()
                continue
            build_info[name] = {
                "build_seconds": time.perf_counter() - started,
                "storage": arm.storage(),
            }
            arms[name] = arm

        for name in list(arms):
            probe = build_probe(name, args.corpus)
            if "blocked" in probe:
                build_info[name].setdefault("probe_notes", probe["blocked"])
            else:
                build_info[name]["peak_rss_kb"] = probe["peak_rss_kb"]
                build_info[name]["build_seconds_probe"] = probe["build_seconds"]

        report = measure(corpus, arms, args.repeats, args.seed, protocol_sha)
        for name, info in build_info.items():
            report["arms"].setdefault(name, {})["build"] = info
        for name, arm in arms.items():
            report["arms"][name]["storage"] = arm.storage()
        for name in report["arms"]:
            timings = report["arms"][name]
            if isinstance(timings, dict) and timings.get("blocks"):
                flat = [value for block in timings["blocks"] for value in block]
                timings["percentiles_ns"] = percentiles(flat)
                timings["block_totals_ns"] = timings.pop("totals")
        report["peak_rss_kb_process"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        summary = {
            name: {
                "median_block_ms": round(statistics.median(report["arms"][name]["block_totals_ns"]) / 1e6, 2),
                "p50_ms": round(report["arms"][name]["percentiles_ns"]["p50"] / 1e6, 3),
                "durable_bytes": report["arms"][name]["storage"]["durable_bytes"],
            }
            for name in arms
        }
        print(json.dumps({"corpus": report["corpus"]["name"], "arms": summary,
                          "answers_checked": report["answers_checked"]}, indent=2, sort_keys=True))
        return 0
    finally:
        for arm in locals().get("arms", {}).values():
            try:
                arm.close()
            except Exception:
                pass
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
