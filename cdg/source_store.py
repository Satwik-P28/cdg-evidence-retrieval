"""Content-addressed append-only source store.

Layout::

    CDGSRC1\n
    repeat: 0x01 | sha256(payload) (32 raw bytes) | uvarint length | payload

Identical payloads are stored once.  Every read re-hashes the bytes, so a
truncated, reordered or locally edited pack is detected instead of being
returned as if it were evidence.  Opening a pack with a truncated trailing
record raises :class:`~cdg.errors.CorruptionError`: the store does not silently
drop an interrupted write.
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

    def __init__(self, path: Path):
        self.path = Path(path)
        self._index: dict[str, tuple[int, int]] = {}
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
        while offset < len(data):
            if len(data) - offset < 33:
                raise CorruptionError("source store: truncated record header")
            if data[offset] != RECORD:
                raise CorruptionError("source store: unknown record tag")
            offset += 1
            digest = data[offset : offset + 32].hex()
            offset += 32
            try:
                length, offset = read_uvarint(data, offset)
            except CorruptionError as exc:
                raise CorruptionError(f"source store: {exc}") from exc
            if offset + length > len(data):
                raise CorruptionError("source store: truncated payload")
            payload = data[offset : offset + length]
            if sha256_hex(payload) != digest:
                raise CorruptionError("source store: payload digest mismatch")
            if digest in index:
                raise CorruptionError("source store: duplicate record for one digest")
            index[digest] = (offset, length)
            offset += length
        self._index = index

    # ------------------------------------------------------------- mutation

    def put(self, payload: bytes) -> str:
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise TypeError("source payload must be bytes-like")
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
        if len(payload) != length or sha256_hex(payload) != digest:
            raise CorruptionError(f"source store: blob {digest} failed verification")
        return payload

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


def ensure_directory(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # pragma: no cover - platform specific
        raise StorageError(f"cannot create {path}: {exc}") from exc
