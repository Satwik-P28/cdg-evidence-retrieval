"""Measurement primitives for CDG-COST-002.

Every number this module returns is a timed call or a counted byte.  Nothing is
estimated from a published figure, and no product code is changed: the harness
uses the merged engine's own methods and the merged side-car format.

Parts of one read
-----------------
``t_full``          ``Engine._count_positional`` on the default path: read every
                    byte of the frame, verify its digest, decode postings and
                    spans, intersect.  The per-query number the report uses.
``t_partial``       the same call on the flagged path, both caches cleared.
``t_index``         ``Engine._frame_index`` alone: open the side-car, read it,
                    hash it against the manifest entry, parse the header.
``t_body``          ``_partial_postings`` with the parsed index already resident:
                    frame open, header read, entry binary searches, one region
                    read per needed block, one region digest per block, decode.
``t_full_read``     ``Path.read_bytes`` of the frame alone.
``t_full_decode``   ``decode_frame`` of those bytes alone, whole-frame digest
                    included.
``t_region_*``      per-region decode and digest, measured on the frame's own
                    block payloads at their own sizes.
``t_query``         the intersection step alone.
"""

from __future__ import annotations

import hashlib
import os
import platform
import random
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cdg import Engine, Scope  # noqa: E402
from cdg import partial_frame  # noqa: E402
from cdg.engine import _frame_index_path, _frame_path  # noqa: E402
from cdg.postings import decode_frame  # noqa: E402

NOW = time.perf_counter_ns
BLOCK_RECORDS = 32
BUDGET_BYTES = 16 * 1024 * 1024
BOOTSTRAP_RESAMPLES = 4_000


def us(ns: int) -> float:
    return ns / 1000.0


def rchar() -> int:
    """Bytes this process has read through read/pread so far."""
    with open("/proc/self/io", "r", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("rchar:"):
                return int(line.split()[1])
    raise RuntimeError("/proc/self/io has no rchar")


def drop_page_cache(path: Path) -> bool:
    """Ask the kernel to drop this file's clean pages.  True if the call worked."""
    try:
        handle = os.open(os.fspath(path), os.O_RDONLY)
    except OSError:
        return False
    try:
        os.posix_fadvise(handle, 0, 0, os.POSIX_FADV_DONTNEED)
    except OSError:
        return False
    finally:
        os.close(handle)
    return True


def vm_bytes(key: str) -> int:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(key + ":"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def cpu_seconds() -> tuple[float, float]:
    """(user, system) CPU seconds of this process."""
    fields = Path("/proc/self/stat").read_text(encoding="utf-8").split()
    ticks = os.sysconf("SC_CLK_TCK")
    return int(fields[13]) / ticks, int(fields[14]) / ticks


def machine() -> dict:
    return {
        "platform": platform.platform(),
        "uname": " ".join(os.uname()),
        "kernel": platform.release(),
        "cpus": os.cpu_count(),
        "python": platform.python_version(),
    }


def percentile(values: list[float], point: int) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
    return ordered[index]


def bootstrap_median_ci(values: list[float], seed: int) -> list[float]:
    rng = random.Random(seed)
    size = len(values)
    medians = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        medians.append(statistics.median([values[rng.randrange(size)] for _ in range(size)]))
    medians.sort()
    return [
        medians[int(0.025 * (BOOTSTRAP_RESAMPLES - 1))],
        medians[int(0.975 * (BOOTSTRAP_RESAMPLES - 1))],
    ]


# --------------------------------------------------------------- store build


def build_store(root: Path, classes: list[dict], *, flag_off: bool = True) -> dict:
    """Write one store per class under ``root``; return build facts."""
    facts = {}
    for item in classes:
        store = root / item["class"]
        engine = Engine(store, write=True, source_mode="cdc", source_frame_size=4096)
        started = NOW()
        for revision in item["revisions"]:
            engine.add_revision(
                revision["document_id"], revision["revision_id"], revision["source"]
            )
        add_ns = NOW() - started
        started = NOW()
        engine.commit_generation()
        commit_ns = NOW() - started
        engine.close()
        # The store is built with the flag off, so it holds no side-car yet.
        # Publication is its own measured step: the merged on-demand builder.
        publisher = Engine(store, write=True, frame_block_records=BLOCK_RECORDS)
        started = NOW()
        published = publisher.publish_sidecars(BLOCK_RECORDS)
        publish_ns = NOW() - started
        publisher.close()
        frames = sorted((store / "frames").rglob("*.bin"))
        facts[item["class"]] = {
            "root": str(store),
            "revisions": len(item["revisions"]),
            "frames_on_disk": len(frames),
            "published": published,
            "publish_ms": us(publish_ns) / 1000.0,
            "frame_bytes": {path.stem: path.stat().st_size for path in frames},
            "add_ms": us(add_ns) / 1000.0,
            "commit_ms": us(commit_ns) / 1000.0,
        }
    return facts


def open_readers(store: Path) -> tuple[Engine, Engine]:
    default = Engine(store, write=False)
    flagged = Engine(
        store,
        write=False,
        frame_read="block",
        frame_block_records=BLOCK_RECORDS,
        frame_read_memory_bytes=BUDGET_BYTES,
    )
    return default, flagged


def active_records(engine: Engine) -> list[dict]:
    """The active record of every document, in document order."""
    out = []
    for document_id in engine.document_ids():
        record = engine._first_live_revision(document_id)
        if record is not None and record["frame_sha256"] is not None:
            out.append(record)
    return out


# ------------------------------------------------------------------ one read


def clear_all(engine: Engine) -> None:
    """Drop every in-process cache the two paths keep, never the OS page cache."""
    engine._frame_cache.clear()
    try:
        engine._query_cache.clear()
    except AttributeError:
        pass
    engine._clear_frame_index_cache()
    engine._clear_partial_cache()


def clear_one(engine: Engine) -> None:
    """Clear the caches of one engine only (used to prime the residency term)."""
    engine._frame_cache.clear()
    engine._clear_frame_index_cache()
    engine._clear_partial_cache()


def count(default: Engine, flagged: Engine, record: dict, token_ids: tuple[int, ...],
          *, drop: bool, use_flag: bool) -> dict:
    """One timed count on one path, with both in-process caches cleared."""
    digest = record["frame_sha256"]
    clear_all(default)
    clear_all(flagged)
    if drop:
        drop_page_cache(_frame_path(default.root, digest))
        drop_page_cache(_frame_index_path(default.root, digest))
    engine = flagged if use_flag else default
    before = rchar()
    started = NOW()
    answer = engine._count_positional(record, token_ids)
    elapsed = NOW() - started
    read = rchar() - before
    return {"us": us(elapsed), "rchar": read, "count": answer[0], "starts": answer[1]}


def count_warm(default: Engine, flagged: Engine, record: dict,
               token_ids: tuple[int, ...], *, use_flag: bool) -> dict:
    """One more count of the same cell, caches left as the previous read left them."""
    engine = flagged if use_flag else default
    before = rchar()
    started = NOW()
    answer = engine._count_positional(record, token_ids)
    elapsed = NOW() - started
    return {"us": us(elapsed), "rchar": rchar() - before, "count": answer[0]}


def decompose(engine: Engine, record: dict, token_ids: tuple[int, ...], *,
              drop: bool, blob: bytes, block_records: int = BLOCK_RECORDS) -> dict:
    """Measure one read's parts, each as its own timed call."""
    digest = record["frame_sha256"]
    frame_file = _frame_path(engine.root, digest)
    index_file = _frame_index_path(engine.root, digest)
    out: dict = {"frame_bytes": frame_file.stat().st_size}

    # -- side-car: open, read, hash against the manifest entry, parse
    engine._clear_frame_index_cache()
    if drop:
        drop_page_cache(index_file)
    before = rchar()
    started = NOW()
    index = engine._frame_index(record)
    out["t_index_us"] = us(NOW() - started)
    out["b_index"] = rchar() - before
    if index is None:
        raise RuntimeError("side-car is absent: the flagged path fell back")
    out["index_bytes"] = index.index_bytes
    out["n_blocks"] = index.n_blocks
    out["n_tokens"] = index.n_tokens
    out["n_distinct"] = index.n_distinct
    out["postings_start"] = index.postings_start
    out["sidecar_bytes"] = engine._frame_indexes[digest]["bytes"]

    # -- body with the parsed index resident: frame open, header, entries, regions
    engine._clear_partial_cache()
    if drop:
        drop_page_cache(frame_file)
    before = rchar()
    started = NOW()
    fetched = engine._partial_postings(record, token_ids)
    out["t_body_us"] = us(NOW() - started)
    out["b_frame_read"] = rchar() - before
    if fetched is None:
        raise RuntimeError("partial read fell back on the measured cell")
    out["frames_read"] = len(engine.last_frame_read_ranges)
    out["b_frame_ranges"] = sum(end - start for start, end in engine.last_frame_read_ranges)
    out["b_entries"] = index.last_index_bytes
    out["blocks_fetched"] = len(
        {blk for blk in range(index.n_blocks)} & _blocks_touched(index, token_ids)
    )

    # -- query work alone
    lists = [fetched.get(token_id) for token_id in token_ids]
    started = NOW()
    starts = engine._occurrences_from_lists(lists)
    out["t_query_us"] = us(NOW() - started)
    out["query_hits"] = len(starts)

    # -- full path: read alone, then decode alone
    engine._frame_cache.clear()
    if drop:
        drop_page_cache(frame_file)
    started = NOW()
    raw = frame_file.read_bytes()
    out["t_full_read_us"] = us(NOW() - started)
    started = NOW()
    decode_frame(raw, expected_sha256=digest, vocab_size=len(engine._vocab_list))
    out["t_full_decode_us"] = us(NOW() - started)

    # -- per-region decode and digest at this frame's own block sizes
    scan = partial_frame.scan_frame(raw)
    records = scan["records"]
    identity = partial_frame.frame_identity(raw)
    regions = []
    for position in range(0, len(records), block_records):
        start = records[position][1]
        end = (
            records[position + block_records][1]
            if position + block_records < len(records)
            else scan["postings_end"]
        )
        regions.append(
            (
                position // block_records,
                start - scan["postings_start"],
                end - start,
                records[position][0],
                raw[start:end],
            )
        )
    decode_us = []
    digest_us = []
    for block, offset, span, first_id, payload in regions:
        started = NOW()
        partial_frame._decode_region(
            payload,
            first_id=first_id,
            n_tokens=scan["n_tokens"],
            block_size=scan["block_size"],
            vocab_size=len(engine._vocab_list),
        )
        decode_us.append(us(NOW() - started))
        started = NOW()
        partial_frame.region_digest(identity, block, offset, span, first_id, payload)
        digest_us.append(us(NOW() - started))
    out["region_count"] = len(regions)
    out["region_bytes_mean"] = (
        sum(item[2] for item in regions) / len(regions) if regions else 0.0
    )
    out["t_region_decode_us_mean"] = statistics.fmean(decode_us) if decode_us else 0.0
    out["t_region_decode_us_total"] = sum(decode_us)
    out["t_region_digest_us_mean"] = statistics.fmean(digest_us) if digest_us else 0.0
    out["t_region_digest_us_total"] = sum(digest_us)
    out["selectivity_bytes"] = out["b_frame_ranges"] / out["frame_bytes"]
    out["selectivity_blocks"] = out["blocks_fetched"] / max(1, out["n_blocks"])
    out["selectivity_records"] = len(set(int(token_id) for token_id in token_ids)) / max(
        1, out["n_distinct"]
    )
    return out


def _blocks_touched(index, token_ids) -> set[int]:
    """Blocks a set of token ids must hit, from the side-car's own entries.

    Reconstructed from record ids only, so it is a check on the fetch count and
    not a second timing.
    """
    wanted = sorted({int(token_id) for token_id in token_ids})
    entries = []
    with open(index.path, "rb") as handle:
        handle.seek(partial_frame.HEADER_BYTES)
        raw = handle.read(partial_frame.ENTRY_BYTES * index.n_blocks)
    import struct

    for block in range(index.n_blocks):
        chunk = raw[block * partial_frame.ENTRY_BYTES : (block + 1) * partial_frame.ENTRY_BYTES]
        _offset, _span, first_id = struct.unpack("<III", chunk[:12])
        entries.append((block, first_id))
    touched = set()
    for token_id in wanted:
        best = None
        for block, first_id in entries:
            if first_id <= token_id:
                best = block
            else:
                break
        if best is not None:
            touched.add(best)
    return touched


def setup_costs(store: Path, records: list[dict]) -> dict:
    """Per-frame preprocessing cost: build the side-car, then write it durably."""
    engine = Engine(store, write=True, frame_block_records=BLOCK_RECORDS)
    workdir = store / "setup-scratch"
    workdir.mkdir(exist_ok=True)
    build_us = {}
    write_us = {}
    bytes_map = {}
    try:
        for record in records:
            digest = record["frame_sha256"]
            blob = _frame_path(store, digest).read_bytes()
            started = NOW()
            data = partial_frame.build_index(blob, block_records=BLOCK_RECORDS)
            build_us[digest] = us(NOW() - started)
            target = workdir / f"{digest}.pbi"
            started = NOW()
            partial_frame.write_index(target, data)
            write_us[digest] = us(NOW() - started)
            bytes_map[digest] = len(data)
            target.unlink()
    finally:
        engine.close()
        try:
            workdir.rmdir()
        except OSError:
            pass
    return {
        "build_us": build_us,
        "write_us": write_us,
        "sidecar_bytes": bytes_map,
        "build_mean_us": statistics.fmean(build_us.values()),
        "write_mean_us": statistics.fmean(write_us.values()),
        "total_mean_us": statistics.fmean(build_us.values())
        + statistics.fmean(write_us.values()),
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
