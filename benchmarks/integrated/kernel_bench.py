#!/usr/bin/env python3
"""Paired micro-benchmark of typed endpoint kernels on real alignment rows.

Rows come from the same corpora as the integrated benchmark: every equal run
between a reference revision and a later revision contributes an interval, so
the endpoint row is the exact copied-region representation a query would build.
Occurrence lists are the reference phrase starts for phrases sampled from the
reference.  Synthetic rows cover cardinality regimes and signed coefficients the
small real corpus does not reach.

Preparation cost is charged in the primary regime (``prepare_and_count``); the
secondary regime reuses prepared rows to expose the asymptotic difference.
Validation instances select the baseline and candidate; confirmation instances
are measured only after the selection is frozen.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import corpus as corpus_module  # noqa: E402
from cdg.kernels import KERNELS, EndpointRow, reference_count  # noqa: E402
from cdg.temporal import Alignment  # noqa: E402

ARMS = ("endpoint_major", "prepared_endpoint", "sweep", "occurrence_major", "hybrid", "hybrid_weighted")
BASELINES = ("endpoint_major", "prepared_endpoint")
CANDIDATES = ("sweep", "occurrence_major", "hybrid", "hybrid_weighted")
PASSES = 20


def starts(sequence, phrase):
    length = len(phrase)
    return tuple(
        index
        for index in range(max(0, len(sequence) - length + 1))
        if tuple(sequence[index : index + length]) == tuple(phrase)
    )


def real_instances(corpus, rng):
    instances = []
    for document_id in dict.fromkeys(revision.document_id for revision in corpus.revisions):
        revisions = [revision for revision in corpus.revisions if revision.document_id == document_id]
        reference = revisions[0]
        for revision in revisions[1:]:
            alignment = Alignment.from_tokens(reference.tokens, revision.tokens)
            for length in (1, 2, 3, 4, 8):
                row = alignment.endpoints_for(length)
                if not row.endpoints or len(reference.tokens) < length:
                    continue
                for _ in range(2):
                    start = rng.randrange(len(reference.tokens) - length + 1)
                    phrase = reference.tokens[start : start + length]
                    occurrences = starts(reference.tokens, phrase)
                    instances.append(
                        {
                            "row": row,
                            "alignment": alignment,
                            "length": length,
                            "occurrences": occurrences,
                            "phrase_length": length,
                            "source": "real",
                            "revision": f"{document_id}/{revision.revision_id}",
                        }
                    )
    return instances


def synthetic_instances(rng, count=80):
    instances = []
    for _ in range(count):
        endpoints = rng.choice((1, 2, 4, 8, 16, 32, 64, 128, 200))
        occurrences = rng.choice((0, 1, 2, 4, 8, 16, 32, 64, 128, 256))
        points = sorted(rng.sample(range(0, 1200), min(endpoints, 1200)))
        coefficients = [rng.choice((-2, -1, 1, 2)) for _ in points]
        row = EndpointRow(tuple(points), tuple(coefficients))
        occurrence_list = tuple(sorted(rng.choices(range(0, 1200), k=occurrences)))
        instances.append(
            {
                "row": row,
                "occurrences": occurrence_list,
                "phrase_length": 1,
                "source": "synthetic",
                "revision": "synthetic",
            }
        )
    return instances


def measure(instances, repeats, seed, regime):
    rng = random.Random(seed)
    expected = [reference_count(item["row"], item["occurrences"]) for item in instances]
    prepared: dict[str, list] = {}
    if regime == "count_only":
        for arm in ARMS:
            kernel = KERNELS[arm]
            prepared[arm] = [kernel.prepare(item["row"]) for item in instances]
    totals = {arm: [] for arm in ARMS}
    for _block in range(repeats):
        order = list(ARMS)
        rng.shuffle(order)
        for arm in order:
            kernel = KERNELS[arm]
            started = time.perf_counter_ns()
            answers = []
            for _pass in range(PASSES):
                if regime == "prepare_and_count":
                    for item in instances:
                        # Charge what the engine actually does per query: build the
                        # endpoint row from the alignment, then prepare it.  Rows
                        # supplied whole (synthetic instances) are prepared only.
                        if "alignment" in item:
                            row = item["alignment"].endpoints_for(item["length"])
                        else:
                            row = item["row"]
                        answers.append(kernel.count(kernel.prepare(row), item["occurrences"]))
                else:
                    for index, item in enumerate(instances):
                        answers.append(kernel.count(prepared[arm][index], item["occurrences"]))
            elapsed = time.perf_counter_ns() - started
            if answers != expected * PASSES:
                mismatch = next(
                    index for index, value in enumerate(answers) if value != expected[index % len(expected)]
                )
                raise AssertionError(f"{arm} mismatch at instance {mismatch % len(instances)}")
            totals[arm].append(elapsed)
    calls = len(instances) * PASSES
    return totals, calls


def bootstrap_interval(values, seed=20261203, resamples=10000):
    rng = random.Random(seed)
    medians = sorted(statistics.median([rng.choice(values) for _ in values]) for _ in range(resamples))
    return medians[int(0.025 * len(medians))], medians[min(len(medians) - 1, int(0.975 * len(medians)))]


def run(corpus_name: str, repeats: int, seed: int):
    corpus = corpus_module.load(corpus_name)
    rng = random.Random(seed)
    instances = real_instances(corpus, rng) + synthetic_instances(rng)
    if len(instances) < 20:
        raise SystemExit("insufficient instances")
    # Preregistered split: odd indices validate, even indices confirm.
    validation = [item for index, item in enumerate(instances) if index % 2 == 1]
    confirmation = [item for index, item in enumerate(instances) if index % 2 == 0]

    report = {
        "campaign": "CDG-FB-001",
        "corpus": corpus_module.describe(corpus),
        "instances": len(instances),
        "real_instances": sum(1 for item in instances if item["source"] == "real"),
        "synthetic_instances": sum(1 for item in instances if item["source"] == "synthetic"),
        "mean_endpoints": statistics.mean(len(item["row"]) for item in instances),
        "mean_occurrences": statistics.mean(len(item["occurrences"]) for item in instances),
        "repeats": repeats,
        "seed": seed,
        "passes": PASSES,
        "preparation_scope": "real instances rebuild EndpointRow via Alignment.endpoints_for per query; synthetic rows are prepared only",
        "regimes": {},
    }

    for regime in ("prepare_and_count", "count_only"):
        validation_totals, validation_calls = measure(validation, repeats, seed, regime)
        validation_medians = {
            arm: statistics.median(validation_totals[arm]) / validation_calls for arm in ARMS
        }
        baseline = min(BASELINES, key=lambda arm: (validation_medians[arm], arm))
        candidate = min(CANDIDATES, key=lambda arm: (validation_medians[arm], arm))
        confirmation_totals, confirmation_calls = measure(confirmation, repeats, seed + 1, regime)
        ratios = [
            base / cand
            for base, cand in zip(confirmation_totals[baseline], confirmation_totals[candidate])
        ]
        median_ratio = statistics.median(ratios)
        wins = sum(1 for ratio in ratios if ratio > 1.0)
        low, high = bootstrap_interval(ratios)
        report["regimes"][regime] = {
            "validation_ns_per_call": validation_medians,
            "selected_baseline": baseline,
            "selected_candidate": candidate,
            "confirmation_block_ratios": ratios,
            "paired_median_ratio": median_ratio,
            "bootstrap_95": [low, high],
            "wins": wins,
            "blocks": len(ratios),
            "screen_pass": median_ratio >= 1.10 and wins >= 8,
            "arm_ns_per_call": {
                arm: statistics.median(confirmation_totals[arm]) / confirmation_calls for arm in ARMS
            },
            "arm_wins_vs_baseline": {
                arm: sum(
                    1
                    for base, value in zip(confirmation_totals[baseline], confirmation_totals[arm])
                    if base / value > 1.0
                )
                for arm in ARMS
            },
            "arm_median_ratio_vs_baseline": {
                arm: statistics.median(
                    [
                        base / value
                        for base, value in zip(confirmation_totals[baseline], confirmation_totals[arm])
                    ]
                )
                for arm in ARMS
            },
        }
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="real_git")
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run(args.corpus, args.repeats, args.seed)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps(
        {
            regime: {
                key: report["regimes"][regime][key]
                for key in ("selected_baseline", "selected_candidate", "paired_median_ratio", "wins", "screen_pass")
            }
            for regime in report["regimes"]
        },
        indent=2,
        sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
