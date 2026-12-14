#!/usr/bin/env python3
"""CDG-COLD-001, step 1: where a cold frame read spends its time and bytes.

What is measured
----------------
One *cold frame read* is the work ``Engine._frame`` does on a cache miss for one
revision: locate the frame, open it, read every byte, verify it, parse it, and
hand the decoded ``Frame`` to the query.  Each phase is timed with
``time.perf_counter_ns`` on the real store built from the CDG-EXP-001 corpus.

Phases
    ``locate``     token ids -> record -> frame digest -> path (no I/O)
    ``open+seek``  ``os.open`` + ``os.fstat`` + ``os.lseek``
    ``read``       ``os.read`` to the last byte (bytes counted)
    ``verify``     the frame's two SHA-256 checks
    ``parse``      header, posting records, span records, ``Frame`` construction
    ``use``        the query's own read of the decoded frame (posting lookups and
                   the phrase intersection); reported but not part of the cold read

System calls and bytes are counted three ways: explicit call counters around the
I/O, this process's ``/proc/self/io`` counters, and per-frame byte arithmetic.

Re-verification of CDG-EXP-001
    The three figures this experiment relies on are re-measured here: the public
    ``count_phrase`` p50, the mean cold-frame cost, and the unread fraction of
    durable bytes.  ``--fadvise`` also tries to evict the frame from the page
    cache before each read and reports whether the kernel actually fetched bytes
    from storage.

Usage
    python3 research/cdg-cold-001/split.py [--fadvise]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from byte_oracle import oracle_ranges  # noqa: E402
from cdg import Scope  # noqa: E402
from cdg.engine import Engine  # noqa: E402
from cdg.postings import (  # noqa: E402
    DIGEST_BYTES,
    MAGIC,
    Frame,
    decode_frame,
    read_uvarint,
)

NOW = common.NOW


def decode_sections(blob: bytes, acc: dict[str, list[int]]) -> tuple[int, dict, tuple]:
    """Decode one frame with the per-section clocks ``decode_frame`` does not have."""
    data = bytes(blob)

    started = NOW()
    if not data.startswith(MAGIC):
        raise ValueError("frame magic mismatch")
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(data, offset)
    n_distinct, offset = read_uvarint(data, offset)
    block_size, offset = read_uvarint(data, offset)
    acc["parse.header"].append(NOW() - started)

    started = NOW()
    positions: dict[int, tuple[int, ...]] = {}
    previous_id = -1
    for _ in range(n_distinct):
        delta, offset = read_uvarint(data, offset)
        token_id = previous_id + delta + 1
        count, offset = read_uvarint(data, offset)
        values: list[int] = []
        if block_size:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                first, offset = read_uvarint(data, offset)
                values.append(first)
                take = min(block_size, count - block_index * block_size)
                previous = first
                for _inner in range(take - 1):
                    gap, offset = read_uvarint(data, offset)
                    previous = previous + gap + 1
                    values.append(previous)
        else:
            previous = -1
            for _inner in range(count):
                gap, offset = read_uvarint(data, offset)
                previous = previous + gap + 1
                values.append(previous)
        positions[token_id] = tuple(values)
        previous_id = token_id
    acc["parse.postings"].append(NOW() - started)

    started = NOW()
    span_count, offset = read_uvarint(data, offset)
    spans: list[tuple[int, int]] = []
    previous_start = 0
    for _ in range(span_count):
        delta, offset = read_uvarint(data, offset)
        length, offset = read_uvarint(data, offset)
        start = previous_start + delta
        spans.append((start, start + length))
        previous_start = start
    acc["parse.spans"].append(NOW() - started)

    started = NOW()
    frame = Frame(n_tokens=n_tokens, positions=positions, spans=tuple(spans), block_size=block_size)
    acc["parse.build"].append(NOW() - started)
    return n_tokens, positions, tuple(spans)


def verify_frame(blob: bytes, digest: str, acc: dict[str, list[int]]) -> None:
    started = NOW()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("frame digest mismatch")
    payload = blob[:-DIGEST_BYTES]
    if hashlib.sha256(payload).digest() != blob[-DIGEST_BYTES:]:
        raise ValueError("frame payload digest mismatch")
    acc["verify"].append(NOW() - started)


def cold_read(
    path: Path,
    digest: str,
    token_ids,
    acc: dict[str, list[int]],
    calls: dict[str, int],
    *,
    fadvise: bool = False,
) -> dict:
    """One cold frame read of ``path``, phase by phase."""
    started = NOW()
    located = str(path)
    acc["locate"].append(NOW() - started)
    _ = located

    started = NOW()
    calls["open"] += 1
    handle = os.open(os.fspath(path), os.O_RDONLY)
    size = os.fstat(handle).st_size
    calls["fstat"] += 1
    calls["seek"] += 1
    os.lseek(handle, 0, os.SEEK_SET)
    acc["open+seek"].append(NOW() - started)

    if fadvise:
        os.posix_fadvise(handle, 0, size, os.POSIX_FADV_DONTNEED)

    started = NOW()
    chunks = []
    while True:
        calls["read"] += 1
        chunk = os.read(handle, 1 << 20)
        if not chunk:
            break
        chunks.append(chunk)
    blob = b"".join(chunks)
    acc["read"].append(NOW() - started)
    calls["close"] += 1
    os.close(handle)
    calls["bytes"] += len(blob)
    if len(blob) != size:
        raise ValueError(f"short read on {path}: {len(blob)} of {size}")

    verify_frame(blob, digest, acc)
    n_tokens, positions, spans = decode_sections(blob, acc)

    started = NOW()
    starts = Engine._occurrences_from_lists(
        [positions.get(int(token_id)) for token_id in token_ids]
    )
    acc["use"].append(NOW() - started)

    reference = decode_frame(blob, expected_sha256=digest)
    if reference.n_tokens != n_tokens or reference.positions != positions or reference.spans != spans:
        raise AssertionError("sectioned decode disagrees with decode_frame")
    return {"blob": blob, "frame": reference, "starts": starts, "bytes": len(blob)}


def header_floor(path: Path, acc: dict[str, list[int]], calls: dict[str, int]) -> int:
    """The unavoidable metadata read: open, seek, read the frame header, close."""
    started = NOW()
    calls["open"] += 1
    handle = os.open(os.fspath(path), os.O_RDONLY)
    calls["seek"] += 1
    os.lseek(handle, 0, os.SEEK_SET)
    raw = os.read(handle, len(MAGIC) + 2 + 3 * 10)
    calls["read"] += 1
    calls["close"] += 1
    os.close(handle)
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(raw, offset)
    _n_distinct, offset = read_uvarint(raw, offset)
    _block_size, offset = read_uvarint(raw, offset)
    acc["floor"].append(NOW() - started)
    _ = n_tokens
    return offset


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "split.json")
    parser.add_argument("--blocks", type=int, default=3)
    parser.add_argument("--fadvise", action="store_true")
    args = parser.parse_args(argv)

    corpus = common.load_corpus()
    queries = list(corpus["queries"])
    print(
        f"corpus: {len(corpus['revisions'])} revisions, "
        f"{len(corpus['active'])} active documents, {len(queries)} queries",
        file=sys.stderr,
    )

    acc: dict[str, list[int]] = {
        name: []
        for name in (
            "locate",
            "open+seek",
            "read",
            "verify",
            "parse.header",
            "parse.postings",
            "parse.spans",
            "parse.build",
            "use",
            "floor",
        )
    }
    calls = {"open": 0, "fstat": 0, "seek": 0, "read": 0, "close": 0, "bytes": 0}

    with tempfile.TemporaryDirectory(prefix="cdg-cold-001-") as temporary:
        root = Path(temporary)
        engine, generation = common.build_store(root, corpus)
        records = common.active_records(engine, generation)
        digests = [record["frame_sha256"] for record in records]
        paths = {digest: common.frame_path(root, digest) for digest in digests}
        vocab = engine._vocab_list

        # --- public p50, re-measured on this machine (CDG-EXP-001: 23.740 us)
        public: list[int] = []
        for _ in range(args.blocks):
            for phrase in queries:
                started = NOW()
                engine.count_phrase(phrase, Scope.active())
                public.append(NOW() - started)

        # --- frame inventory over every frame in the store (all 30 revisions),
        #     so the durable-byte shares are comparable to CDG-EXP-001.
        all_digests = []
        seen = set()
        for record in engine._records.values():
            digest = record["frame_sha256"]
            if digest is not None and digest not in seen:
                seen.add(digest)
                all_digests.append(digest)
        frame_info = []
        for digest in all_digests:
            path = common.frame_path(root, digest)
            blob = path.read_bytes()
            split = common.section_bytes(blob)
            reference = decode_frame(blob, expected_sha256=digest, vocab_size=len(vocab))
            frame_info.append(
                {
                    "digest": digest,
                    "bytes": len(blob),
                    "sections": split,
                    "n_tokens": reference.n_tokens,
                    "n_distinct": len(reference.positions),
                    "active": digest in set(digests),
                    "path": str(path),
                }
            )
        section_totals = {
            key: sum(item["sections"][key] for item in frame_info)
            for key in ("header", "postings", "spans", "digest", "total")
        }
        section_totals["records"] = sum(item["sections"]["records"] for item in frame_info)

        storage = engine.storage_stats()
        components = dict(storage.components)

        # --- the engine's own cold-fetch shape, for a like-for-like number
        engine_cold: list[int] = []
        for phrase in queries:
            _tokens, token_ids = engine._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                engine._frame_cache.clear()
                digest = record["frame_sha256"]
                started = NOW()
                engine._frame(record)
                engine_cold.append(NOW() - started)
                _ = digest

        # --- the phase split, with counted calls and bytes
        frame_reads = 0
        records_scanned = 0
        records_needed = 0
        unneeded_bytes = 0
        needed_bytes = 0
        header_bytes = 0
        io_before = common.io_counters()
        oracle_ok = 0
        oracle_fail = 0
        disk_bytes = 0
        for phrase in queries:
            _tokens, token_ids = engine._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in records:
                digest = record["frame_sha256"]
                path = paths[digest]
                before = common.io_counters()
                result = cold_read(
                    path, digest, token_ids, acc, calls, fadvise=args.fadvise
                )
                after = common.io_counters()
                if args.fadvise:
                    disk_bytes += after.get("read_bytes", 0) - before.get("read_bytes", 0)
                frame_reads += 1
                blob = result["blob"]
                info = common.section_bytes(blob)
                scan_positions = info["records"]
                present = [token_id for token_id in token_ids if int(token_id) in result["frame"].positions]
                oracle = oracle_ranges(blob, token_ids)
                if oracle["needed_bytes"] > len(blob):  # pragma: no cover - sanity
                    raise AssertionError("oracle claims more bytes than the frame has")
                needed_bytes += oracle["needed_bytes"]
                header_bytes += oracle["postings_start"]
                unneeded_bytes += len(blob) - oracle["needed_bytes"]
                records_scanned += scan_positions
                records_needed += len(present)
                oracle_ok += 1
        io_after = common.io_counters()

        for digest in digests:
            header_floor(paths[digest], acc, calls)

        # --- ceiling: what removing the over-read would leave
        cold_total = common.mean_us(acc["read"]) + common.mean_us(acc["verify"]) + sum(
            common.mean_us(acc[key])
            for key in ("parse.header", "parse.postings", "parse.spans", "parse.build")
        )
        floor_us = common.mean_us(acc["floor"])
        engine_cold_us = common.mean_us(engine_cold)

        durable = storage.durable_bytes
        unread_durable = section_totals["spans"] + components.get("sources_pack", 0)
        unread_fraction = unread_durable / durable if durable else 0.0
        active_frame_bytes = sum(
            item["bytes"] for item in frame_info if item["digest"] in set(digests)
        )

        report = {
            "experiment": "CDG-COLD-001",
            "step": "cold-read split",
            "base_commit": "000b276847fecc9d7f82fe0c10f170e776eee028",
            "corpus": {
                "name": "exp001_repo_docs",
                "source": "research/cdg-cold-001/data (byte-identical copy of CDG-EXP-001 data)",
                "revisions": len(corpus["revisions"]),
                "active_documents": len(records),
                "queries": len(queries),
            },
            "reverification_of_exp001": {
                "public_p50_us": {
                    "recorded": 23.740,
                    "measured": statistics.median(public) / 1000.0,
                    "samples": len(public),
                },
                "cold_frame_us": {
                    "recorded": 14273.914,
                    "measured_engine_mean": engine_cold_us,
                    "measured_sectioned_mean": cold_total,
                    "engine_samples": len(engine_cold),
                },
                "unread_durable_fraction": {
                    "recorded": 0.5708,
                    "measured": unread_fraction,
                    "spans_bytes": section_totals["spans"],
                    "sources_pack_bytes": components.get("sources_pack", 0),
                    "durable_bytes": durable,
                },
                "frame_section_share_of_frame_bytes": {
                    key: (value / section_totals["total"] if section_totals["total"] else 0.0)
                    for key, value in section_totals.items()
                    if key in ("header", "postings", "spans", "digest")
                },
            },
            "split": {
                "per_frame_us": {
                    name: common.mean_us(values) for name, values in acc.items()
                },
                "per_frame_p50_us": {
                    name: common.percentiles(values)["p50"] for name, values in acc.items()
                },
                "shares_of_cold_read": {
                    name: (
                        common.mean_us(acc[name]) / cold_total if cold_total and name != "floor" else 0.0
                    )
                    for name in acc
                },
                "cold_total_us": cold_total,
                "counts": {
                    "frames_read": frame_reads,
                    "distinct_frames": len(digests),
                    "records_scanned_per_frame": records_scanned / max(1, frame_reads),
                    "records_needed_per_frame": records_needed / max(1, frame_reads),
                    "calls": dict(calls),
                    "process_rchar_bytes": io_after.get("rchar", 0) - io_before.get("rchar", 0),
                    "process_read_syscalls": io_after.get("syscr", 0) - io_before.get("syscr", 0),
                    "process_disk_read_bytes": disk_bytes,
                    "page_cache_evicted": args.fadvise,
                },
                "bytes": {
                    "frame_bytes_read": calls["bytes"],
                    "needed_bytes_total": needed_bytes,
                    "unneeded_bytes_total": unneeded_bytes,
                    "header_bytes_total": header_bytes,
                    "per_read": {
                        "read": calls["bytes"] / max(1, frame_reads),
                        "needed": needed_bytes / max(1, frame_reads),
                        "unneeded": unneeded_bytes / max(1, frame_reads),
                    },
                },
                "oracle_checks": {"ok": oracle_ok, "failed": oracle_fail},
            },
            "ceiling": {
                "cold_frame_us": cold_total,
                "engine_cold_frame_us": engine_cold_us,
                "metadata_floor_us": floor_us,
                "removable_us": cold_total - floor_us,
                "ceiling_fraction": (1.0 - floor_us / cold_total) if cold_total else 0.0,
                "floor_bytes": header_bytes / max(1, frame_reads),
                "frame_bytes_per_read": active_frame_bytes / max(1, len(digests)),
                "needed_fraction_of_frame_bytes": (
                    (needed_bytes / frame_reads) / (active_frame_bytes / len(digests))
                    if digests
                    else 0.0
                ),
                "note": (
                    "The floor is open+seek+read of the frame header only, measured in "
                    "this run. The whole-frame digest cannot be verified by a partial "
                    "read, so the floor excludes it."
                ),
            },
            "storage": {
                "durable_bytes": durable,
                "serialized_index_bytes": storage.serialized_index_bytes,
                "components": components,
                "frame_bytes": section_totals,
            },
            "frames": frame_info,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report["split"]["per_frame_us"], indent=2, sort_keys=True))
        print(json.dumps(report["ceiling"], indent=2, sort_keys=True))
        engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
