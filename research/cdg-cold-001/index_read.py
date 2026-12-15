#!/usr/bin/env python3
"""CDG-COLD-001, step 9: read the index selectively instead of in full.

CDG-EXP-001 measured 1,094.5 B of frame per lookup against 100.7 B the query
needed, and the v2 side-car added 1,741.5 B on top of that, so the index cost
more bytes than the frame it was supposed to save.  The v2 reader loaded the
whole directory to answer one lookup.

This script measures the v3 ``cdg-pblock/3`` format against that v2 baseline on
the same frames, B=32 in both:

* **bytes** — side-car bytes fetched per lookup, entries read, total bytes read
  (frame plus side-car) against the oracle's 100.7 B;
* **disk** — side-car size and build time per frame for both formats;
* **time** — a paired, interleaved, cache-cold comparison of one lookup that
  includes opening the index, with a seeded bootstrap interval.

Every number comes from a call this script made.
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
import legacy_index  # noqa: E402
from byte_oracle import oracle_ranges  # noqa: E402
from cdg import Scope  # noqa: E402
from cdg.partial_frame import FrameBlockIndex, build_index  # noqa: E402
from paired import paired_summary  # noqa: E402

NOW = common.NOW
SEED = 20261214
ORACLE_BYTES_FROM_EXP_001 = 100.7


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "index_read.json")
    parser.add_argument("--block-records", type=int, default=32)
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    queries = list(corpus["queries"])
    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-index-read-") as temporary:
        root = Path(temporary)
        engine, generation = common.build_store(
            root, corpus, frame_read="block", frame_block_records=args.block_records
        )
        records = common.active_records(engine, generation)
        vocab_size = len(engine._vocab_list)

        frames = {}
        build_v2: list[float] = []
        build_v3: list[float] = []
        for record in records:
            digest = record["frame_sha256"]
            blob = common.frame_path(root, digest).read_bytes()
            v2_path = root / "legacy" / digest[:2] / f"{digest}.pbi"
            v3_path = root / "current" / digest[:2] / f"{digest}.pbi"
            v2_path.parent.mkdir(parents=True, exist_ok=True)
            v3_path.parent.mkdir(parents=True, exist_ok=True)
            started = NOW()
            v2_data = legacy_index.build_index(blob, block_records=args.block_records)
            build_v2.append((NOW() - started) / 1000.0)
            started = NOW()
            v3_data = build_index(blob, block_records=args.block_records)
            build_v3.append((NOW() - started) / 1000.0)
            v2_path.write_bytes(v2_data)
            v3_path.write_bytes(v3_data)
            frames[digest] = {
                "path": common.frame_path(root, digest),
                "blob": blob,
                "v2_path": v2_path,
                "v3_path": v3_path,
                "v2_bytes": len(v2_data),
                "v3_bytes": len(v3_data),
            }

        v2_bytes = v3_bytes = 0
        v3_index_reads = 0
        frame_bytes = 0
        reads = 0
        entries_per_read: list[int] = []
        oracle_total = 0
        equal = True
        pairs: list[tuple[float, float]] = []
        rng = random.Random(SEED)

        for phrase in queries:
            _tokens, token_ids = engine._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                digest = record["frame_sha256"]
                info = frames[digest]

                def read_v2():
                    # The v2 reader needs the whole file before it can answer.
                    started = NOW()
                    data = info["v2_path"].read_bytes()
                    index = legacy_index.FrameBlockIndex(data, frame_digest=digest)
                    postings = index.read_tokens(
                        info["path"], token_ids, vocab_size=vocab_size
                    )
                    elapsed = (NOW() - started) / 1000.0
                    return elapsed, postings

                def read_v3():
                    started = NOW()
                    index = FrameBlockIndex(info["v3_path"], frame_digest=digest)
                    postings = index.read_tokens(
                        info["path"], token_ids, vocab_size=vocab_size
                    )
                    elapsed = (NOW() - started) / 1000.0
                    return elapsed, postings, index

                if rng.random() < 0.5:
                    v2_us, v2_postings = read_v2()
                    v3_us, v3_postings, v3_index = read_v3()
                else:
                    v3_us, v3_postings, v3_index = read_v3()
                    v2_us, v2_postings = read_v2()
                pairs.append((v2_us, v3_us))

                if v2_postings != v3_postings:
                    equal = False
                v2_bytes += info["v2_bytes"]
                v3_bytes += v3_index.last_index_bytes
                v3_index_reads += v3_index.last_index_reads
                entries_per_read.append(v3_index.last_index_reads - 1)
                frame_bytes += v3_index.last_bytes_read
                oracle_total += oracle_ranges(info["blob"], token_ids)["needed_bytes"]
                reads += 1

        stats = paired_summary(pairs, label="one index lookup")
        index_entries = {
            "v2_whole_directory": {
                "index_bytes_per_read": v2_bytes / max(1, reads),
                "index_reads_per_read": 1.0,
                "total_bytes_per_read": (frame_bytes + v2_bytes) / max(1, reads),
                "bytes_on_disk": sum(info["v2_bytes"] for info in frames.values()),
                "build_us_per_frame": statistics.fmean(build_v2),
            },
            "v3_selective": {
                "index_bytes_per_read": v3_bytes / max(1, reads),
                "index_reads_per_read": v3_index_reads / max(1, reads),
                "entries_read_per_read": statistics.fmean(entries_per_read),
                "total_bytes_per_read": (frame_bytes + v3_bytes) / max(1, reads),
                "bytes_on_disk": sum(info["v3_bytes"] for info in frames.values()),
                "build_us_per_frame": statistics.fmean(build_v3),
            },
        }
        report = {
            "experiment": "CDG-COLD-001",
            "step": "selective index read versus the v2 whole-directory index",
            "block_records": args.block_records,
            "corpus": {
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
                "reads": reads,
                "frame_bytes_per_read": frame_bytes / max(1, reads),
                "oracle_bytes_per_read": oracle_total / max(1, reads),
                "oracle_bytes_per_read_from_exp_001": ORACLE_BYTES_FROM_EXP_001,
            },
            "index": index_entries,
            "change": {
                "index_bytes_saved_per_read": (
                    (v2_bytes - v3_bytes) / max(1, reads)
                ),
                "index_bytes_fraction_of_v2": (v3_bytes / v2_bytes) if v2_bytes else 0.0,
                "total_bytes_saved_per_read": (v2_bytes - v3_bytes) / max(1, reads),
                "on_disk_saved": sum(
                    info["v2_bytes"] - info["v3_bytes"] for info in frames.values()
                ),
            },
            "paired_time": stats,
            "checks": {"postings_equal_v2_vs_v3": equal},
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True))
        engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
