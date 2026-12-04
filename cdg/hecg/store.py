"""Hierarchical compressed source store with exact reconstruction.

Physical object model
---------------------
``chunk``
    Immutable content-addressed unit of source bytes, compressed independently
    with one shared Zstandard dictionary and deduplicated across every document
    and revision in the store.
``dictionary``
    Zstandard dictionary trained on a leaf group's chunks.  A leaf dictionary
    may itself be compressed with a parent dictionary trained on child
    dictionary bytes.  Depth is bounded by :attr:`StoreConfig.max_dict_depth`.
``document``
    Ordered chunk references plus an immutable SHA-256 evidence id (digest of
    the exact source bytes).  A near-duplicate revision may be *encoded* as a
    reference delta against an earlier version.  That choice only shortens
    metadata: the canonical chunk list never depends on another document's
    bytes, so decompression stays random-access and depth-bounded.
``receipt``
    Generation-bound statement of which chunks and dictionaries reconstruct a
    set of documents; receipts are SHA-256 chained.

Contracts
---------
* ``get(doc_id)`` returns exact bytes and verifies the whole-source digest.
* ``read_range`` decompresses only overlapping chunks and verifies those
  chunks; it reports ``verified_whole_source=False`` rather than pretending.
* Every dictionary, chunk record, document record, receipt and manifest byte
  is charged in :meth:`HierarchicalStore.storage_report`.
* Consistency is checked by :meth:`verify` and by differential tests against
  the raw sources; a successful call reports how many documents were read.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from ..compressed_store import content_defined_chunks
from ..receipts import canonical_bytes

try:  # pragma: no cover - exercised when the optional dependency is present
    import zstandard as _zstd
except ImportError:  # pragma: no cover
    _zstd = None

MAGIC = b"HECG2\n"
SCHEMA = 2
B64 = base64.urlsafe_b64encode
B64D = base64.urlsafe_b64decode


def require_zstandard():
    if _zstd is None:
        raise RuntimeError(
            "HECG storage requires the optional 'zstandard' package "
            "(python3 -m pip install zstandard==0.25.0)"
        )
    return _zstd


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _b64(raw: bytes) -> str:
    return B64(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return B64D(text + "=" * (-len(text) % 4))


def _uvarint(value: int) -> bytes:
    if value < 0:
        raise ValueError("negative varint")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _read_uvarint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise ValueError("truncated varint")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _encode_values(values: Iterable[int]) -> str:
    blob = bytearray()
    count = 0
    for value in values:
        blob += _uvarint(value)
        count += 1
    return _b64(_uvarint(count) + bytes(blob))


def _decode_values(text: str) -> list[int]:
    data = _unb64(text)
    count, offset = _read_uvarint(data, 0)
    values: list[int] = []
    for _ in range(count):
        value, offset = _read_uvarint(data, offset)
        values.append(value)
    if offset != len(data):
        raise ValueError("trailing bytes in encoded value list")
    return values


def _encode_ops(ops: Sequence[tuple[str, int, int]]) -> str:
    blob = bytearray()
    blob += _uvarint(len(ops))
    for kind, first, second in ops:
        blob.append(0 if kind == "c" else 1)
        blob += _uvarint(first)
        blob += _uvarint(second)
    return _b64(bytes(blob))


def _decode_ops(text: str) -> list[tuple[str, int, int]]:
    data = _unb64(text)
    count, offset = _read_uvarint(data, 0)
    ops: list[tuple[str, int, int]] = []
    for _ in range(count):
        tag = data[offset]
        offset += 1
        first, offset = _read_uvarint(data, offset)
        second, offset = _read_uvarint(data, offset)
        ops.append(("c" if tag == 0 else "l", first, second))
    if offset != len(data):
        raise ValueError("trailing bytes in encoded delta")
    return ops


@dataclass(frozen=True)
class StoreConfig:
    """Physical layout knobs; every knob is charged in the storage report."""

    chunking: str = "cdc"  # "whole" | "cdc"
    average_chunk: int = 1024
    level: int = 19
    dict_mode: str = "none"  # "none" | "group" | "hierarchical"
    group_size: int = 32
    leaf_dict_bytes: int = 16384
    parent_dict_bytes: int = 32768
    max_dict_depth: int = 2
    max_delta_depth: int = 2
    delta_min_saving: float = 0.10
    compress_manifest: bool = True
    parent_fanout: int = 8

    def validate(self) -> None:
        if self.chunking not in ("whole", "cdc"):
            raise ValueError("chunking must be 'whole' or 'cdc'")
        if self.dict_mode not in ("none", "group", "hierarchical"):
            raise ValueError("dict_mode must be none/group/hierarchical")
        if self.average_chunk < 64:
            raise ValueError("average_chunk must be >= 64")
        if not 1 <= self.level <= 22:
            raise ValueError("zstd level must be 1..22")
        if self.group_size < 1:
            raise ValueError("group_size must be positive")
        if not 1 <= self.max_dict_depth <= 4:
            raise ValueError("max_dict_depth must be 1..4")
        if not 0 <= self.max_delta_depth <= 4:
            raise ValueError("max_delta_depth must be 0..4")
        if not 0.0 <= self.delta_min_saving < 1.0:
            raise ValueError("delta_min_saving must be in [0, 1)")

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunking": self.chunking,
            "average_chunk": self.average_chunk,
            "level": self.level,
            "dict_mode": self.dict_mode,
            "group_size": self.group_size,
            "leaf_dict_bytes": self.leaf_dict_bytes,
            "parent_dict_bytes": self.parent_dict_bytes,
            "max_dict_depth": self.max_dict_depth,
            "max_delta_depth": self.max_delta_depth,
            "delta_min_saving": self.delta_min_saving,
            "compress_manifest": self.compress_manifest,
            "parent_fanout": self.parent_fanout,
        }


@dataclass
class ChunkRecord:
    digest: str
    raw_length: int
    payload_length: int
    dictionary: str | None
    payload_sha256: str

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class DictionaryRecord:
    digest: str
    raw_length: int
    stored_length: int
    parent: str | None
    depth: int
    codec: str  # "raw" | "zstd"
    trained_samples: int
    trained_bytes: int

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class GroupRecord:
    digest: str
    parent: str | None
    depth: int
    kind: str  # "leaf" | "parent"

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class DocumentRecord:
    key: str
    source_id: str
    version: str
    length: int
    group: str | None
    chunks: list[str]
    base: str | None = None
    delta_ops: list[tuple[str, int, int]] | None = None
    order: int = 0

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def estimate_dictionary_dependency_depth(config: StoreConfig) -> int:
    """Maximum dictionary edges from a chunk to the deepest dictionary."""
    if config.dict_mode == "none":
        return 0
    if config.dict_mode == "group":
        return 1
    return config.max_dict_depth


class HierarchicalStore:
    """A serialisable hierarchical compressed source store."""

    def __init__(self, config: StoreConfig | None = None):
        self.config = config or StoreConfig()
        self.config.validate()
        self.generation = 0
        self.docs: dict[str, DocumentRecord] = {}
        self.by_key: dict[str, list[str]] = {}
        self.chunks: dict[str, ChunkRecord] = {}
        self.dictionaries: dict[str, DictionaryRecord] = {}
        self.groups: dict[str, GroupRecord] = {}
        self._chunk_payloads: dict[str, bytes] = {}
        self._dict_stored: dict[str, bytes] = {}
        self._dict_raw: dict[str, bytes] = {}
        self._leaf_dictionary: dict[str, str] = {}
        self._group_key_leaf: dict[str, str] = {}
        self._compressors: dict[str | None, Any] = {}
        self._decompressors: dict[str | None, Any] = {}
        self._receipts: list[dict[str, Any]] = []
        self._serialized: bytes | None = None
        self._report_cache: dict[str, Any] | None = None
        self._last_manifest_bytes = 0
        self._last_manifest_raw_bytes = 0
        self._last_pack_bytes = 0
        self.last_read_bytes = 0
        self.last_decompressed_bytes = 0
        self.last_chunks_read = 0

    # ------------------------------------------------------------- helpers

    def _invalidate(self) -> None:
        self._serialized = None
        self._report_cache = None

    def _compressor(self, dictionary: str | None):
        cached = self._compressors.get(dictionary)
        if cached is not None:
            return cached
        zstd = require_zstandard()
        dict_data = None
        if dictionary is not None:
            raw = self._dict_raw.get(dictionary)
            if raw is None:
                raise ValueError(f"missing dictionary {dictionary}")
            dict_data = zstd.ZstdCompressionDict(raw)
        cached = zstd.ZstdCompressor(
            level=self.config.level,
            dict_data=dict_data,
            write_checksum=True,
            write_content_size=True,
        )
        self._compressors[dictionary] = cached
        return cached

    def _decompressor(self, dictionary: str | None):
        cached = self._decompressors.get(dictionary)
        if cached is not None:
            return cached
        zstd = require_zstandard()
        dict_data = None
        if dictionary is not None:
            raw = self._dict_raw.get(dictionary)
            if raw is None:
                raise ValueError(f"missing dictionary {dictionary}")
            dict_data = zstd.ZstdCompressionDict(raw)
        cached = zstd.ZstdDecompressor(dict_data=dict_data)
        self._decompressors[dictionary] = cached
        return cached

    def _chunk_bytes(self, source: bytes) -> list[bytes]:
        if self.config.chunking == "whole":
            return [source]
        return content_defined_chunks(source, self.config.average_chunk)

    @staticmethod
    def _stable_group_index(group_key: str, count: int) -> int:
        raw = hashlib.sha256(group_key.encode("utf-8")).digest()
        return int.from_bytes(raw[:8], "big") % max(1, count)

    def _train_dictionary(
        self, samples: list[bytes], target: int, *, min_samples: int = 8, min_bytes: int = 2048
    ) -> tuple[bytes, int, int] | None:
        if len(samples) < min_samples:
            return None
        total = sum(len(sample) for sample in samples)
        if total < min_bytes:
            return None
        size = min(target, max(1024, total // 8))
        if size >= total:
            size = max(1024, total // 2)
        if size >= total or size < 256:
            return None
        try:
            trained = _zstd.train_dictionary(size, samples)
        except Exception:
            return None
        raw = trained.as_bytes()
        if len(raw) < 256:
            return None
        return raw, len(samples), total

    def _parent_dictionary(
        self, samples: list[bytes], target: int
    ) -> tuple[bytes, int, int] | None:
        """Train a parent dictionary, falling back to a concatenated dictionary.

        Zstandard's trainer needs a reasonable sample count; a parent with four
        child dictionaries often fails that threshold.  Concatenated child
        bytes are still a legitimate shared content dictionary and are charged
        exactly like a trained one.
        """
        trained = self._train_dictionary(samples, target, min_samples=4, min_bytes=1024)
        if trained is not None:
            return trained
        if len(samples) < 2:
            return None
        joined = b"".join(samples)
        if len(joined) < 512:
            return None
        raw = joined[-target:]
        return raw, len(samples), len(joined)

    def _install_dictionary(
        self,
        raw: bytes,
        *,
        depth: int,
        samples: int,
        sample_bytes: int,
        parent: str | None = None,
    ) -> str | None:
        digest = sha256_hex(raw)
        if digest in self.dictionaries:
            # Reusing a dictionary that is already a *child* at this depth can
            # create a self-parent edge.  Skipping is cheaper than repairing a
            # cycle and loses only a rare concatenation collision.
            return None
        self._dict_raw[digest] = raw
        self._dict_stored[digest] = raw
        self.dictionaries[digest] = DictionaryRecord(
            digest=digest,
            raw_length=len(raw),
            stored_length=len(raw),
            parent=parent,
            depth=depth,
            codec="raw",
            trained_samples=samples,
            trained_bytes=sample_bytes,
        )
        return digest

    def _compress_dictionary_with(self, child: str, parent: str) -> bool:
        if child == parent:
            return False
        record = self.dictionaries[child]
        raw = self._dict_raw[child]
        compressed = self._compressor(parent).compress(raw)
        if len(compressed) + 1 < len(raw):
            self._dict_stored[child] = b"\x01" + compressed
            record.parent = parent
            record.codec = "zstd"
            record.stored_length = len(compressed) + 1
            return True
        return False

    # ------------------------------------------------------------- building

    @classmethod
    def build(
        cls,
        documents: Iterable[
            tuple[str, bytes] | tuple[str, bytes, str] | tuple[str, bytes, str, str]
        ],
        config: StoreConfig | None = None,
    ) -> "HierarchicalStore":
        """Build a store from ``(key, source[, group_key[, version]])`` items.

        Documents with byte-identical sources collapse to one immutable
        evidence record (the first key wins); callers that need per-title
        aliases must keep them outside the evidence store.
        """
        store = cls(config)
        items: list[tuple[int, str, bytes, str, str]] = []
        for ordinal, item in enumerate(documents):
            if len(item) == 2:
                key, source = item  # type: ignore[misc]
                group_key, version = key, ""
            elif len(item) == 3:
                key, source, group_key = item  # type: ignore[misc]
                version = ""
            else:
                key, source, group_key, version = item  # type: ignore[misc]
            if not isinstance(source, (bytes, bytearray, memoryview)):
                raise TypeError("source must be bytes-like")
            items.append((ordinal, key, bytes(source), group_key, version))
        if not items:
            store.generation = 1
            return store
        leaf_count = max(1, math.ceil(len(items) / store.config.group_size))
        leaf_digests = [
            sha256_hex(f"hecg-leaf-v1:{index}".encode()) for index in range(leaf_count)
        ]
        parent_digests: list[str] = []
        if store.config.dict_mode == "hierarchical" and store.config.max_dict_depth >= 2:
            parent_count = max(1, math.ceil(leaf_count / store.config.parent_fanout))
            parent_digests = [
                sha256_hex(f"hecg-parent-v1:{index}".encode())
                for index in range(parent_count)
            ]
            for digest in parent_digests:
                store.groups[digest] = GroupRecord(digest, None, 1, "parent")
        for index, digest in enumerate(leaf_digests):
            parent = (
                parent_digests[index // store.config.parent_fanout]
                if parent_digests
                else None
            )
            store.groups[digest] = GroupRecord(
                digest, parent, (store.groups[parent].depth + 1) if parent else 0, "leaf"
            )

        # Deterministic order: by source digest, then key/version.
        ordered = sorted(items, key=lambda row: (sha256_hex(row[2]), row[1], row[4], row[0]))
        pending_chunks: dict[str, tuple[bytes, str]] = {}
        pending_docs: list[DocumentRecord] = []
        seen_sources: set[str] = set()
        for ordinal, key, source, group_key, version in ordered:
            source_id = sha256_hex(source)
            if source_id in seen_sources:
                continue
            seen_sources.add(source_id)
            leaf = leaf_digests[store._stable_group_index(group_key, leaf_count)]
            store._group_key_leaf.setdefault(group_key, leaf)
            chunk_ids = []
            for piece in store._chunk_bytes(source):
                digest = sha256_hex(piece)
                chunk_ids.append(digest)
                if digest not in pending_chunks:
                    pending_chunks[digest] = (piece, leaf)
            pending_docs.append(
                DocumentRecord(key, source_id, version, len(source), leaf, chunk_ids, order=ordinal)
            )

        if store.config.dict_mode in ("group", "hierarchical"):
            members: dict[str, list[str]] = {}
            for record in pending_docs:
                members.setdefault(record.group or "", []).extend(record.chunks)
            for leaf, chunk_ids in sorted(members.items()):
                samples = [
                    pending_chunks[digest][0] for digest in sorted(set(chunk_ids))
                ][:512]
                trained = store._train_dictionary(samples, store.config.leaf_dict_bytes)
                if trained is None:
                    continue
                raw, sample_count, sample_bytes = trained
                digest = store._install_dictionary(
                    raw, depth=0, samples=sample_count, sample_bytes=sample_bytes
                )
                if digest is not None:
                    store._leaf_dictionary[leaf] = digest
        if store.config.dict_mode == "hierarchical":
            store._train_parent_dictionaries()

        for digest in sorted(pending_chunks):
            raw, leaf = pending_chunks[digest]
            dictionary = store._leaf_dictionary.get(leaf)
            payload = store._compressor(dictionary).compress(raw)
            store.chunks[digest] = ChunkRecord(
                digest, len(raw), len(payload), dictionary, sha256_hex(payload)
            )
            store._chunk_payloads[digest] = payload
        # Insert in logical version order first, then attach deltas so every
        # base is an earlier version regardless of source-digest ordering.
        for record in sorted(pending_docs, key=lambda item: (item.order, item.source_id)):
            store.docs[record.source_id] = record
            store.by_key.setdefault(record.key, []).append(record.source_id)
        for record in sorted(pending_docs, key=lambda item: (item.order, item.source_id)):
            store._attach_delta(record)
        for key in store.by_key:
            store.by_key[key].sort(key=lambda doc_id: store.docs[doc_id].order)
        store.generation = 1
        store._invalidate()
        return store

    def _train_parent_dictionaries(self) -> None:
        """Train parent dictionaries on child dictionary bytes (bounded depth)."""
        children_by_parent: dict[str, list[str]] = {}
        for leaf, dictionary in sorted(self._leaf_dictionary.items()):
            group = self.groups.get(leaf)
            if group and group.parent:
                children_by_parent.setdefault(group.parent, []).append(dictionary)
        parent_children: dict[str, list[str]] = {}
        for parent, children in sorted(children_by_parent.items()):
            trained = self._parent_dictionary(
                [self._dict_raw[child] for child in sorted(children)],
                self.config.parent_dict_bytes,
            )
            if trained is None:
                continue
            raw, sample_count, sample_bytes = trained
            digest = self._install_dictionary(
                raw,
                depth=1,
                samples=sample_count,
                sample_bytes=sample_bytes,
            )
            if digest is None:
                continue
            self.groups[digest] = GroupRecord(digest, None, 1, "parent")
            compressed = []
            for child in sorted(children):
                if self._compress_dictionary_with(child, digest):
                    compressed.append(child)
            if compressed:
                parent_children[digest] = compressed
            else:
                # An unused parent is pure overhead: remove it and leave the
                # children independently stored.
                del self.dictionaries[digest]
                self._dict_raw.pop(digest, None)
                self._dict_stored.pop(digest, None)
                self.groups.pop(digest, None)
        depth = 1
        while depth < self.config.max_dict_depth:
            level = sorted(
                digest
                for digest, record in self.dictionaries.items()
                if record.depth == depth and record.codec == "raw"
            )
            if len(level) < 4:
                break
            for index in range(0, len(level), self.config.parent_fanout):
                batch = level[index : index + self.config.parent_fanout]
                if len(batch) < 4:
                    continue
                trained = self._parent_dictionary(
                    [self._dict_raw[digest] for digest in batch],
                    self.config.parent_dict_bytes,
                )
                if trained is None:
                    continue
                raw, sample_count, sample_bytes = trained
                parent_digest = self._install_dictionary(
                    raw,
                    depth=depth + 1,
                    samples=sample_count,
                    sample_bytes=sample_bytes,
                )
                if parent_digest is None:
                    continue
                compressed_any = False
                for child in batch:
                    compressed_any |= self._compress_dictionary_with(child, parent_digest)
                if not compressed_any:
                    del self.dictionaries[parent_digest]
                    self._dict_raw.pop(parent_digest, None)
                    self._dict_stored.pop(parent_digest, None)
            depth += 1

    def _attach_delta(self, record: DocumentRecord) -> None:
        if self.config.max_delta_depth == 0:
            return
        history = self.by_key.get(record.key, [])
        base_id = next((doc_id for doc_id in reversed(history) if doc_id != record.source_id), None)
        if base_id is None:
            return
        if self._delta_depth(base_id) >= self.config.max_delta_depth:
            return
        base = self.docs[base_id]
        # Only consider a delta when the version shares real content.
        shared = len(set(base.chunks) & set(record.chunks))
        if shared < 2:
            return
        ops = self._delta_ops(base.chunks, record.chunks)
        if not ops:
            return
        chunk_index = {digest: index for index, digest in enumerate(sorted(self.chunks))}
        next_index = len(chunk_index)
        for digest in record.chunks:
            if digest not in chunk_index:
                chunk_index[digest] = next_index
                next_index += 1
        full_cost = len(_encode_values(chunk_index[d] for d in record.chunks))
        delta_cost = len(_encode_ops(ops)) + len(_encode_values([chunk_index[record.chunks[0]]]))
        if delta_cost < full_cost * (1.0 - self.config.delta_min_saving):
            record.base = base_id
            record.delta_ops = ops

    def _delta_depth(self, doc_id: str) -> int:
        depth = 0
        seen: set[str] = set()
        current = self.docs.get(doc_id)
        while current is not None and current.base is not None:
            if current.source_id in seen:
                raise ValueError("delta cycle detected")
            seen.add(current.source_id)
            depth += 1
            current = self.docs.get(current.base)
        return depth

    @staticmethod
    def _delta_ops(
        base_chunks: Sequence[str], new_chunks: Sequence[str]
    ) -> list[tuple[str, int, int]]:
        """Greedy chunk-aligned delta: copy runs of >= 2, literals otherwise."""
        if not base_chunks or not new_chunks:
            return []
        positions: dict[str, list[int]] = {}
        for index, digest in enumerate(base_chunks):
            positions.setdefault(digest, []).append(index)
        ops: list[tuple[str, int, int]] = []
        index = 0
        while index < len(new_chunks):
            digest = new_chunks[index]
            best_start, best_length = -1, 0
            for start in positions.get(digest, ())[:32]:
                length = 1
                while (
                    start + length < len(base_chunks)
                    and index + length < len(new_chunks)
                    and base_chunks[start + length] == new_chunks[index + length]
                ):
                    length += 1
                if length > best_length:
                    best_start, best_length = start, length
            if best_length >= 2:
                ops.append(("c", best_start, best_length))
                index += best_length
            else:
                ops.append(("l", index, 1))
                index += 1
        return ops

    # ------------------------------------------------------------- mutation

    def add(
        self,
        key: str,
        source: bytes,
        *,
        group_key: str | None = None,
        version: str = "",
    ) -> str:
        """Add one document; returns its immutable evidence id."""
        data = bytes(source)
        source_id = sha256_hex(data)
        if source_id in self.docs:
            return source_id
        leaf = None
        if group_key is not None:
            leaf = self._group_key_leaf.get(group_key)
            if leaf is None:
                leaves = sorted(
                    digest for digest, record in self.groups.items() if record.kind == "leaf"
                )
                if leaves:
                    leaf = leaves[self._stable_group_index(group_key, len(leaves))]
                    self._group_key_leaf[group_key] = leaf
        dictionary = self._leaf_dictionary.get(leaf) if leaf else None
        chunk_ids = []
        for piece in self._chunk_bytes(data):
            digest = sha256_hex(piece)
            chunk_ids.append(digest)
            if digest in self.chunks:
                continue
            payload = self._compressor(dictionary).compress(piece)
            self.chunks[digest] = ChunkRecord(
                digest, len(piece), len(payload), dictionary, sha256_hex(payload)
            )
            self._chunk_payloads[digest] = payload
        record = DocumentRecord(
            key=key,
            source_id=source_id,
            version=version,
            length=len(data),
            group=leaf,
            chunks=chunk_ids,
            order=max((doc.order for doc in self.docs.values()), default=-1) + 1,
        )
        self.docs[source_id] = record
        self.by_key.setdefault(key, []).append(source_id)
        self._attach_delta(record)
        self.generation += 1
        self._invalidate()
        return source_id

    def rebuild_dictionaries(self) -> dict[str, int]:
        """Retrain leaf dictionaries, rewriting affected chunk payloads.

        This is the expensive maintenance path.  ``add`` never retrains
        implicitly, so append-only update cost is measured separately from
        dictionary maintenance.
        """
        before = self.storage_report()["total_bytes"]
        self._leaf_dictionary = {}
        members: dict[str, list[DocumentRecord]] = {}
        for record in self.docs.values():
            members.setdefault(record.group or "", []).append(record)
        for leaf, records in sorted(members.items()):
            samples: list[bytes] = []
            seen: set[str] = set()
            for record in sorted(records, key=lambda item: item.source_id):
                for digest in record.chunks:
                    if digest in seen:
                        continue
                    seen.add(digest)
                    samples.append(self._chunk_raw(digest))
            samples = samples[:512]
            trained = self._train_dictionary(samples, self.config.leaf_dict_bytes)
            if trained is None:
                continue
            raw, sample_count, sample_bytes = trained
            digest = self._install_dictionary(
                raw, depth=0, samples=sample_count, sample_bytes=sample_bytes
            )
            if digest is not None:
                self._leaf_dictionary[leaf] = digest
        self._compressors.clear()
        self._decompressors.clear()
        chunk_group: dict[str, str | None] = {}
        for record in self.docs.values():
            for digest in record.chunks:
                chunk_group.setdefault(digest, record.group)
        for digest, record in self.chunks.items():
            raw = self._chunk_raw(digest)
            dictionary = self._leaf_dictionary.get(chunk_group.get(digest) or "")
            payload = self._compressor(dictionary).compress(raw)
            record.dictionary = dictionary
            record.payload_length = len(payload)
            record.payload_sha256 = sha256_hex(payload)
            self._chunk_payloads[digest] = payload
        self.generation += 1
        self._invalidate()
        after = self.storage_report()["total_bytes"]
        return {"before_bytes": before, "after_bytes": after, "rewritten_bytes": after}

    def _chunk_raw(self, digest: str) -> bytes:
        record = self.chunks[digest]
        return self._decompressor(record.dictionary).decompress(
            self._chunk_payloads[digest], max_output_size=record.raw_length
        )

    # ------------------------------------------------------------- reading

    def _doc(self, doc_id: str) -> DocumentRecord:
        record = self.docs.get(doc_id)
        if record is None:
            raise KeyError(f"unknown document {doc_id}")
        return record

    def _read_chunk(self, digest: str) -> bytes:
        record = self.chunks[digest]
        payload = self._chunk_payloads[digest]
        self.last_read_bytes += len(payload)
        self.last_chunks_read += 1
        if sha256_hex(payload) != record.payload_sha256:
            raise ValueError(f"chunk {digest} payload checksum mismatch")
        raw = self._decompressor(record.dictionary).decompress(
            payload, max_output_size=record.raw_length
        )
        self.last_decompressed_bytes += len(raw)
        if len(raw) != record.raw_length or sha256_hex(raw) != digest:
            raise ValueError(f"chunk {digest} failed raw verification")
        return raw

    def get(self, doc_id: str) -> bytes:
        record = self._doc(doc_id)
        out = bytearray()
        for digest in record.chunks:
            out += self._read_chunk(digest)
        data = bytes(out)
        if len(data) != record.length or sha256_hex(data) != record.source_id:
            raise ValueError(f"document {doc_id} failed whole-source verification")
        return data

    def read_range(self, doc_id: str, start: int, end: int) -> dict[str, Any]:
        """Read a byte range, decompressing and verifying only touched chunks."""
        record = self._doc(doc_id)
        if not (0 <= start <= end <= record.length):
            raise ValueError("range outside document")
        out = bytearray()
        offset = 0
        touched = 0
        for digest in record.chunks:
            raw_length = self.chunks[digest].raw_length
            chunk_end = offset + raw_length
            if chunk_end <= start:
                offset = chunk_end
                continue
            if offset >= end:
                break
            raw = self._read_chunk(digest)
            touched += 1
            lo = max(0, start - offset)
            hi = min(raw_length, end - offset)
            out += raw[lo:hi]
            offset = chunk_end
        if len(out) != end - start:
            raise ValueError("range could not be reconstructed")
        return {
            "bytes": bytes(out),
            "chunks_touched": touched,
            "verified_whole_source": False,
        }

    def dependencies(self, doc_id: str) -> dict[str, Any]:
        record = self._doc(doc_id)
        chunks = set(record.chunks)
        dictionaries: set[str] = set()
        depth = 0
        for digest in chunks:
            current = self.chunks[digest].dictionary
            local = 0
            seen: set[str] = set()
            while current is not None:
                if current in seen:
                    raise ValueError("dictionary parent cycle")
                seen.add(current)
                dictionaries.add(current)
                local += 1
                current = self.dictionaries[current].parent
            depth = max(depth, local)
        return {
            "doc": doc_id,
            "chunks": sorted(chunks),
            "dictionaries": sorted(dictionaries),
            "decompression_depth": max(1, depth) if chunks else 1,
            "delta_base": record.base,
            "delta_ops": len(record.delta_ops or ()),
        }

    def acquisition_cost(
        self,
        doc_id: str,
        acquired_chunks: set[str] | None = None,
        acquired_dictionaries: set[str] | None = None,
        *,
        record_bytes: int = 64,
    ) -> dict[str, Any]:
        """Physical cost of acquiring one document from this store.

        ``warm_bytes`` is what a warm query actually reads: unseen compressed
        chunk payloads plus one record.  ``cold_bytes`` is the one-time
        dictionary closure that must already be resident; it is reported but
        not charged per query, because re-reading a shared dictionary for every
        query would count the same bytes repeatedly.  This is the single
        owner of dependency accounting for both the policy and the reader.
        """
        deps = self.dependencies(doc_id)
        acquired_chunks = acquired_chunks or set()
        acquired_dictionaries = acquired_dictionaries or set()
        new_chunks = [digest for digest in deps["chunks"] if digest not in acquired_chunks]
        new_dictionaries = [
            digest for digest in deps["dictionaries"] if digest not in acquired_dictionaries
        ]
        chunk_bytes = sum(self.chunks[digest].payload_length for digest in new_chunks)
        dictionary_bytes = sum(
            self.dictionaries[digest].stored_length for digest in new_dictionaries
        )
        return {
            "warm_bytes": chunk_bytes + record_bytes,
            "cold_bytes": dictionary_bytes,
            "chunk_bytes": chunk_bytes,
            "dictionary_bytes": dictionary_bytes,
            "chunks": tuple(new_chunks),
            "dictionaries": tuple(new_dictionaries),
            "decompression_depth": deps["decompression_depth"],
            "record_bytes": record_bytes,
        }

    def latest(self, key: str) -> str | None:
        history = self.by_key.get(key)
        return history[-1] if history else None

    def history(self, key: str) -> list[str]:
        return list(self.by_key.get(key, ()))

    def docs_of_chunk(self, digest: str) -> list[DocumentRecord]:
        return [record for record in self.docs.values() if digest in record.chunks]

    def verify(self, deep: bool = True) -> dict[str, Any]:
        max_dict_depth = 0
        for digest, record in self.dictionaries.items():
            depth = 0
            current = record.parent
            seen = {digest}
            while current is not None:
                if current in seen:
                    raise ValueError("dictionary parent cycle")
                seen.add(current)
                depth += 1
                current = self.dictionaries[current].parent
            max_dict_depth = max(max_dict_depth, depth)
        if max_dict_depth > self.config.max_dict_depth:
            raise ValueError(
                f"dictionary depth {max_dict_depth} exceeds {self.config.max_dict_depth}"
            )
        verified = 0
        if deep:
            for doc_id in self.docs:
                self.get(doc_id)
                verified += 1
        return {
            "documents_verified": verified,
            "max_dictionary_depth": max_dict_depth,
            "max_decompression_depth": 1 + max_dict_depth,
            "generation": self.generation,
        }

    # ------------------------------------------------------------- receipts

    def manifest_digest(self) -> str:
        core = {
            "schema": SCHEMA,
            "config": self.config.as_dict(),
            "generation": self.generation,
            "chunks": [
                [digest, record.raw_length, record.payload_length, record.dictionary]
                for digest, record in sorted(self.chunks.items())
            ],
            "docs": [
                [record.source_id, record.chunks, record.group, record.length]
                for record in sorted(self.docs.values(), key=lambda item: (item.order, item.source_id))
            ],
            "dicts": [
                [digest, record.raw_length, record.parent, record.depth]
                for digest, record in sorted(self.dictionaries.items())
            ],
        }
        return sha256_hex(canonical_bytes(core))

    def issue_receipt(self, doc_ids: Sequence[str]) -> dict[str, Any]:
        body = {
            "schema": 1,
            "generation": self.generation,
            "manifest_sha256": self.manifest_digest(),
            "entries": [
                {
                    "doc": doc_id,
                    "source_sha256": self.docs[doc_id].source_id,
                    "chunks": list(self.docs[doc_id].chunks),
                    "dictionaries": sorted(
                        {
                            self.chunks[digest].dictionary
                            for digest in self.docs[doc_id].chunks
                            if self.chunks[digest].dictionary is not None
                        }
                    ),
                }
                for doc_id in doc_ids
            ],
            "issued_ns": time.time_ns(),
            "prev": self._receipts[-1]["receipt_id"] if self._receipts else None,
        }
        receipt = {"receipt_id": sha256_hex(canonical_bytes(body)), "body": body}
        self._receipts.append(receipt)
        self._invalidate()
        return receipt

    def verify_receipt(self, receipt: Mapping[str, Any]) -> str:
        body = dict(receipt["body"])
        receipt_id = sha256_hex(canonical_bytes(body))
        if receipt_id != receipt.get("receipt_id"):
            raise ValueError("receipt id mismatch")
        if body["generation"] > self.generation:
            raise ValueError("receipt is from a future generation")
        if body["manifest_sha256"] != self.manifest_digest():
            raise ValueError("receipt is stale for this manifest")
        for entry in body["entries"]:
            record = self.docs.get(entry["doc"])
            if record is None:
                raise ValueError("receipt references a missing document")
            if record.source_id != entry["source_sha256"]:
                raise ValueError("receipt source identity mismatch")
            if list(record.chunks) != entry["chunks"]:
                raise ValueError("receipt chunk mapping mismatch")
        prev = body.get("prev")
        if prev is not None and prev not in {item["receipt_id"] for item in self._receipts}:
            raise ValueError("receipt chain predecessor missing")
        return receipt_id

    # ------------------------------------------------------------- serialise

    def _encode_doc(
        self,
        record: DocumentRecord,
        chunk_index: Mapping[str, int],
        doc_index: Mapping[str, int],
    ) -> tuple[int, str, int]:
        full = _encode_values(chunk_index[digest] for digest in record.chunks)
        best_enc, best_payload, best_base = 0, full, -1
        if record.delta_ops and record.base in doc_index:
            ops = []
            for kind, first, count in record.delta_ops:
                if kind == "c":
                    ops.append(("c", first, count))
                else:
                    ops.append(("l", chunk_index[record.chunks[first]], count))
            delta = _encode_ops(ops)
            delta_cost = len(delta) + len(_encode_values([doc_index[record.base]]))
            if delta_cost < len(full):
                best_enc, best_payload, best_base = 1, delta, doc_index[record.base]
        return best_enc, best_payload, best_base

    def serialize(self) -> bytes:
        """Return the exact self-contained store bytes.

        Layout: ``MAGIC | uvarint manifest_raw | uvarint manifest_stored |
        manifest_stored | pack``.  The pack holds dictionary payloads followed
        by chunk payloads; the manifest records offsets and lengths.
        """
        if self._serialized is not None:
            return self._serialized
        require_zstandard()
        chunk_order = sorted(self.chunks)
        chunk_index = {digest: index for index, digest in enumerate(chunk_order)}
        doc_ids = sorted(self.docs, key=lambda item: (self.docs[item].order, item))
        doc_index = {doc_id: index for index, doc_id in enumerate(doc_ids)}
        pack = bytearray()
        dict_order = sorted(
            self.dictionaries, key=lambda item: (self.dictionaries[item].depth, item)
        )
        dict_positions = {digest: index for index, digest in enumerate(dict_order)}
        dictionary_rows = []
        for digest in dict_order:
            record = self.dictionaries[digest]
            stored = self._dict_stored[digest]
            offset = len(pack)
            pack += stored
            dictionary_rows.append(
                [
                    _b64(bytes.fromhex(digest)),
                    record.raw_length,
                    len(stored),
                    dict_positions.get(record.parent, -1),
                    record.depth,
                    offset,
                    1 if record.codec == "zstd" else 0,
                    record.trained_samples,
                    record.trained_bytes,
                ]
            )
        chunk_rows = []
        for digest in chunk_order:
            record = self.chunks[digest]
            payload = self._chunk_payloads[digest]
            offset = len(pack)
            pack += payload
            chunk_rows.append(
                [
                    _b64(bytes.fromhex(digest)),
                    record.raw_length,
                    record.payload_length,
                    dict_positions.get(record.dictionary, -1),
                    offset,
                    _b64(bytes.fromhex(record.payload_sha256)),
                ]
            )
        group_rows = []
        group_positions: dict[str, int] = {}
        for digest in sorted(self.groups):
            group_positions[digest] = len(group_rows)
            record = self.groups[digest]
            group_rows.append(
                [
                    _b64(bytes.fromhex(digest)),
                    group_positions.get(record.parent, -1) if record.parent else -1,
                    record.depth,
                    record.kind,
                ]
            )
        doc_rows = []
        for doc_id in doc_ids:
            record = self.docs[doc_id]
            encoding, payload, base_index = self._encode_doc(record, chunk_index, doc_index)
            doc_rows.append(
                [
                    record.key,
                    _b64(bytes.fromhex(record.source_id)),
                    record.version,
                    record.length,
                    group_positions.get(record.group or "", -1),
                    encoding,
                    payload,
                    base_index,
                ]
            )
        manifest = {
            "schema": SCHEMA,
            "config": self.config.as_dict(),
            "generation": self.generation,
            "dicts": dictionary_rows,
            "chunks": chunk_rows,
            "groups": group_rows,
            "docs": doc_rows,
            "receipts": self._receipts,
        }
        raw_manifest = canonical_bytes(manifest)
        compressor = _zstd.ZstdCompressor(level=self.config.level, write_checksum=True)
        stored_manifest = (
            compressor.compress(raw_manifest) if self.config.compress_manifest else raw_manifest
        )
        header = MAGIC + _uvarint(len(raw_manifest)) + _uvarint(len(stored_manifest))
        self._serialized = header + stored_manifest + bytes(pack)
        self._last_manifest_bytes = len(stored_manifest)
        self._last_manifest_raw_bytes = len(raw_manifest)
        self._last_pack_bytes = len(pack)
        return self._serialized

    @classmethod
    def deserialize(cls, blob: bytes) -> "HierarchicalStore":
        require_zstandard()
        if not blob.startswith(MAGIC):
            raise ValueError("not a HECG store")
        offset = len(MAGIC)
        manifest_raw_len, offset = _read_uvarint(blob, offset)
        manifest_stored_len, offset = _read_uvarint(blob, offset)
        stored = blob[offset : offset + manifest_stored_len]
        offset += manifest_stored_len
        pack = blob[offset:]
        try:
            raw = _zstd.ZstdDecompressor().decompress(stored, max_output_size=manifest_raw_len)
        except Exception as exc:  # pragma: no cover - corruption path
            raise ValueError(f"manifest decompression failed: {exc}") from exc
        if len(raw) != manifest_raw_len:
            raise ValueError("manifest length mismatch")
        manifest = json.loads(raw)
        store = cls(StoreConfig(**manifest["config"]))
        store.generation = manifest["generation"]
        store._receipts = list(manifest.get("receipts", []))

        dict_ids: list[str] = []
        dict_parent_positions: list[int] = []
        dict_payloads: list[tuple[str, int, bytes, int]] = []
        for row in manifest["dicts"]:
            digest = _unb64(row[0]).hex()
            store.dictionaries[digest] = DictionaryRecord(
                digest=digest,
                raw_length=row[1],
                stored_length=row[2],
                parent=None,
                depth=row[4],
                codec="zstd" if row[6] else "raw",
                trained_samples=row[7],
                trained_bytes=row[8],
            )
            dict_ids.append(digest)
            dict_parent_positions.append(row[3])
            dict_payloads.append((digest, row[2], pack[row[5] : row[5] + row[2]], row[6]))
        for digest, parent_position in zip(dict_ids, dict_parent_positions):
            if parent_position >= 0:
                store.dictionaries[digest].parent = dict_ids[parent_position]
        # Parents before children: a depth-1 dictionary may decode a depth-0 one.
        for digest, _length, payload, codec in sorted(
            dict_payloads, key=lambda item: (-store.dictionaries[item[0]].depth, item[0])
        ):
            record = store.dictionaries[digest]
            if codec:
                if record.parent is None:
                    raise ValueError("compressed dictionary without parent")
                raw_dict = _zstd.ZstdDecompressor(
                    dict_data=_zstd.ZstdCompressionDict(store._dict_raw[record.parent])
                ).decompress(payload[1:], max_output_size=record.raw_length)
            else:
                raw_dict = payload
            if len(raw_dict) != record.raw_length or sha256_hex(raw_dict) != digest:
                raise ValueError("dictionary payload failed verification")
            store._dict_raw[digest] = raw_dict
            store._dict_stored[digest] = payload

        chunk_ids: list[str] = []
        for row in manifest["chunks"]:
            digest = _unb64(row[0]).hex()
            dictionary = dict_ids[row[3]] if row[3] >= 0 else None
            payload = pack[row[4] : row[4] + row[2]]
            if len(payload) != row[2] or sha256_hex(payload) != _unb64(row[5]).hex():
                raise ValueError("chunk payload failed verification")
            store.chunks[digest] = ChunkRecord(
                digest, row[1], row[2], dictionary, _unb64(row[5]).hex()
            )
            store._chunk_payloads[digest] = payload
            chunk_ids.append(digest)

        group_ids: list[str] = []
        for row in manifest["groups"]:
            digest = _unb64(row[0]).hex()
            parent = group_ids[row[1]] if row[1] >= 0 else None
            store.groups[digest] = GroupRecord(digest, parent, row[2], row[3])
            group_ids.append(digest)

        loaded_doc_ids: list[str] = []
        for row in manifest["docs"]:
            key, source_b64, version, length, group_idx, encoding, payload, base_idx = row
            source_id = _unb64(source_b64).hex()
            if encoding == 0:
                chunks = [chunk_ids[index] for index in _decode_values(payload)]
            else:
                if base_idx < 0 or base_idx >= len(loaded_doc_ids):
                    raise ValueError("delta base must precede its document")
                base_chunks = store.docs[loaded_doc_ids[base_idx]].chunks
                chunks = []
                for kind, first, count in _decode_ops(payload):
                    if kind == "c":
                        chunks.extend(base_chunks[first : first + count])
                    else:
                        chunks.extend(chunk_ids[first : first + count])
            record = DocumentRecord(
                key=key,
                source_id=source_id,
                version=version,
                length=length,
                group=group_ids[group_idx] if group_idx >= 0 else None,
                chunks=chunks,
                order=len(loaded_doc_ids),
            )
            store.docs[source_id] = record
            loaded_doc_ids.append(source_id)
            store.by_key.setdefault(key, []).append(source_id)
        for key in store.by_key:
            store.by_key[key].sort(key=lambda doc_id: store.docs[doc_id].order)
        for digest, record in store.chunks.items():
            if record.dictionary is None:
                continue
            for doc in store.docs.values():
                if doc.group and digest in doc.chunks:
                    store._leaf_dictionary[doc.group] = record.dictionary
                    break
        store._serialized = blob
        store._last_manifest_bytes = manifest_stored_len
        store._last_manifest_raw_bytes = manifest_raw_len
        store._last_pack_bytes = len(pack)
        return store

    def save(self, path: str | Path) -> int:
        blob = self.serialize()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        return len(blob)

    @classmethod
    def load(cls, path: str | Path) -> "HierarchicalStore":
        return cls.deserialize(Path(path).read_bytes())

    # ------------------------------------------------------------- accounting

    def storage_report(self) -> dict[str, Any]:
        if self._report_cache is not None:
            return dict(self._report_cache)
        blob = self.serialize()
        dictionary_bytes = sum(record.stored_length for record in self.dictionaries.values())
        chunk_bytes = sum(record.payload_length for record in self.chunks.values())
        logical = sum(record.length for record in self.docs.values())
        unique_raw = sum(record.raw_length for record in self.chunks.values())
        referenced_raw = sum(
            self.chunks[digest].raw_length
            for record in self.docs.values()
            for digest in record.chunks
        )
        report = {
            "total_bytes": len(blob),
            "manifest_bytes": self._last_manifest_bytes,
            "manifest_raw_bytes": self._last_manifest_raw_bytes,
            "pack_bytes": self._last_pack_bytes,
            "dictionary_bytes": dictionary_bytes,
            "chunk_bytes": chunk_bytes,
            "index_bytes": self._last_manifest_bytes,
            "logical_bytes": logical,
            "unique_chunk_raw_bytes": unique_raw,
            "referenced_chunk_raw_bytes": referenced_raw,
            "dedup_saved_bytes": referenced_raw - unique_raw,
            "compression_saved_bytes": unique_raw - chunk_bytes,
            "overhead_bytes": self._last_manifest_bytes + dictionary_bytes,
            "overhead_fraction": (
                (self._last_manifest_bytes + dictionary_bytes) / len(blob) if blob else 0.0
            ),
            "compression_ratio": logical / len(blob) if blob else 0.0,
            "document_count": len(self.docs),
            "chunk_count": len(self.chunks),
            "dictionary_count": len(self.dictionaries),
            "group_count": len(self.groups),
            "delta_documents": sum(1 for record in self.docs.values() if record.base is not None),
            "generation": self.generation,
            "config": self.config.as_dict(),
            "max_dictionary_depth": max(
                (record.depth for record in self.dictionaries.values()), default=0
            ),
        }
        self._report_cache = report
        return dict(report)

    def reset_read_stats(self) -> None:
        self.last_read_bytes = 0
        self.last_decompressed_bytes = 0
        self.last_chunks_read = 0

    def stats(self) -> dict[str, Any]:
        return self.storage_report()
