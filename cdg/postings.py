"""Persisted positional frames, vocabulary and canonical varints.

Format ``cdg-index/1``
======================

A *frame* is the complete positional representation of one revision, stored
independently of the source bytes:

``MAGIC(8) VERSION(1) FLAGS(1)``
    ``MAGIC = b"CDGIDX1\\n"``, ``VERSION = 1``; flag bit 0 selects block
    checkpoints.
``uvarint n_positions``, ``uvarint n_distinct``, ``uvarint block_size``
    Number of tokens in the revision, number of distinct tokens, and the block
    size used for position checkpoints (0 when absent).
Per distinct token, in strictly increasing id order:
    ``uvarint id_delta`` (id - previous_id - 1), ``uvarint n``, then either a
    plain gap stream (``gap = position - previous_position - 1``) or, when
    checkpointed, ``ceil(n / block_size)`` absolute block starts each followed
    by the within-block gaps.
Spans for every position in order:
    ``uvarint start_delta`` (start - previous_start), ``uvarint length``.
    A span is the half-open byte interval of the original source.
``sha256(payload)`` (32 bytes)
    Digest of every preceding byte.

Decoding rejects truncation, non-canonical varints, out-of-range positions,
unsorted token ids, span/position count disagreement, bad digests and unknown
versions.  Nothing is "repaired" silently.

Why gaps: positional postings are dominated by small differences between
successive occurrences, so a byte-aligned varint gap stream is a strong and
simple baseline.  Block checkpoints trade a few bytes for random access to a
block of positions; ``benchmarks/integrated/baselines.py`` measures that trade
off rather than assuming it pays.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable, Mapping

from .errors import CorruptionError, SchemaError

MAGIC = b"CDGIDX1\n"
VOCAB_MAGIC = b"CDGVOC1\n"
FORMAT_VERSION = 1
DIGEST_BYTES = 32
MAX_VARINT = 1 << 63


# ------------------------------------------------------------------ varints


def put_uvarint(out: bytearray, value: int) -> None:
    """Append a canonical unsigned LEB128 value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("varint value must be int")
    if value < 0 or value >= MAX_VARINT:
        raise ValueError("varint out of range")
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


def uvarint_bytes(value: int) -> bytes:
    out = bytearray()
    put_uvarint(out, value)
    return bytes(out)


def read_uvarint(data: bytes | bytearray | memoryview, offset: int) -> tuple[int, int]:
    """Read one canonical varint; return ``(value, next_offset)``."""
    value = 0
    shift = 0
    start = offset
    length = len(data)
    while True:
        if offset >= length:
            raise CorruptionError("truncated varint")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            if value >= MAX_VARINT:
                raise CorruptionError("varint out of range")
            if offset - start != len(uvarint_bytes(value)):
                raise CorruptionError("non-canonical varint")
            return value, offset
        shift += 7
        if shift > 70:
            raise CorruptionError("varint exceeds 64-bit range")


# ------------------------------------------------------------------ frames


@dataclass(frozen=True, slots=True)
class Frame:
    """Decoded positional frame of one revision."""

    n_tokens: int
    positions: Mapping[int, tuple[int, ...]]
    spans: tuple[tuple[int, int], ...]
    block_size: int = 0

    def postings_bytes(self) -> int:
        return sum(2 * len(values) for values in self.positions.values())

    def __post_init__(self) -> None:
        if self.n_tokens < 0:
            raise ValueError("negative token count")
        if len(self.spans) != self.n_tokens:
            raise ValueError("span count must equal token count")
        for token_id, values in self.positions.items():
            if token_id < 0:
                raise ValueError("negative token id")
            previous = -1
            for position in values:
                if position <= previous:
                    raise ValueError("positions must be strictly increasing")
                if position >= self.n_tokens:
                    raise ValueError("position out of range")
                previous = position


def encode_frame(
    positions: Mapping[int, Iterable[int]],
    spans: Iterable[tuple[int, int]],
    n_tokens: int,
    *,
    block_size: int = 0,
) -> bytes:
    """Serialize a frame.  ``block_size > 0`` enables position checkpoints."""
    span_list = tuple(spans)
    if len(span_list) != n_tokens:
        raise ValueError("span count must equal token count")
    out = bytearray()
    out += MAGIC
    out.append(FORMAT_VERSION)
    out.append(1 if block_size else 0)
    distinct = len(positions)
    put_uvarint(out, n_tokens)
    put_uvarint(out, distinct)
    put_uvarint(out, block_size)

    items = sorted(positions.items())
    previous_id = -1
    total_positions = 0
    for token_id, raw_positions in items:
        if token_id <= previous_id:
            raise ValueError("token ids must be strictly increasing")
        values = tuple(raw_positions)
        if not values:
            raise ValueError("empty posting for a distinct token")
        previous = -1
        for position in values:
            if position <= previous:
                raise ValueError("positions must be strictly increasing")
            if position >= n_tokens:
                raise ValueError("position out of range")
            previous = position
        put_uvarint(out, token_id - previous_id - 1)
        put_uvarint(out, len(values))
        if block_size:
            for block_start in range(0, len(values), block_size):
                block = values[block_start : block_start + block_size]
                put_uvarint(out, block[0])
                previous = block[0]
                for position in block[1:]:
                    put_uvarint(out, position - previous - 1)
                    previous = position
        else:
            previous = -1
            for position in values:
                put_uvarint(out, position - previous - 1)
                previous = position
        previous_id = token_id
        total_positions += len(values)

    put_uvarint(out, len(span_list))
    previous_start = 0
    for index, span in enumerate(span_list):
        start, end = int(span[0]), int(span[1])
        if start < previous_start:
            raise ValueError("spans must be in source order")
        if end <= start:
            raise ValueError("span must be non-empty")
        put_uvarint(out, start - previous_start)
        put_uvarint(out, end - start)
        previous_start = start
    if total_positions > n_tokens:
        raise ValueError("more postings than tokens")
    out += hashlib.sha256(bytes(out)).digest()
    return bytes(out)


def _decode_failure(message: str) -> CorruptionError:
    return CorruptionError(f"frame: {message}")


def decode_frame(
    blob: bytes,
    *,
    expected_sha256: str | None = None,
    vocab_size: int | None = None,
) -> Frame:
    """Decode and fully validate a frame; raise on any inconsistency."""
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        raise TypeError("frame must be bytes-like")
    data = bytes(blob)
    if len(data) < len(MAGIC) + 2 + DIGEST_BYTES:
        raise _decode_failure("truncated header")
    if not data.startswith(MAGIC):
        raise SchemaError("frame magic mismatch")
    if expected_sha256 is not None:
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256:
            raise CorruptionError(
                f"frame digest mismatch: expected {expected_sha256}, got {actual}"
            )
    payload, digest = data[:-DIGEST_BYTES], data[-DIGEST_BYTES:]
    if hashlib.sha256(payload).digest() != digest:
        raise CorruptionError("frame payload digest mismatch")
    version = payload[len(MAGIC)]
    if version != FORMAT_VERSION:
        raise SchemaError(f"unsupported frame version {version}")
    flags = payload[len(MAGIC) + 1]
    if flags & ~1:
        raise SchemaError(f"unsupported frame flags {flags}")
    checkpointed = bool(flags & 1)

    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(payload, offset)
    n_distinct, offset = read_uvarint(payload, offset)
    block_size, offset = read_uvarint(payload, offset)
    if checkpointed and block_size == 0:
        raise _decode_failure("checkpoint flag without block size")
    if not checkpointed and block_size != 0:
        raise _decode_failure("block size without checkpoint flag")
    if n_distinct > n_tokens and n_tokens >= 0:
        raise _decode_failure("more distinct tokens than tokens")

    positions: dict[int, tuple[int, ...]] = {}
    previous_id = -1
    total = 0
    for _ in range(n_distinct):
        delta, offset = read_uvarint(payload, offset)
        token_id = previous_id + delta + 1
        if vocab_size is not None and token_id >= vocab_size:
            raise _decode_failure(f"token id {token_id} outside vocabulary")
        count, offset = read_uvarint(payload, offset)
        if count == 0:
            raise _decode_failure("empty posting")
        values: list[int] = []
        if checkpointed:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                first, offset = read_uvarint(payload, offset)
                if values and first <= values[-1]:
                    raise _decode_failure("block starts not increasing")
                if first >= n_tokens:
                    raise _decode_failure("block start out of range")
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
        for position in values:
            if position >= n_tokens:
                raise _decode_failure("position out of range")
        positions[token_id] = tuple(values)
        previous_id = token_id
        total += count
    if total != n_tokens:
        raise _decode_failure(f"postings cover {total} of {n_tokens} tokens")

    span_count, offset = read_uvarint(payload, offset)
    if span_count != n_tokens:
        raise _decode_failure("span count disagrees with token count")
    spans: list[tuple[int, int]] = []
    previous_start = 0
    for _ in range(span_count):
        delta, offset = read_uvarint(payload, offset)
        length, offset = read_uvarint(payload, offset)
        start = previous_start + delta
        if length == 0:
            raise _decode_failure("zero-length span")
        spans.append((start, start + length))
        previous_start = start
    if offset != len(payload):
        raise _decode_failure("trailing bytes")
    return Frame(
        n_tokens=n_tokens,
        positions=positions,
        spans=tuple(spans),
        block_size=block_size,
    )


# ------------------------------------------------------------------ vocabulary


def encode_vocab(tokens: Iterable[str]) -> bytes:
    values = tuple(tokens)
    out = bytearray(VOCAB_MAGIC)
    out.append(FORMAT_VERSION)
    put_uvarint(out, len(values))
    seen: set[str] = set()
    for token in values:
        if not isinstance(token, str) or not token:
            raise ValueError("vocabulary entries must be non-empty str")
        if token in seen:
            raise ValueError("duplicate vocabulary entry")
        seen.add(token)
        raw = token.encode("utf-8")
        put_uvarint(out, len(raw))
        out += raw
    out += hashlib.sha256(bytes(out)).digest()
    return bytes(out)


def decode_vocab(blob: bytes, *, expected_sha256: str | None = None) -> tuple[str, ...]:
    data = bytes(blob)
    if len(data) < len(VOCAB_MAGIC) + 1 + DIGEST_BYTES:
        raise CorruptionError("vocabulary: truncated header")
    if not data.startswith(VOCAB_MAGIC):
        raise SchemaError("vocabulary magic mismatch")
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256:
        raise CorruptionError("vocabulary digest mismatch")
    payload, digest = data[:-DIGEST_BYTES], data[-DIGEST_BYTES:]
    if hashlib.sha256(payload).digest() != digest:
        raise CorruptionError("vocabulary payload digest mismatch")
    version = payload[len(VOCAB_MAGIC)]
    if version != FORMAT_VERSION:
        raise SchemaError(f"unsupported vocabulary version {version}")
    offset = len(VOCAB_MAGIC) + 1
    count, offset = read_uvarint(payload, offset)
    values: list[str] = []
    seen: set[str] = set()
    for _ in range(count):
        size, offset = read_uvarint(payload, offset)
        if size == 0 or offset + size > len(payload):
            raise CorruptionError("vocabulary: invalid entry length")
        try:
            token = payload[offset : offset + size].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CorruptionError("vocabulary: invalid UTF-8 entry") from exc
        offset += size
        if token in seen:
            raise CorruptionError("vocabulary: duplicate entry")
        seen.add(token)
        values.append(token)
    if offset != len(payload):
        raise CorruptionError("vocabulary: trailing bytes")
    return tuple(values)
