#!/usr/bin/env python3
"""Three materially different partial-read mechanisms for one frame (CDG-COLD-001).

All three are *derived* structures: the frame file is never changed, and each
mechanism must return the same posting lists as ``decode_frame`` for the token
ids it was asked for.  They differ in the granularity of the read and in what
they pay for it.

C1 ``block``   (survivor candidate, product code in ``cdg/partial_frame.py``)
    A side-car maps a block of ``block_records`` consecutive posting records to
    its byte range, with a SHA-256 per block.  A read fetches the header plus one
    region per block that holds a requested token id.  Index cost: ~40 B per
    block.  Over-read: at most ``block_records`` records.

C2 ``token``
    A side-car maps every distinct token to the exact byte range of its record.
    A read fetches the whole directory, then one small read per requested token.
    Index cost: ~3-5 B per distinct token.  Over-read: one record per token, but
    the directory must be read in full to be searched.

C3 ``columns``
    The frame is split into a postings column and a spans column.  A count read
    fetches only the postings column and parses all of it: no spans bytes, no
    span parsing, but no reduction in posting over-read.  Index cost: one extra
    digest per frame; the split bytes add up to the frame plus 32 B.

The invariant every mechanism must not break
    for every query: the answer (counts per revision), the byte spans and the
    token ids stay identical, and the read set is a superset of the oracle.
"""

from __future__ import annotations

import hashlib
import os
from bisect import bisect_left, bisect_right

from cdg.errors import CorruptionError
from cdg.partial_frame import (
    FrameBlockIndex,
    build_index as build_block_index,
    scan_frame,
)
from cdg.postings import DIGEST_BYTES, FORMAT_VERSION, MAGIC, read_uvarint, uvarint_bytes

TOKEN_MAGIC = b"CDGPD1\n"
COLUMN_MAGIC = b"CDGPC1\n"


def _sha(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


# --------------------------------------------------------------------- C1


class BlockReader:
    """C1: coarse block index (the product implementation, used as-is)."""

    name = "c1-block"

    def __init__(self, digest: str, block_records: int):
        self.digest = digest
        self.block_records = block_records
        self.index_bytes = 0
        self.index_path = None
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0
        self._index = None
        self.last_ranges = []

    def build(self, frame_path, blob: bytes) -> None:
        data = build_block_index(blob, block_records=self.block_records)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_bytes(data)
        self.index_bytes = len(data)

    def reset(self) -> None:
        self._index = None
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0

    def read(self, frame_path, token_ids, vocab_size: int) -> dict[int, tuple[int, ...]]:
        # The v3 index is selectively readable: the constructor fetches the
        # header only, and ``read_tokens`` fetches the entries it probes.
        self._index = FrameBlockIndex(self.index_path, frame_digest=self.digest)
        postings = self._index.read_tokens(frame_path, token_ids, vocab_size=vocab_size)
        self.last_frame_ranges = list(self._index.last_end_ranges)
        self.last_frame_bytes = self._index.last_bytes_read
        self.last_index_bytes = self._index.last_index_bytes
        return postings


# --------------------------------------------------------------------- C2


def build_token_directory(blob: bytes) -> bytes:
    scan = scan_frame(blob)
    out = bytearray(TOKEN_MAGIC)
    for value in (scan["n_tokens"], scan["n_distinct"], scan["postings_start"]):
        out += uvarint_bytes(int(value))
    previous_id = -1
    previous_start = scan["postings_start"]
    for token_id, start, end in scan["records"]:
        out += uvarint_bytes(token_id - previous_id - 1)
        out += uvarint_bytes(start - previous_start)
        out += uvarint_bytes(end - start)
        previous_id = token_id
        previous_start = start
    out += _sha(bytes(out))
    return bytes(out)


def decode_postings_column(blob: bytes) -> tuple[int, dict[int, tuple[int, ...]]]:
    """Decode the header and every posting record of a postings-only column."""
    data = bytes(blob)
    payload, digest = data[:-DIGEST_BYTES], data[-DIGEST_BYTES:]
    if _sha(payload) != digest:
        raise CorruptionError("postings column: digest mismatch")
    if not payload.startswith(MAGIC):
        raise CorruptionError("postings column: bad magic")
    if payload[len(MAGIC)] != FORMAT_VERSION:
        raise CorruptionError("postings column: bad version")
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(payload, offset)
    n_distinct, offset = read_uvarint(payload, offset)
    block_size, offset = read_uvarint(payload, offset)
    positions: dict[int, tuple[int, ...]] = {}
    previous_id = -1
    for _ in range(n_distinct):
        delta, offset = read_uvarint(payload, offset)
        token_id = previous_id + delta + 1
        count, offset = read_uvarint(payload, offset)
        values: list[int] = []
        if block_size:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                first, offset = read_uvarint(payload, offset)
                values.append(first)
                take = min(block_size, count - block_index * block_size)
                previous = first
                for _inner in range(take - 1):
                    gap, offset = read_uvarint(payload, offset)
                    previous = previous + gap + 1
                    values.append(previous)
        else:
            previous = -1
            for _inner in range(count):
                gap, offset = read_uvarint(payload, offset)
                previous = previous + gap + 1
                values.append(previous)
        positions[token_id] = tuple(values)
        previous_id = token_id
    if offset != len(payload):
        raise CorruptionError("postings column: trailing bytes")
    return n_tokens, positions


class TokenReader:
    """C2: exact per-token directory."""

    name = "c2-token"

    def __init__(self, digest: str):
        self.digest = digest
        self.index_bytes = 0
        self.index_path = None
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0
        self._ids: list[int] = []
        self._ranges: list[tuple[int, int]] = []
        self._n_tokens = 0
        self._postings_start = 0

    def build(self, frame_path, blob: bytes) -> None:
        data = build_token_directory(blob)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_bytes(data)
        self.index_bytes = len(data)

    def reset(self) -> None:
        self._ids = []
        self._ranges = []
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0

    def _parse(self) -> None:
        data = self.index_path.read_bytes()
        self.last_index_bytes = len(data)
        if len(data) < len(TOKEN_MAGIC) + DIGEST_BYTES or not data.startswith(TOKEN_MAGIC):
            raise CorruptionError("token directory: bad magic")
        payload, digest = data[:-DIGEST_BYTES], data[-DIGEST_BYTES:]
        if _sha(payload) != digest:
            raise CorruptionError("token directory: digest mismatch")
        offset = len(TOKEN_MAGIC)
        self._n_tokens, offset = read_uvarint(payload, offset)
        n_distinct, offset = read_uvarint(payload, offset)
        self._postings_start, offset = read_uvarint(payload, offset)
        ids: list[int] = []
        ranges: list[tuple[int, int]] = []
        previous_id = -1
        previous_start = self._postings_start
        for _ in range(n_distinct):
            delta, offset = read_uvarint(payload, offset)
            start_delta, offset = read_uvarint(payload, offset)
            length, offset = read_uvarint(payload, offset)
            previous_id = previous_id + delta + 1
            previous_start = previous_start + start_delta
            ids.append(previous_id)
            ranges.append((previous_start, previous_start + length))
        if offset != len(payload):
            raise CorruptionError("token directory: trailing bytes")
        self._ids = ids
        self._ranges = ranges

    def read(self, frame_path, token_ids, vocab_size: int) -> dict[int, tuple[int, ...]]:
        self._parse()
        wanted = set(int(token_id) for token_id in token_ids)
        handle = os.open(os.fspath(frame_path), os.O_RDONLY)
        out: dict[int, tuple[int, ...]] = {}
        try:
            header = os.pread(handle, self._postings_start, 0)
            self.last_frame_ranges.append((0, len(header)))  # already (start, end)
            self.last_frame_bytes += len(header)
            for token_id in sorted(wanted):
                if not 0 <= token_id < vocab_size:
                    continue
                position = bisect_left(self._ids, token_id)
                if position == len(self._ids) or self._ids[position] != token_id:
                    continue
                start, end = self._ranges[position]
                raw = os.pread(handle, end - start, start)
                self.last_frame_ranges.append((start, start + len(raw)))
                self.last_frame_bytes += len(raw)
                if len(raw) != end - start:
                    raise CorruptionError("token directory: short read")
                decoded = _decode_one(raw, token_id, self._n_tokens)
                out[token_id] = decoded
        finally:
            os.close(handle)
        return out


def _decode_one(region: bytes, token_id: int, n_tokens: int) -> tuple[int, ...]:
    """Decode one record.  The token id comes from the directory, not the record.

    A record stores only a delta from the previous token id, so the id itself is
    the directory's claim; the digest of the directory is what makes that claim
    checkable.
    """
    offset = 0
    _delta, offset = read_uvarint(region, offset)
    count, offset = read_uvarint(region, offset)
    previous = -1
    values: list[int] = []
    for _ in range(count):
        gap, offset = read_uvarint(region, offset)
        previous = previous + gap + 1
        values.append(previous)
    if offset != len(region):
        raise CorruptionError("token directory record length is wrong")
    if values and values[-1] >= n_tokens:
        raise CorruptionError("token directory: position out of range")
    return tuple(values)


# --------------------------------------------------------------------- C3


def build_columns(blob: bytes) -> tuple[bytes, bytes]:
    scan = scan_frame(blob)
    postings_end = scan["postings_end"]
    pos = bytearray(blob[:postings_end])
    pos += _sha(bytes(pos))
    spans = bytes(blob[postings_end:])
    return bytes(pos), spans


class ColumnReader:
    """C3: postings and spans in separate columns."""

    name = "c3-columns"

    def __init__(self, digest: str):
        self.digest = digest
        self.index_bytes = 0
        self.pos_path = None
        self.span_path = None
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0
        self._positions = None
        self._n_tokens = 0

    def build(self, frame_path, blob: bytes) -> None:
        pos, spans = build_columns(blob)
        self.pos_path.parent.mkdir(parents=True, exist_ok=True)
        self.pos_path.write_bytes(pos)
        self.span_path.write_bytes(spans)
        self.index_bytes = len(pos) + len(spans) - len(blob)

    def reset(self) -> None:
        self._positions = None
        self.last_frame_ranges = []
        self.last_frame_bytes = 0
        self.last_index_bytes = 0

    def read(self, frame_path, token_ids, vocab_size: int) -> dict[int, tuple[int, ...]]:
        data = self.pos_path.read_bytes()
        self.last_frame_bytes = len(data)
        self.last_frame_ranges = [(0, len(data))]
        self._n_tokens, self._positions = decode_postings_column(data)
        wanted = set(int(token_id) for token_id in token_ids)
        return {
            token_id: self._positions[token_id]
            for token_id in wanted
            if token_id in self._positions
        }
