# CDG-COLD-001 baseline: the v2 whole-directory index, kept only for comparison.
#
# Extracted verbatim from cdg/partial_frame.py at commit b3fb2bd (the head of
# draft PR #173 before the selectively readable v3 format).  It reads the whole
# side-car on every lookup, which is the cost the v3 format removes.  Product
# code no longer imports this module; research/cdg-cold-001/index_read.py does,
# to measure both formats on the same frames.
"""Block-indexed partial reads of a positional frame (experimental).

A ``cdg-index/1`` frame is one blob whose trailing SHA-256 covers every byte, so
:func:`cdg.postings.decode_frame` must read *and parse* all of it even when a
query names only a few posting lists.  On the CDG-EXP-001 corpus one cold frame
cost 14.27 ms and a count query needed one to eight posting lists out of
thousands.

This module adds a **derived side-car index** (never a replacement for the
frame) that maps a block of ``block_records`` consecutive posting records to its
byte range in the frame.  A reader can then fetch, verify and parse only the
blocks that hold the token ids it was asked for.

Integrity contract, stated exactly:

* the side-car carries the frame's content address, and the caller passes the
  identity it holds from the committed generation (``record["frame_sha256"]``).
  A side-car built for a different frame is rejected before any byte is served;
* every block digest is computed over ``domain || frame identity || block index
  || region``, so a block cannot be moved to another frame or another position
  without failing verification;
* the side-car has its own trailing digest, so its offsets are verified;
* the frame's own header is read and compared with the side-car, so the counts
  and the postings boundary are checked against the real file;
* the **whole-frame** digest is *not* verified by a partial read.  Proving it
  from a subset of blocks needs a Merkle tree over the frame, which this format
  does not claim, so a change outside the fetched regions is not detected.  This
  is the same limit ``FrameSourceStore.get_span`` already documents.

The default engine path (``frame_read="full"``) is unchanged and still verifies
the whole-frame digest.
"""

from __future__ import annotations

import hashlib
import os
from bisect import bisect_right
from pathlib import Path

from cdg.errors import CorruptionError
from cdg.postings import (
    DIGEST_BYTES,
    FORMAT_VERSION,
    MAGIC,
    read_uvarint,
    uvarint_bytes,
)

INDEX_MAGIC = b"CDGPB2\n"
# Domain separation for a block region digest: a region digest is only valid for
# the frame identity and block position it was built for.
REGION_DOMAIN = b"cdg-pblock/2\x00"
DEFAULT_BLOCK_RECORDS = 32
MIN_BLOCK_RECORDS = 1
MAX_BLOCK_RECORDS = 4096


def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


# ------------------------------------------------------------------ layout


def scan_frame(blob: bytes) -> dict:
    """Return the frame's section boundaries and one entry per posting record.

    The scan uses the same varint reader as ``decode_frame``, so a frame this
    function accepts is one the frame decoder accepts too.
    """
    if not isinstance(blob, (bytes, bytearray)):
        raise TypeError("frame blob must be bytes")
    data = bytes(blob)
    if len(data) < len(MAGIC) + 2 + 3 + DIGEST_BYTES:
        raise CorruptionError("frame: truncated header")
    if not data.startswith(MAGIC):
        raise CorruptionError("frame magic mismatch")
    if data[len(MAGIC)] != FORMAT_VERSION:
        raise CorruptionError("frame: unsupported version")
    flags = data[len(MAGIC) + 1]
    if flags & ~1:
        raise CorruptionError("frame: unsupported flags")
    checkpointed = bool(flags & 1)
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(data, offset)
    n_distinct, offset = read_uvarint(data, offset)
    block_size, offset = read_uvarint(data, offset)
    if checkpointed and block_size == 0:
        raise CorruptionError("frame: checkpoint flag without block size")
    if not checkpointed and block_size != 0:
        raise CorruptionError("frame: block size without checkpoint flag")
    postings_start = offset
    records: list[tuple[int, int, int]] = []
    previous_id = -1
    total = 0
    for _ in range(n_distinct):
        start = offset
        delta, offset = read_uvarint(data, offset)
        token_id = previous_id + delta + 1
        count, offset = read_uvarint(data, offset)
        if count == 0:
            raise CorruptionError("frame: empty posting")
        if block_size:
            blocks = (count + block_size - 1) // block_size
            seen = 0
            for block_index in range(blocks):
                _first, offset = read_uvarint(data, offset)
                take = min(block_size, count - block_index * block_size)
                for _inner in range(take - 1):
                    _gap, offset = read_uvarint(data, offset)
                seen += take
            if seen != count:
                raise CorruptionError("frame: postings do not close")
        else:
            for _inner in range(count):
                _gap, offset = read_uvarint(data, offset)
        records.append((token_id, start, offset))
        previous_id = token_id
        total += count
    postings_end = offset
    if total != n_tokens:
        raise CorruptionError("frame: postings do not cover every token")
    span_count, offset = read_uvarint(data, offset)
    if span_count != n_tokens:
        raise CorruptionError("frame: span count disagrees with token count")
    previous_start = 0
    for _ in range(span_count):
        delta, offset = read_uvarint(data, offset)
        length, offset = read_uvarint(data, offset)
        if length == 0:
            raise CorruptionError("frame: zero-length span")
        previous_start = previous_start + delta
    spans_end = offset
    if len(data) - spans_end != DIGEST_BYTES:
        raise CorruptionError("frame: unexpected trailing bytes")
    return {
        "n_tokens": n_tokens,
        "n_distinct": n_distinct,
        "block_size": block_size,
        "postings_start": postings_start,
        "postings_end": postings_end,
        "spans_start": postings_end,
        "spans_end": spans_end,
        "records": records,
    }


def frame_identity(blob: bytes) -> bytes:
    """The frame's content address, the same digest the manifest commits to."""
    return _sha256(bytes(blob))


def region_digest(frame_digest: bytes, block: int, region: bytes) -> bytes:
    """Digest of one block region, bound to the frame identity and position."""
    return _sha256(REGION_DOMAIN + frame_digest + uvarint_bytes(block) + region)


def build_index(blob: bytes, *, block_records: int = DEFAULT_BLOCK_RECORDS) -> bytes:
    """Build the side-car index for one frame blob.

    The index carries the frame's content address and every block digest is
    computed over it, so an index cannot be moved to another frame, and a block
    cannot be moved to another position, without failing verification.
    """
    if (
        not isinstance(block_records, int)
        or isinstance(block_records, bool)
        or not MIN_BLOCK_RECORDS <= block_records <= MAX_BLOCK_RECORDS
    ):
        raise ValueError("block_records must be an int in [1, 4096]")
    data = bytes(blob)
    digest = frame_identity(data)
    scan = scan_frame(data)
    records = scan["records"]
    postings_end = scan["postings_end"]
    blocks = [
        records[start : start + block_records]
        for start in range(0, len(records), block_records)
    ]
    out = bytearray(INDEX_MAGIC)
    out += digest
    last_id = records[-1][0] if records else -1
    for value in (
        scan["n_tokens"],
        scan["n_distinct"],
        scan["block_size"],
        scan["postings_start"],
        postings_end,
        last_id,
        block_records,
        len(blocks),
    ):
        out += uvarint_bytes(int(value))
    for position, block in enumerate(blocks):
        region_start = block[0][1]
        region_end = blocks[position + 1][0][1] if position + 1 < len(blocks) else postings_end
        out += uvarint_bytes(region_start)
        out += uvarint_bytes(block[0][0])
        out += region_digest(digest, position, data[region_start:region_end])
    out += _sha256(bytes(out))
    return bytes(out)


# ------------------------------------------------------------------ reading


def _decode_region(
    region: bytes,
    *,
    first_id: int,
    n_tokens: int,
    block_size: int,
    vocab_size: int | None,
) -> list[tuple[int, tuple[int, ...]]]:
    """Decode consecutive posting records from one verified block region.

    ``first_id`` is the absolute token id of the region's first record, so the
    first record's ``id_delta`` is checked against it instead of being resolved
    from a previous record the reader did not fetch.
    """
    out: list[tuple[int, tuple[int, ...]]] = []
    offset = 0
    length = len(region)
    previous_id: int | None = None
    while offset < length:
        delta, offset = read_uvarint(region, offset)
        if previous_id is None:
            # The first record's delta points at a token the reader did not
            # fetch; the block's own first id is the anchor.
            token_id = first_id
        else:
            token_id = previous_id + delta + 1
        if vocab_size is not None and token_id >= vocab_size:
            raise CorruptionError(f"frame block: token id {token_id} outside vocabulary")
        count, offset = read_uvarint(region, offset)
        if count == 0:
            raise CorruptionError("frame block: empty posting")
        values: list[int] = []
        if block_size:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                first, offset = read_uvarint(region, offset)
                if values and first <= values[-1]:
                    raise CorruptionError("frame block: block starts not increasing")
                if first >= n_tokens:
                    raise CorruptionError("frame block: block start out of range")
                values.append(first)
                take = min(block_size, count - block_index * block_size)
                previous = first
                for _inner in range(take - 1):
                    gap, offset = read_uvarint(region, offset)
                    previous = previous + gap + 1
                    values.append(previous)
        else:
            previous = -1
            for _inner in range(count):
                gap, offset = read_uvarint(region, offset)
                previous = previous + gap + 1
                values.append(previous)
        for position in values:
            if position >= n_tokens:
                raise CorruptionError("frame block: position out of range")
        out.append((token_id, tuple(values)))
        previous_id = token_id
    if offset != length:
        raise CorruptionError("frame block: region does not end on a record boundary")
    return out


class FrameBlockIndex:
    """Parsed side-car index for one frame.

    ``read_tokens`` records the byte ranges it fetched in ``last_ranges`` and
    their total in ``last_bytes_read`` so a test can compare the read set with
    an oracle instead of trusting the implementation.
    """

    def __init__(self, data: bytes, *, frame_digest: str | None = None):
        raw = bytes(data)
        if len(raw) < len(INDEX_MAGIC) + DIGEST_BYTES + DIGEST_BYTES or not raw.startswith(INDEX_MAGIC):
            raise CorruptionError("frame index: bad magic")
        payload, digest = raw[:-DIGEST_BYTES], raw[-DIGEST_BYTES:]
        if _sha256(payload) != digest:
            raise CorruptionError("frame index: digest mismatch")
        offset = len(INDEX_MAGIC)
        self.frame_identity = payload[offset : offset + DIGEST_BYTES]
        offset += DIGEST_BYTES
        self.frame_digest = self.frame_identity.hex()
        if frame_digest is not None and self.frame_digest != frame_digest:
            raise CorruptionError(
                "frame index belongs to another frame: "
                f"index names {self.frame_digest}, caller holds {frame_digest}"
            )
        self.n_tokens, offset = read_uvarint(payload, offset)
        self.n_distinct, offset = read_uvarint(payload, offset)
        self.block_size, offset = read_uvarint(payload, offset)
        self.postings_start, offset = read_uvarint(payload, offset)
        self.postings_end, offset = read_uvarint(payload, offset)
        self.last_id, offset = read_uvarint(payload, offset)
        self.block_records, offset = read_uvarint(payload, offset)
        n_blocks, offset = read_uvarint(payload, offset)
        if not MIN_BLOCK_RECORDS <= self.block_records <= MAX_BLOCK_RECORDS:
            raise CorruptionError("frame index: bad block size")
        if n_blocks == 0 and self.n_distinct:
            raise CorruptionError("frame index: no blocks for a non-empty frame")
        offsets: list[int] = []
        first_ids: list[int] = []
        digests: list[bytes] = []
        for _ in range(n_blocks):
            block_offset, offset = read_uvarint(payload, offset)
            first_id, offset = read_uvarint(payload, offset)
            if offset + DIGEST_BYTES > len(payload):
                raise CorruptionError("frame index: truncated block digest")
            digests.append(payload[offset : offset + DIGEST_BYTES])
            offset += DIGEST_BYTES
            if offsets and block_offset <= offsets[-1]:
                raise CorruptionError("frame index: block offsets not increasing")
            if first_ids and first_id <= first_ids[-1]:
                raise CorruptionError("frame index: block token ids not increasing")
            if not self.postings_start <= block_offset < self.postings_end:
                raise CorruptionError("frame index: block offset outside the postings")
            offsets.append(block_offset)
            first_ids.append(first_id)
        if offset != len(payload):
            raise CorruptionError("frame index: trailing bytes")
        if n_blocks and offsets[0] != self.postings_start:
            raise CorruptionError("frame index: first block does not start at the postings")
        self.n_blocks = n_blocks
        self.offsets = offsets
        self.first_ids = first_ids
        self.region_digests = digests
        self.index_bytes = len(raw)
        self.last_ranges: list[tuple[int, int]] = []
        self.last_bytes_read = 0

    # ------------------------------------------------------------- helpers

    @property
    def last_end_ranges(self) -> list[tuple[int, int]]:
        """The last read set as half-open ``(start, end)`` byte ranges."""
        return [(start, start + length) for start, length in self.last_ranges]

    def block_for(self, token_id: int) -> int | None:
        """Index of the block that could hold ``token_id`` (``None`` if absent)."""
        if token_id > self.last_id:
            return None
        position = bisect_right(self.first_ids, token_id) - 1
        return position if position >= 0 else None

    def region(self, block: int) -> tuple[int, int]:
        start = self.offsets[block]
        end = (
            self.offsets[block + 1]
            if block + 1 < self.n_blocks
            else self.postings_end
        )
        return start, end

    def header(self, handle: int) -> int:
        """Read and cross-check the frame header; return the bytes read."""
        length = self.postings_start
        raw = os.pread(handle, length, 0)
        if len(raw) < len(MAGIC) + 2:
            raise CorruptionError("frame: truncated header")
        offset = len(MAGIC) + 2
        n_tokens, offset = read_uvarint(raw, offset)
        n_distinct, offset = read_uvarint(raw, offset)
        block_size, offset = read_uvarint(raw, offset)
        if (
            raw[: len(MAGIC)] != MAGIC
            or n_tokens != self.n_tokens
            or n_distinct != self.n_distinct
            or block_size != self.block_size
            or offset != self.postings_start
        ):
            raise CorruptionError("frame index does not describe this frame")
        self.last_ranges.append((0, len(raw)))
        self.last_bytes_read += len(raw)
        return len(raw)

    # ------------------------------------------------------------- reading

    def read_tokens(
        self,
        path: str | os.PathLike[str],
        token_ids,
        *,
        vocab_size: int | None = None,
    ) -> dict[int, tuple[int, ...]]:
        """Return ``token_id -> positions`` for the requested ids that exist."""
        self.last_ranges = []
        self.last_bytes_read = 0
        wanted = set(int(token_id) for token_id in token_ids)
        if not wanted:
            return {}
        plan: dict[int, list[int]] = {}
        absent: set[int] = set()
        for token_id in wanted:
            if token_id < 0 or token_id >= (vocab_size if vocab_size is not None else 1 << 62):
                absent.add(token_id)
                continue
            block = self.block_for(token_id)
            if block is None:
                absent.add(token_id)
                continue
            plan.setdefault(block, []).append(token_id)
        out: dict[int, tuple[int, ...]] = {}
        try:
            handle = os.open(os.fspath(path), os.O_RDONLY)
        except FileNotFoundError as exc:
            raise CorruptionError(f"frame is missing: {path}") from exc
        try:
            self.header(handle)
            for block in sorted(plan):
                start, end = self.region(block)
                payload = os.pread(handle, end - start, start)
                self.last_ranges.append((start, len(payload)))
                self.last_bytes_read += len(payload)
                if len(payload) != end - start:
                    raise CorruptionError("frame block: short read")
                if region_digest(self.frame_identity, block, payload) != self.region_digests[block]:
                    raise CorruptionError("frame block failed its region digest")
                for token_id, values in _decode_region(
                    payload,
                    first_id=self.first_ids[block],
                    n_tokens=self.n_tokens,
                    block_size=self.block_size,
                    vocab_size=vocab_size,
                ):
                    if token_id in wanted:
                        out[token_id] = values
        finally:
            os.close(handle)
        return out

    def bytes_for(self, token_ids) -> int:
        """Bytes a lookup would fetch from the frame (without touching the disk)."""
        total = self.postings_start
        blocks = set()
        for token_id in token_ids:
            block = self.block_for(int(token_id)) if int(token_id) >= 0 else None
            if block is not None:
                blocks.add(block)
        for block in sorted(blocks):
            start, end = self.region(block)
            total += end - start
        return total


# ------------------------------------------------------------------ files


def index_path_for(frame_index_dir: Path, digest: str) -> Path:
    return Path(frame_index_dir) / digest[:2] / f"{digest}.pbi"


def write_index(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with open(temporary, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
