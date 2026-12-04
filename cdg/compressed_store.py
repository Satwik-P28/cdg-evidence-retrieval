"""Query-capable compressed source storage.

Three storage modes share one append-only frame pack and one mapping index:

``whole``
    One independently compressed Zstandard frame per source.  A partial read
    must decompress the whole source.
``fixed``
    Fixed-size (``frame_size``) independently compressed frames.
``cdc``
    Content-defined frames (gear rolling hash) so unchanged regions deduplicate
    across revisions even when inserted text shifts later offsets.

Integrity layers are deliberately separate:

* a frame's *raw* SHA-256 verifies the decompressed bytes;
* a frame's *compressed* SHA-256 verifies the stored payload before it reaches
  the decompressor;
* the source's SHA-256 verifies a complete reconstruction.

A partial read verifies only the frames it touches.  It does **not** verify the
whole source digest, and no API in this module claims that it does.

Zstandard is an explicit optional dependency.  Importing this module without it
is fine; opening a compressed store raises ``MissingDependency`` instead of
silently substituting LZMA.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path

from .errors import CorruptionError, MissingDependency, StorageError
from .postings import read_uvarint, uvarint_bytes

PACK_MAGIC = b"CDGSF1\n"
INDEX_MAGIC = b"CDGSI1\n"
FRAME_RECORD = 0x01
INDEX_RECORD = 0x02
MODES = ("whole", "fixed", "cdc")

try:  # pragma: no cover - exercised by the zstandard-enabled test environment
    import zstandard as _zstd
except ImportError:  # pragma: no cover
    _zstd = None


def require_zstandard():
    if _zstd is None:
        raise MissingDependency(
            "compressed source storage requires the optional 'zstandard' package; "
            "install it with 'python3 -m pip install zstandard' or keep source_mode='raw'"
        )
    return _zstd


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_GEAR = tuple(
    int.from_bytes(hashlib.sha256(f"cdg-cdc-gear-{index}".encode("ascii")).digest()[:8], "little")
    for index in range(256)
)


def content_defined_chunks(data: bytes, average: int) -> list[bytes]:
    """Deterministic gear-hash chunking with min/average/max = /4, 1, *4."""
    if average < 64:
        raise ValueError("CDC average frame size must be at least 64 bytes")
    minimum = max(64, average // 4)
    maximum = max(minimum, average * 4)
    mask = (1 << (average.bit_length() - 1)) - 1
    chunks: list[bytes] = []
    start = 0
    rolling = 0
    for index, byte in enumerate(data):
        rolling = ((rolling << 1) + _GEAR[byte]) & 0xFFFFFFFFFFFFFFFF
        size = index + 1 - start
        if size >= maximum or (size >= minimum and (rolling & mask) == 0):
            chunks.append(data[start : index + 1])
            start = index + 1
            rolling = 0
    if start < len(data):
        chunks.append(data[start:])
    return chunks


class FrameSourceStore:
    """Append-only compressed frame pack plus a checksummed source index."""

    def __init__(
        self,
        root: Path,
        *,
        mode: str,
        frame_size: int = 4096,
        level: int = 3,
        writable: bool = False,
    ):
        if mode not in MODES:
            raise ValueError(f"unknown compressed source mode: {mode}")
        if not isinstance(frame_size, int) or isinstance(frame_size, bool) or frame_size < 64:
            raise ValueError("source frame_size must be an int >= 64")
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 19:
            raise ValueError("zstandard level must be 1..19")
        require_zstandard()
        self.root = Path(root)
        self.mode = mode
        self.frame_size = frame_size
        self.level = level
        self.writable = bool(writable)
        self.pack_path = self.root / "source_frames.pack"
        self.index_path = self.root / "source_index.bin"
        self._frames: dict[str, tuple[int, int, int, str]] = {}
        # digest -> (payload offset, compressed length, raw length, compressed digest)
        self._sources: dict[str, dict] = {}
        self._pack_valid_end = len(PACK_MAGIC)
        self._index_valid_end = len(INDEX_MAGIC)
        self._compressor = _zstd.ZstdCompressor(level=level, write_checksum=True)
        self._decompressor = _zstd.ZstdDecompressor()
        self.last_bytes_read = 0
        self.last_bytes_decompressed = 0
        self.last_frames_read = 0
        self.total_bytes_read = 0
        self.total_bytes_decompressed = 0
        self.total_frames_read = 0
        self.root.mkdir(parents=True, exist_ok=True)
        self._open_or_create(self.pack_path, PACK_MAGIC, self._load_pack)
        self._open_or_create(self.index_path, INDEX_MAGIC, self._load_index)

    # ------------------------------------------------------------- opening

    def _open_or_create(self, path: Path, magic: bytes, loader) -> None:
        if path.exists():
            loader()
            return
        with open(path, "wb") as handle:
            handle.write(magic)
            handle.flush()
            os.fsync(handle.fileno())

    def _load_pack(self) -> None:
        data = self.pack_path.read_bytes()
        if not data.startswith(PACK_MAGIC):
            raise CorruptionError("compressed source pack: bad magic")
        offset = len(PACK_MAGIC)
        frames: dict[str, tuple[int, int, int, str]] = {}
        trailing = False
        while offset < len(data):
            record_start = offset
            if len(data) - offset < 68:
                trailing = True
                break
            if data[offset] != FRAME_RECORD:
                raise CorruptionError("compressed source pack: unknown record tag")
            offset += 1
            raw_digest = data[offset : offset + 32].hex()
            offset += 32
            comp_digest = data[offset : offset + 32].hex()
            offset += 32
            try:
                raw_len, offset = read_uvarint(data, offset)
                comp_len, offset = read_uvarint(data, offset)
            except CorruptionError as exc:
                if len(data) - record_start < 96:
                    trailing = True
                    break
                raise CorruptionError(f"compressed source pack: {exc}") from exc
            if offset + comp_len > len(data):
                trailing = True
                break
            payload = data[offset : offset + comp_len]
            if sha256_hex(payload) != comp_digest:
                # A torn final append may be unpublished.  Dropping it is safe:
                # if a committed source mapping references this frame, the
                # mapping check rejects the store as missing its frame.
                if offset + comp_len == len(data):
                    trailing = True
                    break
                raise CorruptionError("compressed source pack: compressed frame digest mismatch")
            if raw_digest in frames and frames[raw_digest][2] != raw_len:
                raise CorruptionError("compressed frame has conflicting raw lengths")
            frames.setdefault(raw_digest, (offset, comp_len, raw_len, comp_digest))
            offset += comp_len
            self._pack_valid_end = offset
        if trailing and self.writable:
            self._truncate(self.pack_path, self._pack_valid_end)
        self._frames = frames

    def _load_index(self) -> None:
        data = self.index_path.read_bytes()
        if not data.startswith(INDEX_MAGIC):
            raise CorruptionError("compressed source index: bad magic")
        offset = len(INDEX_MAGIC)
        sources: dict[str, dict] = {}
        while offset < len(data):
            record_start = offset
            if len(data) - offset < 34:
                if self.writable:
                    self._truncate(self.index_path, self._index_valid_end)
                break
            if data[offset] != INDEX_RECORD:
                raise CorruptionError("compressed source index: unknown record tag")
            offset += 1
            try:
                length, offset = read_uvarint(data, offset)
            except CorruptionError as exc:
                if len(data) - record_start < 48:
                    if self.writable:
                        self._truncate(self.index_path, self._index_valid_end)
                    break
                raise CorruptionError(f"compressed source index: {exc}") from exc
            if offset + length + 32 > len(data):
                if self.writable:
                    self._truncate(self.index_path, self._index_valid_end)
                break
            payload = data[offset : offset + length]
            offset += length
            digest = data[offset : offset + 32].hex()
            offset += 32
            if sha256_hex(payload) != digest:
                # Same recovery rule as the frame pack: an unreadable trailing
                # mapping is uncommitted unless a committed source needs it, in
                # which case the engine's source-reference check fails.
                if offset == len(data):
                    if self.writable:
                        self._truncate(self.index_path, self._index_valid_end)
                    break
                raise CorruptionError("compressed source index: record checksum mismatch")
            try:
                record = json.loads(payload)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CorruptionError(f"compressed source index: invalid record: {exc}") from exc
            self._validate_index_record(record)
            previous = sources.get(record["source"])
            if previous is not None and previous != record:
                raise CorruptionError("compressed source index: conflicting mapping")
            sources[record["source"]] = record
            self._index_valid_end = offset
        for source, record in sources.items():
            total = 0
            for raw_digest, raw_len in record["frames"]:
                frame = self._frames.get(raw_digest)
                if frame is None:
                    raise CorruptionError(
                        f"compressed source {source} references missing frame {raw_digest}"
                    )
                if frame[2] != raw_len:
                    raise CorruptionError("compressed source frame length disagrees with mapping")
                total += raw_len
            if total != record["length"]:
                raise CorruptionError("compressed source frame lengths do not cover the source")
        self._sources = sources

    @staticmethod
    def _record_digest(record: dict) -> str:
        encoded = json.dumps(
            record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return sha256_hex(encoded)

    def mapping_digest(self, source: str) -> str | None:
        """Digest of the canonical source-to-frame mapping, if present."""
        record = self._sources.get(source)
        return None if record is None else self._record_digest(record)

    def _validate_index_record(self, record) -> None:
        if not isinstance(record, dict) or set(record) != {"source", "mode", "length", "frames"}:
            raise CorruptionError("compressed source index: unexpected fields")
        if not isinstance(record["source"], str) or len(record["source"]) != 64:
            raise CorruptionError("compressed source index: bad source digest")
        if record["mode"] != self.mode:
            raise CorruptionError("compressed source index: mode disagrees with the manifest")
        if not isinstance(record["length"], int) or isinstance(record["length"], bool) or record["length"] < 0:
            raise CorruptionError("compressed source index: bad source length")
        frames = record["frames"]
        if not isinstance(frames, list) or (record["length"] and not frames):
            raise CorruptionError("compressed source index: bad frame list")
        for item in frames:
            if (
                not isinstance(item, list)
                or len(item) != 2
                or not isinstance(item[0], str)
                or len(item[0]) != 64
                or not isinstance(item[1], int)
                or isinstance(item[1], bool)
                or item[1] <= 0
            ):
                raise CorruptionError("compressed source index: bad frame descriptor")

    @staticmethod
    def _truncate(path: Path, size: int) -> None:
        with open(path, "r+b") as handle:
            handle.truncate(size)
            handle.flush()
            os.fsync(handle.fileno())

    # ------------------------------------------------------------- writing

    def _install_frame(self, raw: bytes) -> str:
        digest = sha256_hex(raw)
        if digest in self._frames:
            return digest
        compressed = self._compressor.compress(raw)
        comp_digest = sha256_hex(compressed)
        record = bytearray()
        record.append(FRAME_RECORD)
        record += bytes.fromhex(digest)
        record += bytes.fromhex(comp_digest)
        record += uvarint_bytes(len(raw))
        record += uvarint_bytes(len(compressed))
        record += compressed
        with open(self.pack_path, "ab") as handle:
            handle.write(record)
            handle.flush()
            os.fsync(handle.fileno())
        payload_offset = self.pack_path.stat().st_size - len(compressed)
        self._frames[digest] = (payload_offset, len(compressed), len(raw), comp_digest)
        self._pack_valid_end = self.pack_path.stat().st_size
        return digest

    def _chunks(self, data: bytes) -> list[bytes]:
        if self.mode == "whole":
            return [data]
        if self.mode == "fixed":
            return [data[start : start + self.frame_size] for start in range(0, len(data), self.frame_size)]
        return content_defined_chunks(data, self.frame_size)

    def put(self, payload: bytes) -> str:
        if not self.writable:
            raise StorageError("compressed source store is read-only")
        data = bytes(payload)
        source = sha256_hex(data)
        existing = self._sources.get(source)
        if existing is not None:
            if self.get(source) != data:  # pragma: no cover - defensive
                raise CorruptionError("existing compressed source does not match its digest")
            return source
        frames: list[list] = []
        for chunk in self._chunks(data):
            digest = self._install_frame(chunk)
            frames.append([digest, len(chunk)])
        record = {
            "source": source,
            "mode": self.mode,
            "length": len(data),
            "frames": frames,
        }
        encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        blob = bytearray()
        blob.append(INDEX_RECORD)
        blob += uvarint_bytes(len(encoded))
        blob += encoded
        blob += hashlib.sha256(encoded).digest()
        with open(self.index_path, "ab") as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        self._index_valid_end = self.index_path.stat().st_size
        self._sources[source] = record
        return source

    # ------------------------------------------------------------- reading

    def __contains__(self, digest: str) -> bool:
        return digest in self._sources

    def _read_frame(self, raw_digest: str) -> bytes:
        try:
            offset, comp_len, raw_len, comp_digest = self._frames[raw_digest]
        except KeyError as exc:
            raise CorruptionError(f"compressed source: missing frame {raw_digest}") from exc
        with open(self.pack_path, "rb") as handle:
            handle.seek(offset)
            payload = handle.read(comp_len)
        self.last_bytes_read += len(payload)
        self.total_bytes_read += len(payload)
        if len(payload) != comp_len or sha256_hex(payload) != comp_digest:
            raise CorruptionError(f"compressed frame {raw_digest} failed payload verification")
        try:
            raw = self._decompressor.decompress(payload, max_output_size=raw_len)
        except Exception as exc:
            raise CorruptionError(f"compressed frame {raw_digest} failed to decompress: {exc}") from exc
        self.last_bytes_decompressed += len(raw)
        self.total_bytes_decompressed += len(raw)
        self.last_frames_read += 1
        self.total_frames_read += 1
        if len(raw) != raw_len or sha256_hex(raw) != raw_digest:
            raise CorruptionError(f"compressed frame {raw_digest} failed raw verification")
        return raw

    def get(self, digest: str) -> bytes:
        try:
            record = self._sources[digest]
        except KeyError as exc:
            raise CorruptionError(f"compressed source: missing source {digest}") from exc
        data = b"".join(self._read_frame(raw_digest) for raw_digest, _ in record["frames"])
        if len(data) != record["length"] or sha256_hex(data) != digest:
            raise CorruptionError(f"compressed source {digest} failed whole-source verification")
        return data

    def get_span(self, digest: str, start: int, end: int) -> bytes:
        """Read a byte range, verifying only the compressed frames it touches.

        The whole-source digest is intentionally *not* checked: proving it from
        a partial frame set would require a Merkle tree over the source, which
        this format does not claim to provide.
        """
        record = self._sources.get(digest)
        if record is None:
            raise CorruptionError(f"compressed source: missing source {digest}")
        length = record["length"]
        if not (0 <= start <= end <= length):
            raise ValueError("source span is outside the source")
        if start == end:
            return b""
        out = bytearray()
        base = 0
        for raw_digest, raw_len in record["frames"]:
            frame_end = base + raw_len
            if frame_end <= start:
                base = frame_end
                continue
            if base >= end:
                break
            raw = self._read_frame(raw_digest)
            slice_start = max(start - base, 0)
            slice_end = min(end - base, raw_len)
            out += raw[slice_start:slice_end]
            base = frame_end
        if len(out) != end - start:
            raise CorruptionError("compressed source span could not be reconstructed")
        return bytes(out)

    def reset_read_stats(self) -> None:
        self.last_bytes_read = 0
        self.last_bytes_decompressed = 0
        self.last_frames_read = 0

    def verify_all(self) -> int:
        for digest in self._sources:
            self.get(digest)
        return len(self._sources)

    # ------------------------------------------------------------- accounting

    @property
    def bytes(self) -> int:
        return self.pack_bytes + self.index_bytes

    @property
    def pack_bytes(self) -> int:
        return self.pack_path.stat().st_size if self.pack_path.exists() else 0

    @property
    def index_bytes(self) -> int:
        return self.index_path.stat().st_size if self.index_path.exists() else 0

    @property
    def payload_bytes(self) -> int:
        return sum(record["length"] for record in self._sources.values())

    @property
    def compressed_payload_bytes(self) -> int:
        return sum(frame[1] for frame in self._frames.values())

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def source_count(self) -> int:
        return len(self._sources)

    def stats(self) -> dict[str, int | str]:
        return {
            "kind": "frames",
            "mode": self.mode,
            "frame_size": self.frame_size,
            "level": self.level,
            "pack_bytes": self.pack_bytes,
            "index_bytes": self.index_bytes,
            "source_count": self.source_count,
            "frame_count": self.frame_count,
            "payload_bytes": self.payload_bytes,
            "compressed_payload_bytes": self.compressed_payload_bytes,
        }
