#!/usr/bin/env python3
"""Isolated per-arm measurement harness for CDG-FB-003.

Every arm is built, exercised and measured in its own Python process.  The
parent never shares a decoded frame, cache or high-water RSS mark between arms.
Each worker reports:

* build, incremental-update and reopen seconds;
* peak RSS (``getrusage``), steady RSS (``/proc/self/status``) and a sampled
  peak temporary-disk footprint;
* complete durable bytes and component accounting;
* per-query count latencies, p50/p95/p99 and paired block totals;
* query-cache and reference-cache hits, entries and accounted bytes;
* exactness checks against :mod:`cdg.oracle` for active and all-history scopes.

Warm runs reuse the process's decoded caches.  ``--cold`` calls
``posix_fadvise(DONTNEED)`` on every engine file before each block, which drops
the page cache for those files where the filesystem honours it; it is reported
as ``fadvise_cold`` rather than claimed as a privileged global cache flush.

Usage::

    PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
      benchmarks/integrated/isolated.py --families dev_docs,bips \
      --cohort research/campaigns/freebuff-cdg-003/cohort.json \
      --configs positional,compact,adaptive --blocks 5 \
      --out research/campaigns/freebuff-cdg-003/isolated.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

DEFAULT_COHORT = ROOT / "research" / "campaigns" / "freebuff-cdg-003" / "cohort.json"
CONFIGS = {
    "positional": {},
    "additive": {"shared_index": True},
    "compact": {"shared_index": True, "compact_shared": True},
    "adaptive": {"shared_index": True, "compact_shared": True, "compact_threshold": 0.10},
    "analytic": {
        "shared_index": True,
        "compact_shared": True,
        "representation_policy": "analytic",
    },
    "compact_cached": {
        "shared_index": True,
        "compact_shared": True,
        "query_cache": True,
    },
}


def _percentiles(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)
    out = {}
    for point in (50, 95, 99):
        index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
        out[f"p{point}"] = ordered[index]
    out["mean"] = statistics.fmean(values)
    return out


def _status_kb(key: str) -> int:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except FileNotFoundError:
                pass
    return total


class DiskSampler:
    """Poll the engine directory while a phase runs; report its high-water size."""

    def __init__(self, root: Path, interval: float = 0.002):
        self.root = root
        self.interval = interval
        self.peak = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, _dir_bytes(self.root))
            self._stop.wait(self.interval)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=2)
        self.peak = max(self.peak, _dir_bytes(self.root))


def _fadvise(root: Path) -> int:
    count = 0
    if not hasattr(os, "posix_fadvise"):
        return 0
    for item in root.rglob("*"):
        if not item.is_file():
            continue
        try:
            fd = os.open(item, os.O_RDONLY)
            try:
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                count += 1
            finally:
                os.close(fd)
        except OSError:
            continue
    return count


def _load_corpus(family: str, cohort: Path):
    import cohort as cohort_module

    return cohort_module.load_frozen(family, cohort)


def _expected(corpus) -> dict[str, dict[tuple[str, str], int]]:
    import cdg.oracle as oracle
    from cdg import tokenizer

    out = {}
    for phrase in corpus.queries:
        tokens = tokenizer.tokenize_phrase(phrase)
        out[phrase] = {
            revision.key: count
            for revision in corpus.revisions
            if (count := oracle.count_occurrences(revision.tokens, tokens))
        }
    return out


def worker(spec: Mapping[str, Any]) -> dict[str, Any]:
    from cdg import Engine, Scope, tokenizer

    family = spec["family"]
    corpus = _load_corpus(family, Path(spec["cohort"]))
    kwargs = dict(spec.get("engine", {}))
    blocks = int(spec.get("blocks", 5))
    seed = int(spec.get("seed", 20261203))
    cold = bool(spec.get("cold", False))
    directory = Path(tempfile.mkdtemp(prefix=f"cdg-isolated-{family}-"))
    root = directory / "engine"
    try:
        with DiskSampler(root) as disk:
            started = time.perf_counter_ns()
            engine = Engine(root, write=True, **kwargs)
            for revision in corpus.revisions:
                engine.add_revision(revision.document_id, revision.revision_id, revision.source)
            engine.commit_generation()
            build_ms = (time.perf_counter_ns() - started) / 1e6
        build_peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

        engine.close()
        started = time.perf_counter_ns()
        engine = Engine(root, write=False, **{
            key: value for key, value in kwargs.items() if key in ("query_cache", "reference_cache")
        })
        reopen_ms = (time.perf_counter_ns() - started) / 1e6

        expected_all = _expected(corpus)
        active_keys = set(corpus.active)
        expected_active = {
            phrase: {key: count for key, count in counts.items() if key in active_keys}
            for phrase, counts in expected_all.items()
        }
        checked = 0
        for scope, expected in ((Scope.active(), expected_active), (Scope.all_history(), expected_all)):
            for phrase in corpus.queries:
                result = engine.count_phrase(
                    phrase, scope, strategy="shared" if kwargs.get("shared_index") else "positional"
                )
                got = {(entry.document_id, entry.revision_id): entry.count for entry in result.entries}
                if got != expected[phrase]:
                    raise AssertionError(f"{family} {phrase!r} mismatch: {got} != {expected[phrase]}")
                checked += 1

        for phrase in corpus.queries[: min(5, len(corpus.queries))]:
            engine.count_phrase(phrase, Scope.active(), strategy="shared" if kwargs.get("shared_index") else "positional")

        rng = random.Random(seed)
        samples: dict[str, list[float]] = {}
        block_totals: list[float] = []
        fadvised = 0
        for block in range(blocks):
            if cold:
                fadvised += _fadvise(root)
            order = list(corpus.queries)
            rng.shuffle(order)
            block_total = 0.0
            for phrase in order:
                started = time.perf_counter_ns()
                engine.count_phrase(
                    phrase,
                    Scope.active(),
                    strategy="shared" if kwargs.get("shared_index") else "positional",
                )
                elapsed = (time.perf_counter_ns() - started) / 1e6
                samples.setdefault(phrase, []).append(elapsed)
                block_total += elapsed
            block_totals.append(block_total)

        # RSS is sampled after the timed workload, not just after build.
        peak_rss = max(build_peak_rss, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        steady_rss = _status_kb("VmRSS")

        # Incremental update is measured after query timing so it cannot alter
        # the measured query workload.
        stats = engine.storage_stats()
        engine.close()
        started = time.perf_counter_ns()
        writer = Engine(root, write=True, **{
            key: value for key, value in kwargs.items() if key in (
                "shared_index", "compact_shared", "compact_threshold", "representation_policy",
                "representation_model", "representation_shadow_price", "query_cache", "reference_cache",
            )
        })
        writer.add_revision("bench:update", "r1", b"cdg benchmark incremental update revision")
        writer.commit_generation()
        update_ms = (time.perf_counter_ns() - started) / 1e6
        after_update = writer.storage_stats()
        writer.close()
        report = {
            "family": family,
            "engine": kwargs,
            "cold": cold,
            "fadvised_files": fadvised,
            "blocks": blocks,
            "build_ms": build_ms,
            "reopen_ms": reopen_ms,
            "update_ms": update_ms,
            "update_revision_tokens": len(tokenizer.tokenize_phrase("cdg benchmark incremental update revision")),
            "peak_rss_kb": peak_rss,
            "steady_rss_kb": steady_rss,
            "peak_temp_bytes": disk.peak,
            "durable_bytes": stats.durable_bytes,
            "after_update_durable_bytes": after_update.durable_bytes,
            "components": dict(stats.components),
            "answers_checked": checked,
            "samples_ms": samples,
            "block_totals_ms": block_totals,
            "percentiles_ms": _percentiles([value for values in samples.values() for value in values]),
            "query_cache": engine.cache_stats(),
            "reference_cache": engine.reference_cache_stats(),
            "corpus": {
                "revisions": len(corpus.revisions),
                "active": len(corpus.active),
                "queries": len(corpus.queries),
                "tokens": sum(len(revision.tokens) for revision in corpus.revisions),
                "source_bytes": sum(len(revision.source) for revision in corpus.revisions),
            },
        }
        engine.close()
        return report
    finally:
        import shutil

        shutil.rmtree(directory, ignore_errors=True)


def _bootstrap_ci(values: Sequence[float], seed: int = 20261203, resamples: int = 10000):
    rng = random.Random(seed)
    medians = []
    for _ in range(resamples):
        medians.append(statistics.median(rng.choice(values) for _ in range(len(values))))
    medians.sort()
    return medians[int(0.025 * len(medians))], medians[int(0.975 * len(medians)) - 1]


def run_arm(spec: Mapping[str, Any]) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--worker", json.dumps(spec)],
        capture_output=True,
        text=True,
        timeout=900,
        env={**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{HERE}"},
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"arm {spec['name']} failed: {completed.stderr.strip().splitlines()[-5:]}"
        )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def compare(reports: Mapping[str, dict], baseline: str) -> dict:
    base = reports[baseline]
    out = {}
    base_blocks = base["block_totals_ms"]
    for name, report in reports.items():
        blocks = report["block_totals_ms"]
        ratios = [left / right for left, right in zip(base_blocks, blocks)]
        low, high = _bootstrap_ci(ratios)
        out[name] = {
            "baseline_speedup": statistics.median(ratios),
            "bootstrap_95": [low, high],
            "wins": sum(1 for ratio in ratios if ratio > 1),
            "blocks": len(ratios),
            "storage_ratio_vs_baseline": report["durable_bytes"] / base["durable_bytes"],
            "storage_reduction": 1.0 - report["durable_bytes"] / base["durable_bytes"],
            "ratio_blocks": ratios,
        }
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--families", default="dev_docs,bips")
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--configs", default="positional,compact,adaptive")
    parser.add_argument("--blocks", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--cold", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.worker:
        print(json.dumps(worker(json.loads(args.worker)), sort_keys=True))
        return 0

    configs = [name for name in args.configs.split(",") if name]
    report: dict[str, Any] = {
        "campaign": "CDG-FB-003",
        "cohort": str(args.cohort),
        "blocks": args.blocks,
        "seed": args.seed,
        "cold": args.cold,
        "families": {},
    }
    failed = False
    for family in [name for name in args.families.split(",") if name]:
        reports = {}
        for name in configs:
            if name not in CONFIGS:
                raise SystemExit(f"unknown config {name}")
            spec = {
                "name": name,
                "family": family,
                "cohort": str(args.cohort),
                "engine": CONFIGS[name],
                "blocks": args.blocks,
                "seed": args.seed,
                "cold": args.cold,
            }
            try:
                reports[name] = run_arm(spec)
                print(
                    f"{family:8s} {name:16s} p50={reports[name]['percentiles_ms']['p50']:.4f} ms "
                    f"durable={reports[name]['durable_bytes']} peak_rss={reports[name]['peak_rss_kb']} kB",
                    file=sys.stderr,
                )
            except Exception as exc:
                reports[name] = {"error": f"{type(exc).__name__}: {exc}"}
                print(f"{family}: {name}: {exc}", file=sys.stderr)
                failed = True
        report["families"][family] = {
            "arms": reports,
            "comparisons": compare(
                {name: value for name, value in reports.items() if "error" not in value},
                "positional",
            )
            if "positional" in reports and "error" not in reports["positional"]
            else {},
        }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
