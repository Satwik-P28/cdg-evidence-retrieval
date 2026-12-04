"""Content-addressed append-only source store.

Layout::

    CDGSRC1\\n
    repeat: 0x01 | sha256(payload) (32 raw bytes) | uvarint length | payload

Identical payloads are stored once.  Every read re-hashes the bytes, so a
reordered or locally edited pack is detected instead of being returned as if it
were evidence.

An interrupted append can leave a *trailing* partial record.  A writable open
truncates it back to the last complete record; a read-only open ignores it, so
an unpublished failed write cannot make otherwise valid committed generations
unreadable.  A complete record with a wrong digest, a duplicate digest, or a
missing digest that the manifest references is still a hard corruption error.  A complete
final record whose digest is not referenced is an unpublished torn append and is ignored (or
truncated by a writable open); direct store users that pass no referenced set stay strict.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .errors import CorruptionError, StorageError
from .postings import read_uvarint, uvarint_bytes

MAGIC = b"CDGSRC1\n"
RECORD = 0x01


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SourceStore:
    """Deduplicating, verifying blob store for exact source bytes."""

    def __init__(
        self,
        path: Path,
        *,
        writable: bool = False,
        referenced_sources: set[str] | None = None,
    ):
        self.path = Path(path)
        self.writable = bool(writable)
        self.referenced_sources = referenced_sources
        self._index: dict[str, tuple[int, int]] = {}
        self._valid_end = len(MAGIC)
        self.last_bytes_read = 0
        self.last_bytes_decompressed = 0
        self.last_frames_read = 0
        self.total_bytes_read = 0
        self.total_bytes_decompressed = 0
        self.total_frames_read = 0
        if self.path.exists():
            self._load()
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "wb") as handle:
                handle.write(MAGIC)
                handle.flush()
                os.fsync(handle.fileno())

    # ------------------------------------------------------------- loading

    def _load(self) -> None:
        data = self.path.read_bytes()
        if not data.startswith(MAGIC):
            raise CorruptionError("source store: bad magic")
        offset = len(MAGIC)
        index: dict[str, tuple[int, int]] = {}
        trailing = 0
        while offset < len(data):
            record_start = offset
            if len(data) - offset < 33:
                trailing = len(data) - offset
                break
            if data[offset] != RECORD:
                raise CorruptionError("source store: unknown record tag")
            offset += 1
            digest = data[offset : offset + 32].hex()
            offset += 32
            try:
                length, offset = read_uvarint(data, offset)
            except CorruptionError as exc:
                # A malformed length in the final bytes is treated as an
                # interrupted append, not as a corrupted committed record.
                if record_start + 33 <= len(data) and len(data) - record_start < 64:
                    trailing = len(data) - record_start
                    break
                raise CorruptionError(f"source store: {exc}") from exc
            if offset + length > len(data):
                trailing = len(data) - record_start
                break
            payload = data[offset : offset + length]
            if sha256_hex(payload) != digest:
                # A complete-looking but torn final append is recoverable when
                # the engine proves the digest is not committed.  A referenced
                # digest is never forgiven: the engine's reference check will
                # reject it if it is absent, and direct callers stay strict.
                if (
                    offset + length == len(data)
                    and self.referenced_sources is not None
                    and digest not in self.referenced_sources
                ):
                    trailing = len(data) - record_start
                    break
                raise CorruptionError("source store: payload digest mismatch")
            if digest in index:
                raise CorruptionError("source store: duplicate record for one digest")
            index[digest] = (offset, length)
            offset += length
            self._valid_end = offset
        if trailing:
            if not self.writable:
                # Keep the committed prefix readable; the incomplete record is
                # not in the index and can never be served as evidence.
                pass
            else:
                self._truncate(self._valid_end)
        self._index = index

    def _truncate(self, size: int) -> None:
        with open(self.path, "r+b") as handle:
            handle.truncate(size)
            handle.flush()
            os.fsync(handle.fileno())

    # ------------------------------------------------------------- mutation

    def put(self, payload: bytes) -> str:
        if not self.writable:
            raise StorageError("source store is read-only")
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "wb") as handle:
                handle.write(MAGIC)
        data = bytes(payload)
        digest = sha256_hex(data)
        if digest in self._index:
            offset, length = self._index[digest]
            with open(self.path, "rb") as handle:
                handle.seek(offset)
                if handle.read(length) != data:
                    raise CorruptionError("source store: existing blob does not match digest")
            return digest
        record = bytearray()
        record.append(RECORD)
        record += hashlib.sha256(data).digest()
        record += uvarint_bytes(len(data))
        record += data
        with open(self.path, "ab") as handle:
            handle.write(record)
            handle.flush()
            os.fsync(handle.fileno())
        start = self.path.stat().st_size - len(data)
        self._index[digest] = (start, len(data))
        self._valid_end = self.path.stat().st_size
        return digest

    # ------------------------------------------------------------- reads

    def __contains__(self, digest: str) -> bool:
        return digest in self._index

    def get(self, digest: str) -> bytes:
        try:
            offset, length = self._index[digest]
        except KeyError as exc:
            raise CorruptionError(f"source store: missing blob {digest}") from exc
        with open(self.path, "rb") as handle:
            handle.seek(offset)
            payload = handle.read(length)
        self.last_bytes_read += len(payload)
        self.total_bytes_read += len(payload)
        if len(payload) != length or sha256_hex(payload) != digest:
            raise CorruptionError(f"source store: blob {digest} failed verification")
        return payload

    def get_span(self, digest: str, start: int, end: int) -> bytes:
        """Read a range from an uncompressed blob (full-blob verification)."""
        data = self.get(digest)
        if not (0 <= start <= end <= len(data)):
            raise ValueError("source span is outside the source")
        return data[start:end]

    def reset_read_stats(self) -> None:
        self.last_bytes_read = 0
        self.last_bytes_decompressed = 0
        self.last_frames_read = 0

    def verify_all(self) -> int:
        for digest in self._index:
            self.get(digest)
        return len(self._index)

    @property
    def blob_count(self) -> int:
        return len(self._index)

    @property
    def bytes(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0

    @property
    def payload_bytes(self) -> int:
        return sum(length for _, length in self._index.values())

    def stats(self) -> dict[str, int | str]:
        return {
            "kind": "raw",
            "pack_bytes": self.bytes,
            "index_bytes": 0,
            "source_count": len(self._index),
            "frame_count": 0,
            "payload_bytes": self.payload_bytes,
            "compressed_payload_bytes": self.payload_bytes,
        }


def ensure_directory(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # pragma: no cover - platform specific
        raise StorageError(f"cannot create {path}: {exc}") from exc
