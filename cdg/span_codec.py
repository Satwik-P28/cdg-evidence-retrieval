"""Packed, delta-encoded source-span tables.

The retrieval arms need a token-index to source-byte mapping for every
revision.  The original table used one varint per delta and one per length,
which stores a typical ASCII code span in 2-4 bytes plus varint continuation
overhead.  This module keeps several *lossless* representations so the baseline
is not penalised by a deliberately weak side table:

``varint``        previous format: uvarint start delta, uvarint length.
``bitpacked``     first start + fixed-width delta and length bit streams.
``delta16``       first start + uint16 deltas and lengths, with an escape block
                  for values that do not fit.
``packed32``      absolute uint32 start/end pairs (control, not expected to win).
``zstd_varint``   zstd-compressed varint stream (only when zstandard is present).

All codecs reject truncation, impossible offsets, non-monotone starts and
over-long records.  Decoding returns exactly the ``(start, end)`` tuples that
were encoded, so the oracle comparison is unchanged.
"""

from __future__ import annotations

import struct
from typing import Iterable, Sequence

from .errors import CorruptionError
from .postings import put_uvarint, read_uvarint

CODECS = ("varint", "bitpacked", "delta16", "packed32", "zstd_varint")
DEFAULT = "bitpacked"
_HEADER = 0x534E5031  # SNP1


def _write_bits(values: Sequence[int], width: int) -> bytes:
    if width == 0:
        return b""
    accumulator = 0
    bits = 0
    out = bytearray()
    for value in values:
        if value < 0 or value >= (1 << width):
            raise ValueError("bit-packed value does not fit its width")
        accumulator |= value << bits
        bits += width
        while bits >= 8:
            out.append(accumulator & 0xFF)
            accumulator >>= 8
            bits -= 8
    if bits:
        out.append(accumulator & 0xFF)
    return bytes(out)


def _read_bits(data: bytes, width: int, count: int) -> list[int]:
    if width == 0:
        return [0] * count
    needed = (width * count + 7) // 8
    if len(data) != needed:
        raise CorruptionError("bit-packed span payload has the wrong length")
    values: list[int] = []
    accumulator = 0
    bits = 0
    offset = 0
    mask = (1 << width) - 1
    for _ in range(count):
        while bits < width:
            accumulator |= data[offset] << bits
            offset += 1
            bits += 8
        values.append(accumulator & mask)
        accumulator >>= width
        bits -= width
    return values


def _width(maximum: int) -> int:
    return 0 if maximum <= 0 else maximum.bit_length()


def _varint_payload(spans: Sequence[tuple[int, int]]) -> bytes:
    out = bytearray()
    previous = 0
    for start, end in spans:
        if start < previous or end < start:
            raise ValueError("spans must be sorted and non-negative")
        put_uvarint(out, start - previous)
        put_uvarint(out, end - start)
        previous = start
    return bytes(out)


def _decode_varint(payload: bytes) -> list[tuple[int, int]]:
    spans = []
    offset = 0
    previous = 0
    while offset < len(payload):
        delta, offset = read_uvarint(payload, offset)
        length, offset = read_uvarint(payload, offset)
        start = previous + delta
        spans.append((start, start + length))
        previous = start
    return spans


def _normalise(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    values = [(int(start), int(end)) for start, end in spans]
    previous = 0
    for start, end in values:
        if start < previous or end < start or start < 0:
            raise ValueError("spans must be sorted, non-negative and non-overlapping in start order")
        previous = start
    return values


def encode(spans: Iterable[tuple[int, int]], codec: str = DEFAULT) -> bytes:
    values = _normalise(spans)
    if codec == "varint":
        return _varint_payload(values)
    if codec == "packed32":
        payload = b"".join(struct.pack("<II", start, end) for start, end in values)
        return struct.pack("<I", _HEADER) + struct.pack("<I", len(values)) + payload
    if codec == "bitpacked":
        if not values:
            return struct.pack("<II", _HEADER, 0)
        first = values[0][0]
        deltas = [0] + [start - values[index - 1][0] for index, (start, _) in enumerate(values[1:], 1)]
        lengths = [end - start for start, end in values]
        delta_width = _width(max(deltas))
        length_width = _width(max(lengths))
        head = bytearray(struct.pack("<II", _HEADER, len(values)))
        put_uvarint(head, first)
        head.append(delta_width)
        head.append(length_width)
        head += _write_bits(deltas, delta_width)
        head += _write_bits(lengths, length_width)
        return bytes(head)
    if codec == "delta16":
        if not values:
            return struct.pack("<II", _HEADER, 0)
        first = values[0][0]
        deltas = []
        previous = first
        for start, _ in values:
            deltas.append(start - previous)
            previous = start
        lengths = [end - start for start, end in values]
        wide = max(deltas) > 0xFFFF or max(lengths) > 0xFFFF
        head = bytearray(struct.pack("<II", _HEADER, len(values)))
        put_uvarint(head, first)
        head.append(1 if wide else 0)
        if wide:
            head += struct.pack("<I", len(values))
            head += struct.pack("<" + "I" * len(values), *deltas)
            head += struct.pack("<" + "I" * len(values), *lengths)
        else:
            head += struct.pack("<H", len(values))
            head += struct.pack("<" + "H" * len(values), *deltas)
            head += struct.pack("<" + "H" * len(values), *lengths)
        return bytes(head)
    if codec == "zstd_varint":
        payload = _varint_payload(values)
        try:
            import zstandard
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError("zstd_varint requires the zstandard package") from exc
        compressed = zstandard.ZstdCompressor(level=9).compress(payload)
        return struct.pack("<II", _HEADER, len(values)) + struct.pack("<I", len(payload)) + compressed
    raise ValueError(f"unknown span codec {codec!r}")


def decode(blob: bytes, codec: str = DEFAULT) -> list[tuple[int, int]]:
    data = bytes(blob)
    if codec == "varint":
        return _decode_varint(data)
    if len(data) < 8:
        raise CorruptionError("span payload is truncated")
    magic, count = struct.unpack_from("<II", data, 0)
    if magic != _HEADER:
        raise CorruptionError("span payload magic mismatch")
    if count > 10_000_000:
        raise CorruptionError("span payload count is implausible")
    if codec == "packed32":
        if len(data) != 8 + count * 8:
            raise CorruptionError("packed32 span payload length mismatch")
        spans = []
        previous = 0
        for index in range(count):
            start, end = struct.unpack_from("<II", data, 8 + index * 8)
            if start < previous or end < start:
                raise CorruptionError("packed32 spans are not sorted")
            spans.append((start, end))
            previous = start
        return spans
    if codec == "bitpacked":
        if count == 0:
            if len(data) != 8:
                raise CorruptionError("empty bitpacked payload has trailing bytes")
            return []
        offset = 8
        first, offset = read_uvarint(data, offset)
        if offset + 2 > len(data):
            raise CorruptionError("bitpacked span header is truncated")
        delta_width = data[offset]
        length_width = data[offset + 1]
        offset += 2
        if delta_width > 32 or length_width > 32:
            raise CorruptionError("bitpacked width is out of range")
        delta_bytes = (delta_width * count + 7) // 8
        length_bytes = (length_width * count + 7) // 8
        if offset + delta_bytes + length_bytes != len(data):
            raise CorruptionError("bitpacked span payload length mismatch")
        deltas = _read_bits(data[offset : offset + delta_bytes], delta_width, count)
        lengths = _read_bits(
            data[offset + delta_bytes : offset + delta_bytes + length_bytes],
            length_width,
            count,
        )
        spans = []
        previous = first
        for index, (delta, length) in enumerate(zip(deltas, lengths)):
            start = previous if index == 0 else previous + delta
            spans.append((start, start + length))
            previous = start
        return spans
    if codec == "delta16":
        if count == 0:
            if len(data) != 8:
                raise CorruptionError("empty delta16 payload has trailing bytes")
            return []
        offset = 8
        first, offset = read_uvarint(data, offset)
        if offset >= len(data):
            raise CorruptionError("delta16 header is truncated")
        wide = data[offset]
        offset += 1
        if wide not in (0, 1):
            raise CorruptionError("delta16 width flag is invalid")
        item_size = 4 if wide else 2
        count_size = item_size
        if offset + count_size + count * 2 * item_size != len(data):
            raise CorruptionError("delta16 payload length mismatch")
        declared = struct.unpack_from("<H" if not wide else "<I", data, offset)[0]
        offset += item_size
        if declared != count:
            raise CorruptionError("delta16 count disagrees with header")
        fmt = "<" + ("I" if wide else "H") * count
        deltas = struct.unpack_from(fmt, data, offset)
        lengths = struct.unpack_from(fmt, data, offset + count * item_size)
        spans = []
        previous = first
        for index, (delta, length) in enumerate(zip(deltas, lengths)):
            start = previous if index == 0 else previous + delta
            spans.append((start, start + length))
            previous = start
        return spans
    if codec == "zstd_varint":
        if len(data) < 12:
            raise CorruptionError("zstd span payload is truncated")
        raw_len = struct.unpack_from("<I", data, 8)[0]
        if raw_len > 64 * 1024 * 1024:
            raise CorruptionError("zstd span payload is implausibly large")
        try:
            import zstandard
        except ImportError as exc:  # pragma: no cover
            raise CorruptionError("zstd span payload requires zstandard") from exc
        try:
            payload = zstandard.ZstdDecompressor().decompress(
                data[12:], max_output_size=raw_len
            )
        except Exception as exc:
            raise CorruptionError(f"zstd span payload failed to decompress: {exc}") from exc
        if len(payload) != raw_len:
            raise CorruptionError("zstd span payload length mismatch")
        spans = _decode_varint(payload)
        if len(spans) != count:
            raise CorruptionError("zstd span count disagrees with header")
        return spans
    raise ValueError(f"unknown span codec {codec!r}")
