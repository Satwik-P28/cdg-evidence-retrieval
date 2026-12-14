"""Exact byte oracle for one query on one frame (CDG-COLD-001).

The oracle answers, at byte granularity: *which bytes of this frame does the
engine truly need to produce this answer?*

It is written independently of the mechanism code: it walks the documented
``cdg-index/1`` layout with its own loop, and every record range it reports is
then decoded and compared with ``cdg.postings.decode_frame`` — the engine's own
trusted decoder — so a wrong range cannot pass silently.

Needed bytes for a count query
    the frame header, plus one record per requested token id that exists.
Not needed
    every other record, the whole span section, and the trailing frame digest
    (a partial read cannot verify it, which is stated in the report).

For ``find_matches`` the span section cannot be read partially: each span start
is a delta from the previous start, so the prefix up to the last matched
position is required.  ``oracle_ranges(..., for_spans=True)`` reports that
prefix as needed.
"""

from __future__ import annotations

from cdg.postings import DIGEST_BYTES, MAGIC, decode_frame, read_uvarint


def oracle_ranges(
    blob: bytes,
    token_ids,
    *,
    for_spans: bool = False,
    last_position: int | None = None,
) -> dict:
    """Return the exact byte ranges a query needs, plus a decoded cross-check."""
    data = bytes(blob)
    if not data.startswith(MAGIC):
        raise ValueError("frame magic mismatch")
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(data, offset)
    n_distinct, offset = read_uvarint(data, offset)
    block_size, offset = read_uvarint(data, offset)
    postings_start = offset
    wanted = {int(token_id) for token_id in token_ids}
    found: dict[int, tuple[int, int]] = {}
    previous_id = -1
    for _ in range(n_distinct):
        start = offset
        delta, offset = read_uvarint(data, offset)
        token_id = previous_id + delta + 1
        count, offset = read_uvarint(data, offset)
        if block_size:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                _first, offset = read_uvarint(data, offset)
                take = min(block_size, count - block_index * block_size)
                for _inner in range(take - 1):
                    _gap, offset = read_uvarint(data, offset)
        else:
            for _inner in range(count):
                _gap, offset = read_uvarint(data, offset)
        if token_id in wanted:
            found[token_id] = (start, offset)
        previous_id = token_id
    postings_end = offset
    span_count, offset = read_uvarint(data, offset)
    if span_count != n_tokens:
        raise ValueError("span count disagrees with token count")
    spans_start = offset
    span_ranges: list[tuple[int, int]] = []
    previous_start = 0
    for _ in range(span_count):
        start = offset
        delta, offset = read_uvarint(data, offset)
        length, offset = read_uvarint(data, offset)
        previous_start = previous_start + delta
        span_ranges.append((start, offset))
    spans_end = offset
    if len(data) - spans_end != DIGEST_BYTES:
        raise ValueError("unexpected trailing bytes")

    ranges: list[tuple[int, int]] = [(0, postings_start)]
    ranges.extend(found[token_id] for token_id in sorted(found))
    if for_spans:
        limit = n_tokens if last_position is None else min(int(last_position), n_tokens - 1)
        if span_ranges:
            ranges.append((spans_start, span_ranges[limit][1]))

    frame = decode_frame(data)
    for token_id, (start, end) in found.items():
        if _decode_one(data, start, end, token_id, block_size) != frame.positions[token_id]:
            raise AssertionError(f"oracle range for token {token_id} decodes to other positions")

    needed = sum(end - start for start, end in ranges)
    return {
        "n_tokens": n_tokens,
        "n_distinct": n_distinct,
        "requested": len(wanted),
        "present": len(found),
        "ranges": tuple(ranges),
        "needed_bytes": needed,
        "frame_bytes": len(data),
        "postings_start": postings_start,
        "postings_end": postings_end,
        "spans_start": spans_start,
        "spans_end": spans_end,
    }


def _decode_one(data: bytes, start: int, end: int, token_id: int, block_size: int):
    """Decode one record in isolation, to prove the oracle range is exact."""
    offset = start
    delta, offset = read_uvarint(data, offset)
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
    if offset != end:
        raise AssertionError("oracle range does not end on a record boundary")
    if count == 0:
        raise AssertionError("empty posting")
    return tuple(values)


def covered(ranges, oracle_ranges) -> tuple[bool, int]:
    """Is every oracle byte covered by ``ranges``?  Return (ok, missed bytes)."""
    misses = 0
    for start, end in oracle_ranges:
        for point in (start, end - 1):
            if not any(low <= point < high for low, high in ranges):
                misses += 1
        # Byte-level coverage: walk the oracle range against the read ranges.
        position = start
        while position < end:
            span = None
            for low, high in ranges:
                if low <= position < high:
                    span = (low, high)
                    break
            if span is None:
                misses += 1
                break
            position = span[1]
    return misses == 0, misses


def byte_set(ranges) -> set[int]:
    out: set[int] = set()
    for start, end in ranges:
        out.update(range(start, end))
    return out
