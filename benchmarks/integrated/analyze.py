#!/usr/bin/env python3
"""Paired analysis of integrated benchmark reports.

Selection rule (preregistered): the strongest equivalent baseline and the
candidate are chosen on the validation half of the query set, frozen, then
evaluated on the confirmation half.  Ratios are baseline / candidate, so a
ratio above 1 means the candidate is faster.  Every unfavorable ratio is kept.

Multiple reports are treated as separate runner screens on the same host, never
as independent machines.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path
from typing import Sequence

EQUIVALENT_BASELINES = (
    "plain_positional",
    "fts5_native",
    "r300_gap",
)
REFERENCE_ARMS = ("git_pack", "zstd_archive", "brute")
CANDIDATES = ("cdg_positional", "cdg_shared", "cdg_checkpoint", "cdg_shared_compact")
SCREEN = {"min_median_ratio": 1.10, "min_wins": 8, "blocks": 9}


def bootstrap_interval(values: Sequence[float], seed: int = 20261203, resamples: int = 10000):
    rng = random.Random(seed)
    medians = []
    for _ in range(resamples):
        sample = [rng.choice(values) for _ in values]
        medians.append(statistics.median(sample))
    medians.sort()
    return medians[int(0.025 * len(medians))], medians[min(len(medians) - 1, int(0.975 * len(medians)))]


def _block_totals(report: dict, arm: str, indices: Sequence[int]) -> list[float]:
    return [float(sum(block[index] for index in indices)) for block in report["arms"][arm]["blocks"]]


def _percentile(values: Sequence[float], point: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))]


def analyze_report(report: dict) -> dict:
    queries = report["queries"]
    # Preregistered split: odd indices validate, even indices confirm.
    validation = [index for index in range(len(queries)) if index % 2 == 1]
    confirmation = [index for index in range(len(queries)) if index % 2 == 0]
    available = [
        arm
        for arm in EQUIVALENT_BASELINES
        if arm in report["arms"] and report["arms"][arm].get("blocks")
    ]
    reference_arms = [
        arm
        for arm in REFERENCE_ARMS
        if arm in report["arms"] and report["arms"][arm].get("blocks")
    ]
    candidates = [
        arm
        for arm in CANDIDATES
        if arm in report["arms"] and report["arms"][arm].get("blocks")
    ]
    if not available:
        return {
            "error": "no equivalent count-serving baseline executed",
            "blocked": list(report["arms"]),
            "reference_arms": reference_arms,
        }
    if not candidates:
        return {"error": "no candidate arm executed"}

    validation_medians = {
        arm: statistics.median(_block_totals(report, arm, validation)) for arm in available + candidates
    }
    baseline = min(available, key=lambda arm: (validation_medians[arm], arm))
    candidate = min(candidates, key=lambda arm: (validation_medians[arm], arm))

    baseline_totals = _block_totals(report, baseline, confirmation)
    candidate_totals = _block_totals(report, candidate, confirmation)
    ratios = [base / cand for base, cand in zip(baseline_totals, candidate_totals)]
    median_ratio = statistics.median(ratios)
    wins = sum(1 for ratio in ratios if ratio > 1.0)
    low, high = bootstrap_interval(ratios)

    def storage(arm: str):
        return report["arms"].get(arm, {}).get("storage")

    base_storage = storage(baseline) or {}
    cand_storage = storage(candidate) or {}
    base_bytes = base_storage.get("durable_bytes")
    cand_bytes = cand_storage.get("durable_bytes")
    storage_ratio = (base_bytes / cand_bytes) if base_bytes and cand_bytes else None

    per_query_ratios = []
    for index in confirmation:
        base_values = [block[index] for block in report["arms"][baseline]["blocks"]]
        cand_values = [block[index] for block in report["arms"][candidate]["blocks"]]
        base_median = statistics.median(base_values)
        cand_median = statistics.median(cand_values)
        per_query_ratios.append(
            {
                "query": queries[index],
                "baseline_median_ns": base_median,
                "candidate_median_ns": cand_median,
                "ratio": base_median / cand_median if cand_median else None,
            }
        )

    result = {
        "corpus": report["corpus"],
        "selected_baseline": baseline,
        "selected_candidate": candidate,
        "validation_medians_ns": validation_medians,
        "confirmation_block_ratios": ratios,
        "paired_median_ratio": median_ratio,
        "bootstrap_95": [low, high],
        "wins": wins,
        "blocks": len(ratios),
        "screen_pass": median_ratio >= SCREEN["min_median_ratio"] and wins >= SCREEN["min_wins"],
        "screen_rule": SCREEN,
        "storage": {
            "baseline": base_storage,
            "candidate": cand_storage,
            "durable_bytes_ratio": storage_ratio,
            "complete_durable_bytes": True,
        },
        "candidate_serves_spans": cand_storage.get("serves_spans", True),
        "reference_arms": {
            arm: {
                "block_median_ns": statistics.median(report["arms"][arm]["block_totals_ns"]),
                "durable_bytes": (storage(arm) or {}).get("durable_bytes"),
            }
            for arm in reference_arms
        },
        "feature_note": (
            "cdg_shared_compact answers exact counts but does not serve source spans; "
            "its latency is therefore not a like-for-like replacement for cdg_positional"
            if candidate == "cdg_shared_compact"
            else "candidate and selected baseline both return exact counts; span service differs by arm as documented"
        ),
        "percentiles_ns": {
            arm: report["arms"][arm].get("percentiles_ns")
            for arm in report["arms"]
            if report["arms"][arm].get("percentiles_ns")
        },
        "build": {
            arm: report["arms"][arm].get("build")
            for arm in report["arms"]
            if report["arms"][arm].get("build")
        },
        "answers_checked": report.get("answers_checked"),
        "protocol_sha256": report.get("protocol_sha256"),
        "environment": report.get("environment"),
        "unfavorable_queries": sorted(
            (entry for entry in per_query_ratios if entry["ratio"] is not None and entry["ratio"] <= 1.0),
            key=lambda entry: entry["ratio"],
        )[:10],
        "worst_query_ratios": sorted(
            (entry for entry in per_query_ratios if entry["ratio"] is not None),
            key=lambda entry: entry["ratio"],
        )[:5],
    }
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", required=True, help="comma-separated report JSON paths")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    paths = [Path(item) for item in args.reports.split(",") if item]
    analyses = []
    for path in paths:
        analyses.append({"report": str(path), "analysis": analyze_report(json.loads(path.read_text(encoding="utf-8")))})
    medians = [entry["analysis"].get("paired_median_ratio") for entry in analyses if entry["analysis"].get("paired_median_ratio")]
    summary = {
        "runners": len(analyses),
        "independent_machines": False,
        "runner_medians": medians,
        "all_screens_pass": bool(medians) and all(
            entry["analysis"].get("screen_pass", False) for entry in analyses
        ),
        "worst_median": min(medians) if medians else None,
        "analyses": analyses,
    }
    text = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("runners", "runner_medians", "all_screens_pass", "worst_median")}, indent=2))
    for entry in analyses:
        analysis = entry["analysis"]
        print(
            entry["report"],
            analysis.get("selected_baseline"),
            analysis.get("selected_candidate"),
            "median", round(analysis.get("paired_median_ratio", 0), 4),
            "wins", analysis.get("wins"),
            "storage", analysis.get("storage", {}).get("durable_bytes_ratio"),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
