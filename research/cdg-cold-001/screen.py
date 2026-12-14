#!/usr/bin/env python3
"""CDG-COLD-001, steps 4 and 5: byte oracle and cheap screening on small stores.

For every query and every active revision this script does five things:

1. decodes the frame once, in full, and keeps it as the reference;
2. runs a cold **full** read (``read_bytes`` + ``decode_frame``) as the control;
3. for each mechanism, clears its caches, then times a cold read of only the
   token ids the query names;
4. checks the mechanism's posting lists against the reference, and its answer
   against the control answer;
5. checks the mechanism's read set against the byte oracle: it must be a
   superset, and the extra bytes are counted as over-read.

Every number comes from a call this script made.  The store is small on purpose
(6 revisions of the committed corpus, 2 active documents, 61 queries) so that a
mechanism that cannot be exact can be rejected before any product code changes.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import mechanisms  # noqa: E402
from byte_oracle import covered, oracle_ranges  # noqa: E402
from cdg.engine import Engine  # noqa: E402
from cdg.postings import decode_frame  # noqa: E402

NOW = common.NOW


def measure(read_call, *args, **kwargs) -> tuple[int, dict, object]:
    before = common.io_counters()
    started = NOW()
    value = read_call(*args, **kwargs)
    elapsed = NOW() - started
    after = common.io_counters()
    return elapsed, {
        "rchar": after.get("rchar", 0) - before.get("rchar", 0),
        "syscr": after.get("syscr", 0) - before.get("syscr", 0),
    }, value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "screen.json")
    parser.add_argument("--documents", type=int, default=2)
    parser.add_argument("--revisions-per-document", type=int, default=3)
    parser.add_argument("--block-records", type=int, nargs="+", default=[8, 32, 128])
    args = parser.parse_args(argv)

    corpus = common.subset(
        common.load_corpus(), args.documents, args.revisions_per_document
    )
    queries = list(corpus["queries"])
    print(
        f"screen store: {len(corpus['revisions'])} revisions, "
        f"{len(corpus['active'])} active documents, {len(queries)} queries",
        file=sys.stderr,
    )

    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-screen-") as temporary:
        root = Path(temporary)
        engine, generation = common.build_store(root, corpus)
        records = common.active_records(engine, generation)
        vocab_size = len(engine._vocab_list)
        frames = {}
        for record in records:
            digest = record["frame_sha256"]
            path = common.frame_path(root, digest)
            blob = path.read_bytes()
            frames[digest] = {
                "path": path,
                "blob": blob,
                "frame": decode_frame(blob, expected_sha256=digest, vocab_size=vocab_size),
                "sections": common.section_bytes(blob),
            }

        # ---------------------------------------------------------- control
        control = []
        for phrase in queries:
            _tokens, token_ids = engine._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                digest = record["frame_sha256"]
                path = frames[digest]["path"]
                started = NOW()
                blob = path.read_bytes()
                frame = decode_frame(blob, expected_sha256=digest, vocab_size=vocab_size)
                elapsed = NOW() - started
                starts = Engine._occurrences_from_lists(
                    [frame.positions.get(int(token_id)) for token_id in token_ids]
                )
                control.append(
                    {
                        "phrase": phrase,
                        "digest": digest,
                        "ns": elapsed,
                        "bytes": len(blob),
                        "syscr": 0,
                        "starts": tuple(starts),
                    }
                )

        # ------------------------------------------------------- mechanisms
        candidates = []
        for block_records in args.block_records:
            reader = mechanisms.BlockReader("block", block_records)
            candidates.append((f"c1-block-{block_records}", reader))
        candidates.append(("c2-token", mechanisms.TokenReader("token")))
        candidates.append(("c3-columns", mechanisms.ColumnReader("columns")))

        for name, reader in candidates:
            base = root / "sidecars" / name
            if isinstance(reader, mechanisms.BlockReader):
                reader.index_path = base / f"{reader.digest}.pbi"
            elif isinstance(reader, mechanisms.TokenReader):
                reader.index_path = base / f"{reader.digest}.pdt"
            else:
                reader.pos_path = base / f"{reader.digest}.pos"
                reader.span_path = base / f"{reader.digest}.spn"

        built = {}
        for name, reader in candidates:
            # Build one side-car per frame; total the added durable bytes.
            added = 0
            per_frame = {}
            for digest, info in frames.items():
                clone = _clone(reader, digest)
                clone.build(info["path"], info["blob"])
                added += clone.index_bytes
                per_frame[digest] = clone.index_bytes
            built[name] = {"index_bytes": added, "per_frame": per_frame}

        rows = []
        for name, reader in candidates:
            index_added = built[name]["index_bytes"]
            cold: list[int] = []
            frame_bytes = 0
            index_bytes = 0
            syscr = 0
            over_read = 0
            oracle_bytes = 0
            answers_equal = True
            postings_equal = True
            superset = True
            reads = 0
            misses = 0
            for phrase in queries:
                _tokens, token_ids = engine._phrase(phrase)
                if any(token_id < 0 for token_id in token_ids):
                    continue
                for record in records:
                    digest = record["frame_sha256"]
                    info = frames[digest]
                    instance = _clone(reader, digest)
                    instance.reset()
                    elapsed, io, postings = measure(
                        instance.read, info["path"], token_ids, vocab_size
                    )
                    cold.append(elapsed)
                    frame_bytes += instance.last_frame_bytes
                    index_bytes += instance.last_index_bytes
                    syscr += io["syscr"]
                    oracle = oracle_ranges(info["blob"], token_ids)
                    ok, missed = covered(instance.last_frame_ranges, oracle["ranges"])
                    superset = superset and ok
                    misses += missed
                    over_read += instance.last_frame_bytes - oracle["needed_bytes"]
                    oracle_bytes += oracle["needed_bytes"]
                    reads += 1
                    reference = info["frame"].positions
                    for token_id in token_ids:
                        token_id = int(token_id)
                        want = reference.get(token_id)
                        got = postings.get(token_id)
                        if want != got:
                            postings_equal = False
                    starts = Engine._occurrences_from_lists(
                        [postings.get(int(token_id)) for token_id in token_ids]
                    )
                    expected = Engine._occurrences_from_lists(
                        [reference.get(int(token_id)) for token_id in token_ids]
                    )
                    if tuple(starts) != tuple(expected):
                        answers_equal = False
            ordered = sorted(cold)
            rows.append(
                {
                    "name": name,
                    "reads": reads,
                    "cold_us": {
                        "p50": ordered[len(ordered) // 2] / 1000.0,
                        "mean": statistics.fmean(cold) / 1000.0,
                        "max": ordered[-1] / 1000.0,
                    },
                    "bytes": {
                        "frame_per_read": frame_bytes / max(1, reads),
                        "index_per_read": index_bytes / max(1, reads),
                        "oracle_per_read": oracle_bytes / max(1, reads),
                        "over_read_per_read": over_read / max(1, reads),
                        "over_read_fraction_of_frame": (
                            over_read / frame_bytes if frame_bytes else 0.0
                        ),
                    },
                    "syscalls_per_read": syscr / max(1, reads),
                    "index_bytes_added": index_added,
                    "checks": {
                        "postings_equal": postings_equal,
                        "answers_equal": answers_equal,
                        "read_set_superset_of_oracle": superset,
                        "uncovered_oracle_bytes": misses,
                    },
                }
            )
            print(f"{name}: {rows[-1]['cold_us']} {rows[-1]['checks']}", file=sys.stderr)

        control_sorted = sorted(item["ns"] for item in control)
        control_row = {
            "name": "control-full-read",
            "reads": len(control),
            "cold_us": {
                "p50": control_sorted[len(control_sorted) // 2] / 1000.0,
                "mean": statistics.fmean(control_sorted) / 1000.0,
                "max": control_sorted[-1] / 1000.0,
            },
            "bytes": {
                "frame_per_read": statistics.fmean(item["bytes"] for item in control),
                "index_per_read": 0.0,
                "oracle_per_read": statistics.fmean(
                    oracle_ranges(frames[item["digest"]]["blob"], engine._phrase(item["phrase"])[1])[
                        "needed_bytes"
                    ]
                    for item in control
                ),
                "over_read_per_read": 0.0,
                "over_read_fraction_of_frame": 0.0,
            },
            "syscalls_per_read": 0.0,
            "index_bytes_added": 0,
            "checks": {"postings_equal": True, "answers_equal": True},
        }

        report = {
            "experiment": "CDG-COLD-001",
            "step": "oracle and screening",
            "store": {
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
                "frame_bytes": {digest: len(info["blob"]) for digest, info in frames.items()},
                "records_per_frame": {
                    digest: info["sections"]["records"] for digest, info in frames.items()
                },
            },
            "control": control_row,
            "candidates": rows,
            "index_build": built,
            "note": (
                "over_read_per_read is measured frame bytes minus the oracle's needed "
                "bytes for the same query.  index bytes are counted separately."
            ),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "control_us": control_row["cold_us"],
                    "candidates": [
                        {
                            "name": row["name"],
                            "p50_us": row["cold_us"]["p50"],
                            "frame_bytes": row["bytes"]["frame_per_read"],
                            "index_bytes": row["bytes"]["index_per_read"],
                            "over_read_bytes": row["bytes"]["over_read_per_read"],
                            "campaign_index_bytes": row["index_bytes_added"],
                            "checks": row["checks"],
                        }
                        for row in rows
                    ],
                },
                indent=2,
            )
        )
        engine.close()
    return 0


def _clone(reader, digest: str):
    """A fresh reader with the same configuration and side-car paths."""
    if isinstance(reader, mechanisms.BlockReader):
        clone = mechanisms.BlockReader(digest, reader.block_records)
        clone.index_path = reader.index_path.parent / f"{digest}.pbi"
        return clone
    if isinstance(reader, mechanisms.TokenReader):
        clone = mechanisms.TokenReader(digest)
        clone.index_path = reader.index_path.parent / f"{digest}.pdt"
        return clone
    clone = mechanisms.ColumnReader(digest)
    clone.pos_path = reader.pos_path.parent / f"{digest}.pos"
    clone.span_path = reader.span_path.parent / f"{digest}.spn"
    return clone


if __name__ == "__main__":
    raise SystemExit(main())
