#!/usr/bin/env python3
"""CDG-EXP-002: combine the paired process runs into one result.

Reads ``results/paired-*.json`` and writes ``results/summary.json``:

* the paired speedup (default arm / candidate arm) per query, its median across
  every pair, and its spread across processes, passes and blocks;
* the null ratio (default arm / default arm repeated), which is the noise floor
  of that very pairing;
* absolute p50 per arm per pass, to show the between-pass spread on this host;
* the standalone tokenizer and whole-part numbers for both arms;
* the verdict against the 1.25x target, computed from the measured median.

Usage:
    python research/cdg-exp-002/summarize.py
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
TARGET = 1.25


def fmean(values):
    return statistics.fmean(values)


def med(values):
    return statistics.median(values)


def spread(values) -> dict:
    return {"min": min(values), "median": med(values), "max": max(values),
            "max_over_min": (max(values) / min(values)) if min(values) else None}


def main(argv=None) -> int:
    paths = sorted(RESULTS.glob("paired-*.json"))
    if len(paths) < 1:
        raise SystemExit("no paired-*.json results; run profile_tokenizer.py first")
    runs = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    runs.sort(key=lambda item: item["process"])

    speedups = []
    nulls = []
    per_process = []
    per_pass = []
    arms = {"default_p50_us": [], "candidate_p50_us": [], "repeat_p50_us": []}
    standalone = {"default_us": [], "candidate_us": [], "speedup": []}
    part = {"default_us": [], "candidate_us": [], "speedup": []}

    for run in runs:
        process_speedups = []
        process_nulls = []
        for row in run["runs"]:
            count = row["count_phrase"]
            speedups.append(count["speedup_median"])
            nulls.append(count["null_median"])
            process_speedups.append(count["speedup_median"])
            process_nulls.append(count["null_median"])
            per_pass.append(
                {
                    "process": run["process"],
                    "repeat": row["repeat"],
                    "speedup_median": count["speedup_median"],
                    "null_median": count["null_median"],
                    "default_p50_us": count["p50_us"],
                    "candidate_p50_us": count["p50_us_candidate"],
                    "repeat_p50_us": count["p50_us_default_repeat"],
                    "quotient_of_p50": count["p50_us"] / count["p50_us_candidate"],
                    "speedup_min": count["speedup_min"],
                    "speedup_max": count["speedup_max"],
                }
            )
            arms["default_p50_us"].append(count["p50_us"])
            arms["candidate_p50_us"].append(count["p50_us_candidate"])
            arms["repeat_p50_us"].append(count["p50_us_default_repeat"])
            standalone["default_us"].append(row["standalone_tokenizer"]["default_median_us"])
            standalone["candidate_us"].append(row["standalone_tokenizer"]["candidate_median_us"])
            standalone["speedup"].append(row["standalone_tokenizer"]["speedup_median"])
            part["default_us"].append(row["phrase_part"]["default_median_us"])
            part["candidate_us"].append(row["phrase_part"]["candidate_median_us"])
            part["speedup"].append(row["phrase_part"]["speedup_median"])
        per_process.append(
            {
                "process": run["process"],
                "speedup_median": med(process_speedups),
                "null_median": med(process_nulls),
                "default_p50_us": med([r["count_phrase"]["p50_us"] for r in run["runs"]]),
                "candidate_p50_us": med(
                    [r["count_phrase"]["p50_us_candidate"] for r in run["runs"]]
                ),
                "build_ms": run["build_ms"],
            }
        )

    paired = med(speedups)
    quotient = fmean([row["quotient_of_p50"] for row in per_pass])
    summary = {
        "processes": len(runs),
        "passes": len(per_pass),
        "schedule": runs[0]["schedule"],
        "host": runs[0]["host"],
        "paired": {
            "definition": "default arm nanoseconds / candidate arm nanoseconds, per query",
            "speedup_median": paired,
            "speedup_mean": fmean(speedups),
            "speedup_by_process": spread(speedups),
            "null_ratio_median": med(nulls),
            "null_ratio_by_process": spread(nulls),
            "pairs": runs[0]["schedule"]["queries_per_process_per_arm"] * len(runs),
            "p50_quotient_mean": quotient,
        },
        "absolute": {
            "default_p50_us": spread(arms["default_p50_us"]),
            "candidate_p50_us": spread(arms["candidate_p50_us"]),
            "default_repeat_p50_us": spread(arms["repeat_p50_us"]),
            "default_minus_repeat_p50_us_median": med(
                [a - b for a, b in zip(arms["default_p50_us"], arms["repeat_p50_us"], strict=True)]
            ),
        },
        "standalone_tokenizer": {
            "default_us": spread(standalone["default_us"]),
            "candidate_us": spread(standalone["candidate_us"]),
            "speedup_median": med(standalone["speedup"]),
        },
        "phrase_part": {
            "definition": "tokenize_phrase plus the vocabulary-id tuple, per query",
            "default_us": spread(part["default_us"]),
            "candidate_us": spread(part["candidate_us"]),
            "speedup_median": med(part["speedup"]),
        },
        "per_pass": per_pass,
        "per_process": per_process,
        "verdict": {
            "target": TARGET,
            "paired_median": paired,
            "meets_target": paired >= TARGET,
            "headroom_to_target": paired - TARGET,
        },
        "fts5": {
            "run_here": False,
            "note": "native FTS5 was not built or run on this host in this session",
        },
    }
    out = RESULTS / "summary.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"processes {len(runs)}, passes {len(per_pass)}")
    print(
        f"paired speedup median {paired:.4f}x "
        f"(range {min(speedups):.4f}-{max(speedups):.4f}x over {len(speedups)} passes)"
    )
    print(f"null ratio median {med(nulls):.4f}x (range {min(nulls):.4f}-{max(nulls):.4f}x)")
    print(
        f"default p50 {med(arms['default_p50_us']):.3f} us "
        f"({min(arms['default_p50_us']):.3f}-{max(arms['default_p50_us']):.3f})"
    )
    print(
        f"candidate p50 {med(arms['candidate_p50_us']):.3f} us "
        f"({min(arms['candidate_p50_us']):.3f}-{max(arms['candidate_p50_us']):.3f})"
    )
    print(
        f"standalone tokenizer {med(standalone['default_us']):.3f} -> "
        f"{med(standalone['candidate_us']):.3f} us ({med(standalone['speedup']):.4f}x)"
    )
    print(
        f"whole phrase part {med(part['default_us']):.3f} -> "
        f"{med(part['candidate_us']):.3f} us ({med(part['speedup']):.4f}x)"
    )
    print(f"target {TARGET}x: {'MET' if paired >= TARGET else 'NOT MET'}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
