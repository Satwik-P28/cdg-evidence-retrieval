#!/usr/bin/env python3
"""Feature-equivalent arms on a frozen cohort family.

This is the cohort-bound counterpart of ``equiv_run.py``.  It builds CDG,
native FTS5 and the R300 gap cursor over exactly the same pinned revisions and
source store, validates counts and byte spans against the independent oracle,
then measures paired blocks in randomized arm order.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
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


def run(family: str, cohort: Path, blocks: int, seed: int, codec: str) -> dict:
    corpus = cohort_module.load_frozen(family, cohort)
    active = set(corpus.active)
    with tempfile.TemporaryDirectory(prefix=f"cdg-equiv-{family}-") as temporary:
        root = Path(temporary)
        arms = {}
        builds = {}
        for name in ARMS:
            started = time.perf_counter_ns()
            arms[name] = open_arm(name, corpus, root, build=True, span_codec_name=codec)
            builds[name] = (time.perf_counter_ns() - started) / 1e6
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
                for name, arm in arms.items():
                    counts = arm.count(phrase, tokens)
                    if counts != expected:
                        failures.append({"arm": name, "query": phrase, "kind": "count", "got": counts, "expected": expected})
                    matches = arm.matches(phrase, tokens)
                    got_spans = {key: tuple(sorted(value)) for key, value in matches.items() if value}
                    if got_spans != expected_spans:
                        failures.append({"arm": name, "query": phrase, "kind": "spans"})
                    checked += 1
            rng = random.Random(seed)
            timings = {name: [] for name in ARMS}
            for _ in range(blocks):
                order = list(ARMS)
                rng.shuffle(order)
                for name in order:
                    arm = arms[name]
                    for phrase in corpus.queries:
                        tokens = tokenizer.tokenize_phrase(phrase)
                        started = time.perf_counter_ns()
                        arm.count(phrase, tokens)
                        timings[name].append((time.perf_counter_ns() - started) / 1e6)
            storage = {name: arms[name].storage() for name in ARMS}
            medians = {name: statistics.median(timings[name]) for name in ARMS}
            fastest = min(ARMS, key=lambda name: medians[name])
            for name in ARMS:
                timings[name] = {
                    "p50_ms": medians[name],
                    "mean_ms": statistics.fmean(timings[name]),
                    "speedup_vs_fastest": medians[fastest] / medians[name],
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
                "build_ms": builds,
                "validation": {"checked": checked, "failures": failures},
                "timings": timings,
                "storage": storage,
                "fastest": fastest,
            }
        finally:
            for arm in arms.values():
                arm.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", default="bips")
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--blocks", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--codec", default="bitpacked")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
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
