"""Block-indexed partial reads of a positional frame (experimental).

A ``cdg-index/1`` frame is one blob whose trailing SHA-256 covers every byte, so
:func:`cdg.postings.decode_frame` must read *and parse* all of it even when a
query names only a few posting lists.  On the CDG-EXP-001 corpus one cold frame
cost 14.27 ms and a count query needed one to eight posting lists out of
thousands.

This module adds a **derived side-car index** (never a replacement for the
frame) that maps a block of ``block_records`` consecutive posting records to its
byte range in the frame.  A reader fetches, verifies and parses only the blocks
that hold the token ids it was asked for.

Format ``cdg-pblock/3`` — fixed-size and selectively readable
============================================================-
The previous format stored the whole directory in one file that the reader had to
load in full: on the CDG-EXP-001 store that was 1,741.5 B of side-car per lookup
against 1,094.5 B of frame.  This format puts every entry at a fixed offset, so a
reader fetches only the entries it probes::

    MAGIC(8) identity(32) ten u32 fields(40) header digest(32)      = 112 bytes
    entry i at 112 + 44*i: offset u32 | span u32 | first token id u32 | digest 32

The ten fields are ``n_tokens``, ``n_distinct``, ``frame block size``,
``postings_start``, ``postings_end``, ``last token id + 1``, ``block_records``,
``n_blocks``, format revision and a reserved zero.  ``offset`` is relative to
``postings_start``.

Integrity contract, stated exactly
==================================
* **Identity.** The side-car carries the frame's content address, and the caller
  passes the identity it holds from the committed generation
  (``record["frame_sha256"]``).  A mismatch is rejected before any byte is
  served.
* **Header.** A SHA-256 over the magic, the identity and the ten fields is
  verified on open, so the counts and the token-id bound cannot be edited.
* **Block.** Each entry carries ``SHA-256(domain ‖ identity ‖ block index ‖
  offset ‖ span ‖ first token id ‖ region bytes)``.  A block cannot be moved to
  another frame, another position, another offset or another first token id
  without failing.  The region digest is the only digest, so it is verified when
  the region is read — which is exactly when the entry's fields start to matter.
* **Search is a hint.** The binary search over ``first token id`` reads entries
  that are not yet verified, so a search result is never trusted on its own: the
  selected block must authenticate it, and if the token is not in the selected
  block the reader advances one block at a time until an *authenticated* first
  token id proves the token absent.  It fails closed instead of answering from an
  inconsistent index.
* **Not verified: the rest of the frame.** Proving the whole-frame digest from a
  subset of blocks needs a Merkle tree over the frame, which this format does not
  claim, so a change outside the fetched regions is not detected.  It is also not
  a defence against a writer who holds the frame and rebuilds a consistent index
  for it.  See the partial-verification contract in
  ``research/cdg-cold-001-partial-read.md``.

The default engine path (``frame_read="full"``) is unchanged and still verifies
the whole-frame digest.  The partial path is reachable only through the flag.
"""

from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path

from .errors import CorruptionError
from .postings import DIGEST_BYTES, FORMAT_VERSION, MAGIC, read_uvarint, uvarint_bytes

INDEX_MAGIC = b"CDGPB3\r\n"
INDEX_FORMAT = "cdg-pblock/3"
INDEX_REVISION = 3
DEFAULT_BLOCK_RECORDS = 32
MIN_BLOCK_RECORDS = 1
MAX_BLOCK_RECORDS = 4096
MAX_U32 = 0xFFFFFFFF

_HEADER_FIELDS = 10
_HEADER_PREFIX = len(INDEX_MAGIC) + DIGEST_BYTES + 4 * _HEADER_FIELDS  # 80
HEADER_BYTES = _HEADER_PREFIX + DIGEST_BYTES  # 112
ENTRY_BYTES = 4 + 4 + 4 + DIGEST_BYTES  # 44
ENTRY_DOMAIN = b"cdg-pblock/3\x00"
MAX_BLOCK_ATTEMPTS = 3


class FrameIndexStale(CorruptionError):
    """The file at the index path is not the one this header was parsed from.

    A parsed index holds the header it read: the block count, the entry-table
    position and the postings boundary.  The entries are fetched later, from the
    path.  If a republish at another block size replaces that file, the stored
    header describes one file and the reads come from another, and a binary
    search bounded by the old block count can stop short and report a token
    absent.  The reader compares the file identity it opened with the identity it
    parsed and raises this instead of answering from a mixed pair.
    """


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


def region_digest(
    identity: bytes, block: int, offset: int, span: int, first_id: int, region: bytes
) -> bytes:
    """Digest of one block, bound to the frame identity and to the entry fields."""
    return _sha256(
        ENTRY_DOMAIN
        + identity
        + struct.pack("<IIII", block, offset, span, first_id)
        + region
    )


def _header_prefix(
    identity: bytes,
    n_tokens: int,
    n_distinct: int,
    frame_block_size: int,
    postings_start: int,
    postings_end: int,
    last_id_plus_one: int,
    block_records: int,
    n_blocks: int,
) -> bytes:
    out = bytearray(INDEX_MAGIC)
    out += identity
    out += struct.pack(
        "<IIIIIIIIII",
        n_tokens,
        n_distinct,
        frame_block_size,
        postings_start,
        postings_end,
        last_id_plus_one,
        block_records,
        n_blocks,
        INDEX_REVISION,
        0,
    )
    return bytes(out)


def build_index(blob: bytes, *, block_records: int = DEFAULT_BLOCK_RECORDS) -> bytes:
    """Build the side-car index for one frame blob."""
    if (
        not isinstance(block_records, int)
        or isinstance(block_records, bool)
        or not MIN_BLOCK_RECORDS <= block_records <= MAX_BLOCK_RECORDS
    ):
        raise ValueError("block_records must be an int in [1, 4096]")
    data = bytes(blob)
    identity = frame_identity(data)
    scan = scan_frame(data)
    records = scan["records"]
    postings_start = scan["postings_start"]
    postings_end = scan["postings_end"]
    blocks = [
        records[start : start + block_records]
        for start in range(0, len(records), block_records)
    ]
    last_id_plus_one = (records[-1][0] + 1) if records else 0
    header = _header_prefix(
        identity,
        scan["n_tokens"],
        scan["n_distinct"],
        scan["block_size"],
        postings_start,
        postings_end,
        last_id_plus_one,
        block_records,
        len(blocks),
    )
    out = bytearray(header)
    out += _sha256(header)
    for position, block in enumerate(blocks):
        region_start = block[0][1]
        region_end = (
            blocks[position + 1][0][1] if position + 1 < len(blocks) else postings_end
        )
        offset = region_start - postings_start
        span = region_end - region_start
        first_id = block[0][0]
        out += struct.pack("<III", offset, span, first_id)
        out += region_digest(
            identity, position, offset, span, first_id, data[region_start:region_end]
        )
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
    """Decode consecutive posting records from one verified block region."""
    out: list[tuple[int, tuple[int, ...]]] = []
    offset = 0
    length = len(region)
    previous_id: int | None = None
    while offset < length:
        delta, offset = read_uvarint(region, offset)
        if previous_id is None:
            # The first record's delta points at a token the reader did not
            # fetch; the entry's own first id is the anchor.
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
    """Parsed header of one side-car; entries are fetched one at a time.

    ``read_tokens`` records the byte ranges it fetched from the frame in
    ``last_ranges`` and their total in ``last_bytes_read``, and the side-car bytes
    it fetched in ``last_index_bytes``, so a test can compare the read set with an
    oracle instead of trusting the implementation.
    """

    def __init__(self, path: str | os.PathLike[str], *, frame_digest: str | None = None):
        self.path = Path(path)
        try:
            handle = os.open(os.fspath(self.path), os.O_RDONLY)
        except FileNotFoundError as exc:
            raise CorruptionError(f"frame index is missing: {self.path}") from exc
        try:
            info = os.fstat(handle)
            self._file_identity = (
                info.st_dev,
                info.st_ino,
                info.st_size,
                info.st_mtime_ns,
            )
            header = os.pread(handle, HEADER_BYTES, 0)
        finally:
            os.close(handle)
        if len(header) != HEADER_BYTES or not header.startswith(INDEX_MAGIC):
            raise CorruptionError("frame index: bad magic or truncated header")
        if _sha256(header[:_HEADER_PREFIX]) != header[_HEADER_PREFIX:]:
            raise CorruptionError("frame index: header digest mismatch")
        offset = len(INDEX_MAGIC)
        self.frame_identity = header[offset : offset + DIGEST_BYTES]
        offset += DIGEST_BYTES
        self.frame_digest = self.frame_identity.hex()
        if frame_digest is not None and self.frame_digest != frame_digest:
            raise CorruptionError(
                "frame index belongs to another frame: "
                f"index names {self.frame_digest}, caller holds {frame_digest}"
            )
        (
            self.n_tokens,
            self.n_distinct,
            self.block_size,
            self.postings_start,
            self.postings_end,
            last_id_plus_one,
            self.block_records,
            self.n_blocks,
            revision,
            _reserved,
        ) = struct.unpack("<IIIIIIIIII", header[offset : offset + 4 * _HEADER_FIELDS])
        if revision != INDEX_REVISION:
            raise CorruptionError(f"frame index: unsupported revision {revision}")
        if not MIN_BLOCK_RECORDS <= self.block_records <= MAX_BLOCK_RECORDS:
            raise CorruptionError("frame index: bad block size")
        if self.n_blocks > self.n_distinct:
            raise CorruptionError("frame index: more blocks than tokens")
        if self.n_blocks * ENTRY_BYTES + HEADER_BYTES > self.path.stat().st_size:
            raise CorruptionError("frame index: entry table exceeds the file")
        self.last_id = last_id_plus_one - 1
        self.index_bytes = HEADER_BYTES
        self.memory_bytes = HEADER_BYTES + 384
        self.last_ranges: list[tuple[int, int]] = []
        self.last_bytes_read = 0
        self.last_index_bytes = HEADER_BYTES
        self.last_index_reads = 1
        # One lookup keeps the entries it has already fetched, so the binary
        # searches of several token ids do not each pay for the same entries.
        self._entry_cache: dict[int, tuple[int, int, int, bytes]] = {}

    # ------------------------------------------------------------- helpers

    @property
    def last_end_ranges(self) -> list[tuple[int, int]]:
        """The last read set as half-open ``(start, end)`` byte ranges."""
        return [(start, start + length) for start, length in self.last_ranges]

    def entry_offset(self, block: int) -> int:
        return HEADER_BYTES + ENTRY_BYTES * block

    def _entry(self, handle: int, block: int) -> tuple[int, int, int, bytes]:
        if not 0 <= block < self.n_blocks:
            raise CorruptionError("frame index: block out of range")
        cached = self._entry_cache.get(block)
        if cached is not None:
            return cached
        raw = os.pread(handle, ENTRY_BYTES, self.entry_offset(block))
        self.last_index_bytes += len(raw)
        self.last_index_reads += 1
        if len(raw) != ENTRY_BYTES:
            raise CorruptionError("frame index: truncated entry")
        offset, span, first_id = struct.unpack("<III", raw[:12])
        if offset + span > self.postings_end - self.postings_start:
            raise CorruptionError("frame index: entry points outside the postings")
        entry = (offset, span, first_id, raw[12:])
        self._entry_cache[block] = entry
        return entry

    def _hint(self, handle: int, token_id: int) -> int | None:
        """Binary-search hint for the block that could hold ``token_id``.

        Unverified on purpose: the caller must confirm with the block digest and
        walk forward if the block does not hold the token.
        """
        low, high = 0, self.n_blocks - 1
        best = None
        while low <= high:
            middle = (low + high) // 2
            _offset, _span, first_id, _digest = self._entry(handle, middle)
            if first_id <= token_id:
                best = middle
                low = middle + 1
            else:
                high = middle - 1
        return best

    def _region(
        self, index_handle: int, frame_handle: int, block: int
    ) -> tuple[int, tuple[int, ...]]:
        offset, span, first_id, digest = self._entry(index_handle, block)
        absolute = self.postings_start + offset
        payload = os.pread(frame_handle, span, absolute)
        self.last_ranges.append((absolute, len(payload)))
        self.last_bytes_read += len(payload)
        if len(payload) != span:
            raise CorruptionError("frame block: short read")
        if region_digest(self.frame_identity, block, offset, span, first_id, payload) != digest:
            raise CorruptionError("frame block failed its region digest")
        return first_id, payload

    def _check_file_identity(self, handle: int) -> None:
        """Refuse a file that is not the one this header was parsed from.

        The header decides where the entry table is and how many blocks exist;
        the entries are fetched from the path afterwards.  A republish at
        another block size writes a new file to that path, so the old header
        would bound the search with a block count the new file does not have.
        That is checked before the first entry is read, never after.
        """
        info = os.fstat(handle)
        current = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        if current != self._file_identity:
            raise FrameIndexStale(
                "frame index file was replaced after it was parsed"
            )

    def _frame_header(self, handle: int) -> int:
        """Read and cross-check the frame header; return the bytes read."""
        raw = os.pread(handle, self.postings_start, 0)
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
        self.last_index_bytes = 0
        wanted = set(int(token_id) for token_id in token_ids)
        if not wanted:
            return {}
        try:
            frame_handle = os.open(os.fspath(path), os.O_RDONLY)
        except FileNotFoundError as exc:
            raise CorruptionError(f"frame is missing: {path}") from exc
        try:
            index_handle = os.open(os.fspath(self.path), os.O_RDONLY)
        except FileNotFoundError as exc:
            os.close(frame_handle)
            raise CorruptionError(f"frame index is missing: {self.path}") from exc
        try:
            self.last_index_bytes = HEADER_BYTES
            self.last_index_reads = 1
            self._entry_cache.clear()
            self._check_file_identity(index_handle)
            self._frame_header(frame_handle)
            out: dict[int, tuple[int, ...]] = {}
            decoded: dict[int, tuple[int, list[tuple[int, tuple[int, ...]]]]] = {}

            def block_records(block: int):
                """Fetch, verify and decode one block once per query."""
                cached = decoded.get(block)
                if cached is None:
                    first_id, payload = self._region(index_handle, frame_handle, block)
                    cached = (
                        first_id,
                        _decode_region(
                            payload,
                            first_id=first_id,
                            n_tokens=self.n_tokens,
                            block_size=self.block_size,
                            vocab_size=vocab_size,
                        ),
                    )
                    decoded[block] = cached
                return cached

            for token_id in sorted(wanted):
                if token_id < 0 or token_id > self.last_id:
                    continue
                if vocab_size is not None and token_id >= vocab_size:
                    continue
                block = self._hint(index_handle, token_id)
                if block is None:
                    continue
                for _attempt in range(MAX_BLOCK_ATTEMPTS):
                    first_id, records = block_records(block)
                    for record_id, values in records:
                        if record_id == token_id:
                            out[token_id] = values
                            break
                    if token_id in out:
                        break
                    # An authenticated entry that already starts past the token,
                    # or a block that ran past it, proves absence.  Only a block
                    # that ends before the token justifies walking forward.
                    if first_id > token_id or not records or records[-1][0] > token_id:
                        break
                    block += 1
                    if block >= self.n_blocks:
                        break
                else:
                    raise CorruptionError(
                        "frame index disagrees with the frame about where a token lives"
                    )
        finally:
            os.close(index_handle)
            os.close(frame_handle)
            self._entry_cache.clear()
        return out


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
