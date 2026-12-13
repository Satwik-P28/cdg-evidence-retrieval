#!/usr/bin/env python3
"""Feature-equivalent arms on a frozen cohort family.

This is the cohort-bound counterpart of ``equiv_run.py``.  It builds CDG,
native FTS5 and the R300 gap cursor over exactly the same pinned revisions and
source store, validates counts and byte spans against the independent oracle,
then measures each arm in its own subprocess with a randomized query order per block.

The only timed operation is ``arm.count(phrase, tokens)`` on the active scope.
Counts and byte spans are validated before timing, but span delivery, historical
retrieval, update and receipt generation are never timed here.  Every speed
figure from this harness is an active-scope phrase-count latency, not end-to-end
retrieval.  Arms run one after another (the outer loop finishes each subprocess
before the next starts), so block-index pairing does not control machine drift.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import cohort as cohort_module  # noqa: E402
import cdg.oracle as oracle  # noqa: E402
from cdg import tokenizer  # noqa: E402
from equiv_arms import open_arm  # noqa: E402

DEFAULT_COHORT = ROOT / "research" / "campaigns" / "freebuff-cdg-003" / "cohort.json"
ARMS = ("cdg", "fts5", "gap")


def worker(spec: dict) -> dict:
    family = spec["family"]
    corpus = cohort_module.load_frozen(family, Path(spec["cohort"]))
    active = set(corpus.active)
    arm_name = spec["arm"]
    codec = spec["codec"]
    blocks = int(spec["blocks"])
    seed = int(spec["seed"])
    with tempfile.TemporaryDirectory(prefix=f"cdg-equiv-{family}-{arm_name}-") as temporary:
        root = Path(temporary)
        started = time.perf_counter_ns()
        arm = open_arm(arm_name, corpus, root, build=True, span_codec_name=codec)
        build_ms = (time.perf_counter_ns() - started) / 1e6
        try:
            failures = []
            checked = 0
            for phrase in corpus.queries:
                tokens = tokenizer.tokenize_phrase(phrase)
                expected = {
                    revision.key: oracle.count_occurrences(revision.tokens, tokens)
                    for revision in corpus.revisions
                    if revision.key in active
                }
                expected = {key: value for key, value in expected.items() if value}
                expected_spans = {
                    revision.key: tuple(oracle.spans(tokenizer.tokenize(revision.source), tokens))
                    for revision in corpus.revisions
                    if revision.key in active
                }
                expected_spans = {key: value for key, value in expected_spans.items() if value}
                counts = arm.count(phrase, tokens)
                if counts != expected:
                    failures.append({"query": phrase, "kind": "count"})
                matches = arm.matches(phrase, tokens)
                got_spans = {key: tuple(sorted(value)) for key, value in matches.items() if value}
                if got_spans != expected_spans:
                    failures.append({"query": phrase, "kind": "spans"})
                checked += 1
            rng = random.Random(seed)
            timings = []
            block_totals = []
            for _ in range(blocks):
                order = list(corpus.queries)
                rng.shuffle(order)
                block_total = 0.0
                for phrase in order:
                    tokens = tokenizer.tokenize_phrase(phrase)
                    started = time.perf_counter_ns()
                    arm.count(phrase, tokens)
                    elapsed = (time.perf_counter_ns() - started) / 1e6
                    timings.append(elapsed)
                    block_total += elapsed
                block_totals.append(block_total)
            storage = arm.storage()
            return {
                "arm": arm_name,
                "build_ms": build_ms,
                "validation": {"checked": checked, "failures": failures},
                "timings": timings,
                "block_totals_ms": block_totals,
                "storage": storage,
            }
        finally:
            arm.close()


def run(family: str, cohort: Path, blocks: int, seed: int, codec: str) -> dict:
    corpus = cohort_module.load_frozen(family, cohort)
    results = {}
    for arm in ARMS:
        completed = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--worker",
                json.dumps(
                    {
                        "family": family,
                        "cohort": str(cohort),
                        "arm": arm,
                        "codec": codec,
                        "blocks": blocks,
                        "seed": seed,
                    }
                ),
            ],
            capture_output=True,
            text=True,
            timeout=900,
            env={**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{HERE}"},
        )
        if completed.returncode != 0:
            raise RuntimeError(
                f"{family}/{arm} failed: {completed.stderr.strip().splitlines()[-6:]}"
            )
        results[arm] = json.loads(completed.stdout.strip().splitlines()[-1])
    medians = {arm: statistics.median(results[arm]["timings"]) for arm in ARMS}
    fastest = min(ARMS, key=lambda name: medians[name])
    timings = {}
    for arm in ARMS:
        timings[arm] = {
            "p50_ms": medians[arm],
            "mean_ms": statistics.fmean(results[arm]["timings"]),
            "block_totals_ms": results[arm]["block_totals_ms"],
            "speedup_vs_fastest": medians[fastest] / medians[arm],
        }
    return {
        "family": family,
        "corpus": {
            "revisions": len(corpus.revisions),
            "active": len(corpus.active),
            "queries": len(corpus.queries),
            "tokens": sum(len(revision.tokens) for revision in corpus.revisions),
        },
        "codec": codec,
        "build_ms": {arm: results[arm]["build_ms"] for arm in ARMS},
        "validation": {
            "checked": sum(results[arm]["validation"]["checked"] for arm in ARMS),
            "failures": [
                {"arm": arm, **failure}
                for arm in ARMS
                for failure in results[arm]["validation"]["failures"]
            ],
        },
        "timings": timings,
        "storage": {arm: results[arm]["storage"] for arm in ARMS},
        "fastest": fastest,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", default="bips")
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--blocks", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--codec", default="bitpacked")
    parser.add_argument("--worker", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.worker:
        print(json.dumps(worker(json.loads(args.worker)), sort_keys=True))
        return 0
    report = {"campaign": "CDG-FB-003", "cohort": str(args.cohort), "families": {}}
    failed = False
    for family in [name for name in args.families.split(",") if name]:
        try:
            report["families"][family] = run(family, args.cohort, args.blocks, args.seed, args.codec)
            result = report["families"][family]
            for name in ARMS:
                print(
                    f"{family:8s} {name:5s} p50={result['timings'][name]['p50_ms']:.4f} ms "
                    f"storage={result['storage'][name]['durable_bytes']}",
                    file=sys.stderr,
                )
            if result["validation"]["failures"]:
                failed = True
                print(f"{family}: {len(result['validation']['failures'])} failures", file=sys.stderr)
        except Exception as exc:
            report["families"][family] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"{family}: {exc}", file=sys.stderr)
            failed = True
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
