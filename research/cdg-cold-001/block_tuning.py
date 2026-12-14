#!/usr/bin/env python3
"""CDG-COLD-001, step 12: B=8 against B=32 on independent workloads.

The block size is the last tunable with a real trade: a small block reads fewer
frame bytes per lookup and stores more side-car bytes.  §6 measured that trade on
one small store.  This script repeats it on three different workloads, so the
comparison is not an artefact of one corpus:

* ``survey`` — the committed CDG-EXP-001 corpus, 4 documents × 7 revisions;
* ``short``  — 12 documents × 3 revisions of 40-token sources;
* ``long``   — 2 documents × 6 revisions of 6,000-token sources.

For each workload it builds one store per block size, then for every query and
active revision clears both caches and times one lookup on each, with a seeded
coin deciding the order (a paired sample).  It records side-car bytes on disk,
bytes read per lookup, and the paired ratio.  It builds no automatic selection:
the script exists to inform a decision, not to make it.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from cdg import Engine, Scope  # noqa: E402
from paired import paired_summary  # noqa: E402

NOW = common.NOW
SEED = 20261214
BLOCK_SIZES = (8, 32)
DEFAULT_BLOCK_RECORDS = 32


def survey() -> tuple[dict, list[str]]:
    corpus = common.subset(common.load_corpus(), 4, 7)
    return corpus, list(corpus["queries"])


def synthetic(documents: int, revisions: int, tokens: int, prefix: str) -> tuple[dict, list[str]]:
    revisions_list = []
    for document in range(documents):
        for revision in range(revisions):
            words = [
                f"{prefix}{document}x{(token * 7 + revision) % tokens}"
                for token in range(tokens)
            ]
            revisions_list.append(
                {
                    "document_id": f"{prefix}-doc{document}",
                    "revision_id": f"r{revision}",
                    "source": " ".join(words).encode("utf-8"),
                }
            )
    # Queries must name words that exist.  Use document 0's own vocabulary.
    words = [f"{prefix}0x{(token * 7) % tokens}" for token in range(tokens)]
    words = list(dict.fromkeys(words))
    phrases = list(words)
    phrases += [f"{words[index % len(words)]} {words[(index + 1) % len(words)]}" for index in range(6)]
    return {"revisions": revisions_list, "queries": tuple(phrases)}, phrases


def build(corpus: dict, root: Path, block_records: int) -> Engine:
    engine = Engine(
        root, write=True, frame_read="block", frame_block_records=block_records
    )
    for revision in corpus["revisions"]:
        engine.add_revision(
            revision["document_id"], revision["revision_id"], revision["source"]
        )
    engine.commit_generation()
    return engine


def measure(corpus: dict, queries: list[str], base: Path) -> dict:
    engines = {size: build(corpus, base / f"b{size}", size) for size in BLOCK_SIZES}
    reference = Engine(base / "full", write=True)
    for revision in corpus["revisions"]:
        reference.add_revision(
            revision["document_id"], revision["revision_id"], revision["source"]
        )
    reference.commit_generation()
    scope = Scope.active()
    rng = random.Random(SEED)

    bytes_read = {size: 0 for size in BLOCK_SIZES}
    index_read = {size: 0 for size in BLOCK_SIZES}
    reads = 0
    answers = 0
    mismatches = 0
    samples = {size: [] for size in BLOCK_SIZES}
    pairs: list[tuple[float, float]] = []
    for phrase in queries:
        _tokens, token_ids = engines[DEFAULT_BLOCK_RECORDS]._phrase(phrase)
        if any(token_id < 0 for token_id in token_ids):
            continue
        expected = reference.count_phrase(phrase, scope).total_count
        answers += 1
        for size in BLOCK_SIZES:
            if engines[size].count_phrase(phrase, scope).total_count != expected:
                mismatches += 1
        records = {
            size: common.active_records(engines[size], engines[size].current_generation)
            for size in BLOCK_SIZES
        }
        for position in range(len(records[DEFAULT_BLOCK_RECORDS])):
            if rng.random() < 0.5:
                order = list(BLOCK_SIZES)
            else:
                order = list(reversed(BLOCK_SIZES))
            timings = {}
            for size in order:
                engine = engines[size]
                record = records[size][position]
                engine._clear_frame_index_cache()
                engine._clear_partial_cache()
                started = NOW()
                engine._partial_postings(record, token_ids)
                timings[size] = (NOW() - started) / 1000.0
                bytes_read[size] += sum(
                    length for _start, length in engine.last_frame_read_ranges
                )
                index_read[size] += engine.last_frame_index_bytes
            reads += 1
            for size in BLOCK_SIZES:
                samples[size].append(timings[size])
            pairs.append((timings[32], timings[8]))

    entries = {}
    for size in BLOCK_SIZES:
        engine = engines[size]
        frames = {record["frame_sha256"] for record in engine._records.values()}
        frame_bytes = sum(
            common.frame_path(base / f"b{size}", digest).stat().st_size
            for digest in frames
        )
        sidecar_bytes = sum(entry["bytes"] for entry in engine._frame_indexes.values())
        entries[size] = {
            "block_records": size,
            "frames": len(frames),
            "frame_bytes": frame_bytes,
            "sidecar_bytes": sidecar_bytes,
            "sidecar_fraction_of_frame_bytes": (
                sidecar_bytes / frame_bytes if frame_bytes else 0.0
            ),
            "frame_bytes_per_read": bytes_read[size] / max(1, reads),
            "index_bytes_per_read": index_read[size] / max(1, reads),
            "total_bytes_per_read": (bytes_read[size] + index_read[size])
            / max(1, reads),
            "lookup_us_p50": statistics.median(samples[size]) if samples else 0.0,
            "lookup_us_mean": statistics.fmean(samples[size]) if samples else 0.0,
        }

    stats = paired_summary(pairs, label="B=8 against B=32 on one lookup (default B=32)")
    for engine in engines.values():
        engine.close()
    reference.close()
    return {
        "reads": reads,
        "answers_checked": answers,
        "answer_mismatches": mismatches,
        "by_block_size": {str(size): entries[size] for size in BLOCK_SIZES},
        "paired_ratio_8_over_32": {
            "median": stats["paired_ratio"]["median"],
            "bootstrap_95_median_ci": stats["paired_ratio"]["bootstrap_95_median_ci"],
            "eight_faster_in_pairs": stats["paired_ratio"]["survivor_faster_in_pairs"],
            "pairs": stats["pairs"],
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "block_tuning.json")
    args = parser.parse_args(argv)

    workloads = {
        "survey": survey(),
        "short": synthetic(12, 3, 40, "s"),
        "long": synthetic(2, 6, 6000, "l"),
    }
    rows = []
    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-tuning-") as temporary:
        base = Path(temporary)
        for name, (corpus, queries) in workloads.items():
            row = measure(corpus, queries, base / name)
            row["workload"] = name
            row["queries"] = len(queries)
            rows.append(row)
            print(json.dumps(row, sort_keys=True), file=sys.stderr)

    report = {
        "experiment": "CDG-COLD-001",
        "step": "block size comparison on independent workloads",
        "block_sizes": list(BLOCK_SIZES),
        "default_block_records": DEFAULT_BLOCK_RECORDS,
        "note": "no automatic selection is implemented; this only reports the trade",
        "workloads": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(rows, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
