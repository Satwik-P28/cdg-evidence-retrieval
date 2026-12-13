#!/usr/bin/env python3
"""Aggregate several ``profile_cost.py`` runs into the numbers the report cites.

Each argument is one *process* (its own ``profile.json``) containing
``--repeat`` measurement passes.  Every headline figure is a median across all
passes, with the observed minimum and maximum kept next to it, so a single
scheduling stall cannot move a share and is still visible in the spread.

Usage:
    python3 research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-1.json
    python3 research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-2.json
    python3 research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-3.json
    python3 research/cdg-exp-001/summarize.py research/cdg-exp-001/results/profile-*.json
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def spread(values):
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if not argv:
        argv = [str(path) for path in sorted((HERE / "results").glob("profile-*.json"))]
    runs = [json.loads(Path(path).read_text(encoding="utf-8")) for path in argv]
    if not runs:
        raise SystemExit("no profile files given")

    passes = [single for run in runs for single in run["runs"]]
    first = runs[0]

    public_p50 = [single["public"]["p50_us"] for single in passes]
    block_p50 = [value for single in passes for value in single["public"]["block_p50_us"]]
    block_total = [
        value for single in passes for value in single["public"]["block_total_ms"]
    ]
    overhead = [single["instrumentation_overhead_us"] for single in passes]

    names = list(passes[0]["segments"])
    segments = {}
    for name in names:
        segments[name] = {
            "mean_us_per_query": spread(
                [single["segments"][name]["mean_us_per_query"] for single in passes]
            ),
            "share_of_public_p50": spread(
                [single["segments"][name]["share_of_public_p50"] for single in passes]
            ),
            "share_of_segmented_total": spread(
                [single["segments"][name]["share_of_segmented_total"] for single in passes]
            ),
            "median_per_query_share": spread(
                [single["segments"][name]["median_per_query_share"] for single in passes]
            ),
        }

    headroom = []
    total_p50 = statistics.median(public_p50)
    for name in sorted(names, key=lambda item: -segments[item]["share_of_public_p50"]["median"]):
        headroom.append(
            {
                "part": name,
                "ceiling_us": segments[name]["mean_us_per_query"]["median"],
                "ceiling_share_of_public_p50": segments[name]["share_of_public_p50"]["median"],
                "share_range": [
                    segments[name]["share_of_public_p50"]["min"],
                    segments[name]["share_of_public_p50"]["max"],
                ],
            }
        )

    off_path = {
        "span_reconstruction_us_per_match_call": spread(
            [single["find_matches"]["span_only_us_per_match_call"] for single in passes]
        ),
        "find_matches_p50_us": spread([single["find_matches"]["p50_us"] for single in passes]),
        "cold_frame_decode_us": spread(
            [single["decompression"]["cold_decode_us"] for single in passes]
        ),
        "cold_frame_read_us": spread(
            [single["decompression"]["cold_read_us"] for single in passes]
        ),
        "warm_frame_fetch_us_per_record": spread(
            [
                single["decompression"]["cache_hit_us"] / first["corpus"]["active"]
                for single in passes
            ]
        ),
        "decode_sanity_us": spread(
            [single["decode_sanity"]["decode_mean_us"] for single in passes]
        ),
        "decode_sanity_sha256_us": spread(
            [single["decode_sanity"]["sha256_mean_us"] for single in passes]
        ),
        "receipt_issue_p50_us": spread(
            [single["verification"]["issue_p50_us"] for single in passes]
        ),
        "receipt_verify_p50_us": spread(
            [single["verification"]["verify_p50_us"] for single in passes]
        ),
        "tokenize_us": spread([single["phrase_parts"]["tokenize_mean_us"] for single in passes]),
        "vocab_lookup_us": spread([single["phrase_parts"]["vocab_mean_us"] for single in passes]),
        "alternate_tokenize_us": spread(
            [single["phrase_parts"]["alternate_mean_us"] for single in passes]
        ),
        "alternate_tokenize_p50_us": spread(
            [single["phrase_parts"]["alternate_p50_us"] for single in passes]
        ),
        "alternate_vocab_lookup_us": spread(
            [single["phrase_parts"]["alternate_vocab_mean_us"] for single in passes]
        ),
        "tokenizer_mismatches": sum(
            single["phrase_parts"]["mismatches"] for single in passes
        ),
    }

    summary = {
        "experiment": first["experiment"],
        "commit": first["commit"],
        "input_files": [str(Path(path).name) for path in argv],
        "processes": len(runs),
        "passes": len(passes),
        "corpus": first["corpus"],
        "method": {
            **first["method"],
            "repeats": first["method"]["repeats"],
            "processes": len(runs),
            "passes": len(passes),
        },
        "workload": first["workload"],
        "noise": {
            "public_p50_us": spread(public_p50),
            "public_p50_per_pass": public_p50,
            "public_p50_process_medians": [
                statistics.median([single["public"]["p50_us"] for single in run["runs"]])
                for run in runs
            ],
            "block_p50_us": spread(block_p50),
            "block_total_ms": spread(block_total),
            "instrumentation_overhead_us": spread(overhead),
        },
        "public_p50_us": total_p50,
        "segments": segments,
        "headroom": headroom,
        "off_path": off_path,
        "storage": first["storage"],
        "durations": {"build_ms": first["corpus"]["build_ms"]},
    }
    out = HERE / "results" / "summary.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("noise", "public_p50_us", "segments", "headroom", "off_path")}, indent=2, sort_keys=True))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
