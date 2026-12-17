"""Single-writer, generation-snapshotted exact retrieval engine.

Public contract
---------------
Identities
    * ``document_id`` and ``revision_id`` are caller-supplied non-empty strings
      (max 512 chars, no NUL).  A revision id is unique within its document.
    * Re-adding the same ``(document, revision)`` with byte-identical source is
      an idempotent no-op returning the existing revision; re-adding it with
      different bytes raises :class:`~cdg.errors.DuplicateRevision`.
    * Each document has one declared *reference revision*: the first non-deleted
      revision added for it.  The reference is the anchor of the shared index.
Scopes
    * ``active`` = the revision live for each document at the generation.
    * ``all_history`` = every non-tombstone revision committed at or before the
      generation, superseded revisions included.  The two are never merged.
    * ``revision_range`` = global commit sequence in ``[start, end)``.
Counts
    * Phrases are tokenized with the declared tokenizer; overlapping
      occurrences are counted.  A phrase that tokenizes to nothing is rejected.
    * Counts are exact; no ranking, BM25 or approximate scoring exists.
      ``ranked_search`` raises :class:`~cdg.errors.UnsupportedOperation`.
    * A phrase token absent from the vocabulary makes every count zero; it is
      not an error.
Spans and evidence
    * ``find_matches`` returns half-open source-byte spans relative to the
      revision's exact source bytes (identified by SHA-256).
    * ``read_evidence`` returns those bytes after re-verifying their digest.
Persistence
    * Frames, source blobs and shared indexes are content-addressed and
      immutable; the manifest is replaced atomically at commit.
    * Experimental partial reads: with ``frame_read="block"`` a count may be
      answered from published side-cars.  A side-car is used only when
      ``manifest.json`` names it and its digest, length and block size match;
      otherwise the query falls back to the full read and verifies the whole
      frame.  The whole-frame digest is not verified on the partial path.
      ``publish_sidecars`` adds side-cars to an existing store, and
      ``prune_sidecars`` removes files no manifest entry names.
    * ``frame_read_memory_bytes`` bounds the engine's *accounted* cache memory,
      not process RSS.  The two differ in both directions, and the estimate is
      the number eviction acts on.
    * Only committed generations are visible to queries.  Reopening never needs
      construction-time token arrays: frames are decoded from disk.
Concurrency
    * One writer process per root (POSIX ``flock``); a second writer fails fast.
    * Readers may open ``write=False`` concurrently and see only committed
      generations.  An open :class:`GenerationView` is pinned: later commits
      never change what it returns, because its files are immutable.
    * No multi-writer, distributed or cross-process cache coherence is claimed.
Errors
    * ``InvalidIdentifier``, ``InvalidQuery``, ``DuplicateRevision``,
      ``UnknownGeneration``, ``CorruptionError``, ``SchemaError``,
      ``StaleEvidenceError``, ``ReceiptVerificationError``,
      ``ResourceLimitError``, ``UnsupportedOperation``, ``StorageError``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections import Counter
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from . import tokenizer
from .errors import (
    CorruptionError,
    DuplicateRevision,
    InvalidIdentifier,
    InvalidQuery,
    ReceiptVerificationError,
    ResourceLimitError,
    SchemaError,
    StaleEvidenceError,
    StorageError,
    UnsupportedOperation,
    UnknownGeneration,
)
from .model import (
    CountEntry,
    CountResult,
    Limits,
    Match,
    Receipt,
    RevisionRef,
    Scope,
    StorageStats,
)
from .postings import (
    decode_frame,
    decode_vocab,
    encode_frame,
    encode_vocab,
    Frame,
)
from .receipts import (
    ENGINE_ID,
    ReceiptLog,
    build_receipt,
    canonical_bytes,
    digest_object,
    digest_spans,
    validate_structure,
)
from .source_store import SourceStore, sha256_hex
from .compressed_store import MODES as SOURCE_MODES, FrameSourceStore
from .kernels import get_kernel
from .temporal import SharedIndex
from .partial_frame import (
    DEFAULT_BLOCK_RECORDS,
    INDEX_FORMAT as FRAME_INDEX_FORMAT,
    MAX_BLOCK_RECORDS,
    MIN_BLOCK_RECORDS,
    FrameBlockIndex,
    FrameIndexStale,
    build_index as build_frame_block_index,
    index_path_for as frame_index_path,
    write_index as write_frame_index,
)
from . import adaptive

ENGINE_FORMAT = "cdg-engine/1"
MANIFEST = "manifest.json"
VOCAB = "vocab.bin"
VOCAB_DIR = "vocab"
SOURCES = "sources.pack"
FRAMES = "frames"
SHARED = "shared"
FRAME_INDEX = "frame_index"
FRAME_READ_MODES = ("full", "block")
RECEIPTS = "receipts.log"
LOCK = "LOCK"
SCHEMA = 1


def _validate_identifier(value: str, what: str) -> str:
    if not isinstance(value, str):
        raise InvalidIdentifier(f"{what} must be str, got {type(value).__name__}")
    if not value or len(value) > 512:
        raise InvalidIdentifier(f"{what} must be 1..512 characters")
    if "\x00" in value:
        raise InvalidIdentifier(f"{what} must not contain NUL")
    return value


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    try:
        directory = os.open(path.parent, os.O_RDONLY)
    except OSError:  # pragma: no cover - platform specific
        return
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _frame_path(root: Path, digest: str) -> Path:
    return root / FRAMES / digest[:2] / f"{digest}.bin"


def _shared_path(root: Path, digest: str) -> Path:
    return root / SHARED / digest[:2] / f"{digest}.bin"


def _frame_index_path(root: Path, digest: str) -> Path:
    return frame_index_path(root / FRAME_INDEX, digest)


class GenerationView:
    """Pinned read view of one committed generation."""

    def __init__(self, engine: "Engine", generation_id: int):
        self._engine = engine
        self.generation_id = generation_id
        record = engine._generations[generation_id]
        self.digest: str = record["digest"]
        self.max_seq: int = record["max_seq"]
        self.created_ns: int = record["created_ns"]
        self.active: dict[str, str] = dict(record["active"])

    def revisions(self) -> tuple[RevisionRef, ...]:
        return tuple(
            self._engine._ref(record)
            for record in self._engine._records_in_generation(self.generation_id)
        )

    def count_phrase(
        self, phrase: str, scope: str = "active", *, strategy: str = "positional"
    ) -> CountResult:
        if scope not in ("active", "all_history"):
            raise ValueError("generation view supports 'active' and 'all_history'")
        resolved = Scope(scope, generation=self.generation_id)
        return self._engine.count_phrase(phrase, resolved, strategy=strategy)

    def find_matches(self, phrase: str, scope: str = "active") -> tuple[Match, ...]:
        if scope not in ("active", "all_history"):
            raise ValueError("generation view supports 'active' and 'all_history'")
        return self._engine.find_matches(phrase, Scope(scope, generation=self.generation_id))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"GenerationView(gid={self.generation_id}, digest={self.digest[:12]})"


class Engine:
    """Local exact temporal retrieval engine (single writer)."""

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        write: bool = True,
        shared_index: bool = False,
        compact_shared: bool = False,
        compact_threshold: float | None = None,
        representation_policy: str = "fixed",
        representation_model: Mapping[str, Any] | None = None,
        representation_shadow_price: float = 0.0,
        query_cache: bool = False,
        query_cache_entries: int = 512,
        query_cache_bytes: int = 8 * 1024 * 1024,
        reference_cache: bool = True,
        reference_cache_entries: int = 4096,
        reference_cache_bytes: int = 16 * 1024 * 1024,
        frame_block_size: int = 0,
        frame_read: str = "full",
        frame_block_records: int = DEFAULT_BLOCK_RECORDS,
        frame_read_memory_bytes: int = 16 * 1024 * 1024,
        source_mode: str | None = None,
        source_frame_size: int = 4096,
        source_level: int = 3,
        limits: Limits | None = None,
        clock=time.time_ns,
    ):
        if not isinstance(frame_block_size, int) or isinstance(frame_block_size, bool) or frame_block_size < 0:
            raise ValueError("frame_block_size must be a non-negative int")
        if frame_read not in FRAME_READ_MODES:
            raise ValueError(f"frame_read must be one of {FRAME_READ_MODES}")
        if (
            not isinstance(frame_block_records, int)
            or isinstance(frame_block_records, bool)
            or not MIN_BLOCK_RECORDS <= frame_block_records <= MAX_BLOCK_RECORDS
        ):
            # The format's own limit, applied at construction: a later commit or
            # ``publish_sidecars`` must not be the first place that rejects it.
            raise ValueError(
                "frame_block_records must be an int in "
                f"[{MIN_BLOCK_RECORDS}, {MAX_BLOCK_RECORDS}]"
            )
        if (
            not isinstance(frame_read_memory_bytes, int)
            or isinstance(frame_read_memory_bytes, bool)
            or frame_read_memory_bytes < 0
        ):
            raise ValueError("frame_read_memory_bytes must be a non-negative int")
        if compact_shared and not shared_index:
            raise ValueError("compact_shared requires shared_index=True")
        if representation_policy not in adaptive.POLICIES:
            raise ValueError(f"unknown representation_policy {representation_policy!r}")
        if representation_policy != "fixed" and not compact_shared:
            raise ValueError("a non-fixed representation policy requires compact_shared=True")
        if representation_policy in ("ridge", "gbdt", "lagrangian") and representation_model is None:
            raise ValueError(f"representation policy {representation_policy} requires a fitted model")
        if compact_threshold is not None:
            if not compact_shared:
                raise ValueError("compact_threshold requires compact_shared=True")
            if (
                not isinstance(compact_threshold, (int, float))
                or isinstance(compact_threshold, bool)
                or not 0.0 <= float(compact_threshold) <= 1.0
            ):
                raise ValueError("compact_threshold must be in [0, 1]")
        if source_mode is not None and source_mode not in ("raw",) + SOURCE_MODES:
            raise ValueError(f"source_mode must be raw or one of {SOURCE_MODES}")
        if not isinstance(source_frame_size, int) or isinstance(source_frame_size, bool):
            raise ValueError("source_frame_size must be an int")
        if not isinstance(source_level, int) or isinstance(source_level, bool):
            raise ValueError("source_level must be an int")
        self.root = Path(root)
        self.write = bool(write)
        self._requested_source_mode = source_mode
        self._requested_compact = bool(compact_shared)
        self._compact_threshold = (
            None if compact_threshold is None else float(compact_threshold)
        )
        self._source_config: dict[str, Any] = {"kind": "raw"}
        self._source_frame_size = source_frame_size
        self._source_level = source_level
        self._frame_block_size = frame_block_size
        self._clock = clock
        self._lock_handle = None
        self._closed = False
        self._frame_cache: dict[str, Frame] = {}
        self._frame_read = frame_read
        self._frame_block_records = frame_block_records
        self._frame_index_cache: dict[str, FrameBlockIndex] = {}
        # Decoded posting lists, keyed by (frame digest, token id).  Absent
        # tokens are cached as an empty tuple so a repeated query does not
        # touch the frame at all.
        self._partial_cache: dict[tuple[str, int], tuple[int, ...]] = {}
        self._partial_cache_sizes: dict[tuple[str, int], int] = {}
        self._partial_cache_entries = 4096
        # Byte budget for everything the flag keeps in memory: parsed indexes
        # and decoded posting lists.  Provisional experimental target, not a
        # final requirement.
        self._frame_read_memory_bytes = int(frame_read_memory_bytes)
        self._partial_cache_bytes = 0
        self._frame_index_bytes = 0
        self.partial_cache_evictions = 0
        # Published side-cars: frame digest -> manifest entry.  An entry is the
        # trusted binding; a side-car without one is never used.
        self._frame_indexes: dict[str, dict[str, Any]] = {}
        self.partial_full_read_fallbacks = 0
        # Read set of the last partial frame read: (offset, end) in the frame.
        self.last_frame_read_ranges: list[tuple[int, int]] = []
        self.last_frame_index_bytes = 0
        self._shared_cache: dict[str, SharedIndex] = {}
        self._shared_postings_cache: dict[str, dict[int, tuple[int, ...]]] = {}
        self._local_span_cache: dict[str, tuple[tuple[int, int], ...]] = {}
        self._token_array_cache: dict[str, tuple[int, ...]] = {}
        self._compact_token_cache: dict[tuple[str, str], tuple[int, ...]] = {}
        self._compact_frequency_cache: dict[tuple[str, str], dict[int, int]] = {}
        self._binding_verified: set[tuple[str, str]] = set()
        self._source_token_cache: dict[str, tuple[tuple[str, int, int], ...]] = {}
        self._endpoint_prepared_cache: dict[tuple[str, int], Any] = {}
        self._reference_frequency_cache: dict[str, dict[int, int]] = {}
        self._query_cache: dict[tuple, tuple[CountResult, int]] = {}
        self._query_cache_bytes = 0
        if query_cache_entries < 0 or query_cache_bytes < 0:
            raise ValueError("query cache bounds must be non-negative")
        self._query_cache_entries = int(query_cache_entries)
        self._query_cache_limit_bytes = int(query_cache_bytes)
        self._query_cache_enabled = bool(query_cache)
        if representation_shadow_price < 0:
            raise ValueError("representation_shadow_price must be non-negative")
        self._query_cache_hits = 0
        self._query_cache_misses = 0
        self._query_cache_evictions = 0
        self._reference_occurrence_cache: dict[tuple[str, tuple[int, ...]], tuple[list[int], int]] = {}
        self._reference_occurrence_bytes = 0
        self._reference_cache_enabled = bool(reference_cache)
        self._reference_cache_entries = int(reference_cache_entries)
        self._reference_cache_limit_bytes = int(reference_cache_bytes)
        self._reference_cache_hits = 0
        self._reference_cache_misses = 0
        self._reference_cache_evictions = 0
        if reference_cache_entries < 0 or reference_cache_bytes < 0:
            raise ValueError("reference cache bounds must be non-negative")
        self._representation_policy = representation_policy
        self._representation_model = dict(representation_model or {})
        self._representation_shadow_price = float(representation_shadow_price)
        if representation_model is not None and representation_model.get("features") != list(adaptive.FEATURE_NAMES):
            raise ValueError("representation model uses an incompatible feature set")
        self._manifest_shared = bool(shared_index)
        self._manifest_compact = bool(compact_shared)
        self._records: dict[tuple[str, str], dict[str, Any]] = {}
        self._committed_sources: set[str] = set()
        self._documents: dict[str, dict[str, Any]] = {}
        self._generations: list[dict[str, Any]] = []
        self._current_generation = 0
        self._next_seq = 0
        self._pending: list[dict[str, Any]] = []
        self._vocab_list: list[str] = []
        self._vocab_index: dict[str, int] = {}
        self._vocab_dirty = False
        self._shared_mode = bool(shared_index)
        self._limits = limits or Limits()

        manifest_path = self.root / MANIFEST
        if manifest_path.exists():
            self._load()
            # Acquire the writer lock before constructing any writable adapter:
            # source loading may truncate an interrupted tail, and a losing
            # second writer must not mutate the winner's files.
            if self.write:
                self._acquire_writer_lock()
            try:
                self._receipt_log = ReceiptLog(self.root / RECEIPTS)
                referenced_sources = {
                    record["source_sha256"]
                    for record in self._records.values()
                    if not record["deleted"]
                }
                self._open_source_store(
                    writable=self.write, referenced_sources=referenced_sources
                )
                self._check_source_references()
                self._check_revision_source_digests()
            except Exception:
                if self._lock_handle is not None:
                    self._lock_handle.close()
                    self._lock_handle = None
                raise
        else:
            if not self.write:
                raise StorageError(f"no CDG engine at {self.root}")
            self.root.mkdir(parents=True, exist_ok=True)
            self._acquire_writer_lock()
            self._generations = [
                {
                    "gid": 0,
                    "created_ns": self._clock(),
                    "max_seq": -1,
                    "active": {},
                    "vocab_sha256": hashlib.sha256(encode_vocab([])).hexdigest(),
                    "vocab_count": 0,
                    "digest": self._generation_digest(
                        0,
                        {},
                        -1,
                        hashlib.sha256(encode_vocab([])).hexdigest(),
                        0,
                    ),
                }
            ]
            self._current_generation = 0
            self._receipt_log = ReceiptLog(self.root / RECEIPTS)
            if source_mode is None:
                source_mode = "raw"
            if source_mode == "raw":
                self._source_config = {"kind": "raw"}
            else:
                self._source_config = {
                    "kind": "frames",
                    "mode": source_mode,
                    "frame_size": source_frame_size,
                    "level": source_level,
                }
            self._open_source_store(writable=True)
            self._write_vocab()
            self._write_manifest()

    # ------------------------------------------------------------- loading

    def _load(self) -> None:
        raw = (self.root / MANIFEST).read_bytes()
        try:
            manifest = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CorruptionError(f"manifest is not valid JSON: {exc}") from exc
        if not isinstance(manifest, dict):
            raise CorruptionError("manifest is not an object")
        if manifest.get("schema") != SCHEMA or manifest.get("format") != ENGINE_FORMAT:
            raise SchemaError("unsupported engine manifest schema/format")
        if manifest.get("tokenizer") != tokenizer.fingerprint():
            raise SchemaError(
                "tokenizer fingerprint mismatch: store was built with "
                f"{manifest.get('tokenizer')!r}, this runtime is {tokenizer.fingerprint()!r}"
            )
        # Index mode is a property of the store, fixed at creation.
        self._manifest_shared = bool(manifest.get("shared_index", False))
        self._manifest_compact = bool(manifest.get("compact_shared", False))
        if self._manifest_compact and not self._manifest_shared:
            raise CorruptionError("compact_shared is set without shared_index")
        threshold = manifest.get("compact_threshold")
        if threshold is not None:
            if (
                not isinstance(threshold, (int, float))
                or isinstance(threshold, bool)
                or not 0.0 <= float(threshold) <= 1.0
            ):
                raise CorruptionError("compact_threshold is invalid")
            if not self._manifest_compact:
                raise CorruptionError("compact_threshold is set without compact_shared")
            threshold = float(threshold)
        self._compact_threshold = threshold
        policy = manifest.get("representation_policy", "fixed")
        if policy not in adaptive.POLICIES:
            raise CorruptionError("manifest representation_policy is invalid")
        if policy != "fixed" and not self._manifest_compact:
            raise CorruptionError("non-fixed representation policy without compact_shared")
        model = manifest.get("representation_model")
        if model is not None and not isinstance(model, dict):
            raise CorruptionError("manifest representation_model is invalid")
        shadow = manifest.get("representation_shadow_price", 0.0)
        if not isinstance(shadow, (int, float)) or isinstance(shadow, bool) or shadow < 0:
            raise CorruptionError("manifest representation_shadow_price is invalid")
        self._representation_policy = policy
        self._representation_model = dict(model or {})
        self._representation_shadow_price = float(shadow)
        if self._requested_compact and not self._manifest_compact:
            raise SchemaError("store was not built in compact shared mode")
        self._shared_mode = self._manifest_shared
        block_size = manifest.get("frame_block_size", 0)
        if not isinstance(block_size, int) or isinstance(block_size, bool) or block_size < 0:
            raise CorruptionError("manifest frame_block_size is invalid")
        # Frame checkpoints are a property of the store, fixed at creation.
        self._frame_block_size = block_size
        self._limits = Limits(**manifest["limits"])
        source_config = manifest.get("source_store", {"kind": "raw"})
        if not isinstance(source_config, dict) or source_config.get("kind") not in ("raw", "frames"):
            raise CorruptionError("manifest source_store configuration is invalid")
        self._source_config = dict(source_config)
        # Immutable, content-addressed vocabulary snapshots are authoritative;
        # the single vocab.bin file is only a legacy fallback for stores built
        # before snapshots existed.  A crash after writing a new snapshot but
        # before publishing the manifest therefore leaves the old generation
        # readable through the old snapshot.
        self._vocab_list = list(decode_vocab(self._read_vocab(manifest["vocab"]["sha256"])))
        if len(self._vocab_list) != manifest["vocab"]["count"]:
            raise CorruptionError("vocabulary count disagrees with the manifest")
        self._vocab_index = {token: index for index, token in enumerate(self._vocab_list)}
        if len(self._vocab_index) != len(self._vocab_list):
            raise CorruptionError("vocabulary contains duplicate entries")
        self._vocab_digest_cache = manifest["vocab"]["sha256"]

        indexes = manifest.get("frame_indexes", {})
        if not isinstance(indexes, dict):
            raise CorruptionError("manifest frame_indexes is invalid")
        for digest, entry in indexes.items():
            if not isinstance(digest, str) or len(digest) != 64:
                raise CorruptionError("manifest frame_indexes names a bad frame digest")
            if not isinstance(entry, dict):
                raise CorruptionError("manifest frame index entry is invalid")
            if entry.get("format") != FRAME_INDEX_FORMAT:
                raise CorruptionError("manifest frame index format is unsupported")
            if not isinstance(entry.get("sha256"), str) or len(entry["sha256"]) != 64:
                raise CorruptionError("manifest frame index digest is invalid")
            for field in ("bytes", "block_records"):
                if (
                    not isinstance(entry.get(field), int)
                    or isinstance(entry.get(field), bool)
                    or entry[field] < 1
                ):
                    raise CorruptionError(f"manifest frame index {field} is invalid")
        self._frame_indexes = {digest: dict(entry) for digest, entry in indexes.items()}
        self._generations = list(manifest["generations"])
        if not self._generations:
            raise CorruptionError("manifest has no generations")
        previous_vocab = -1
        for gid, record in enumerate(self._generations):
            if record.get("gid") != gid:
                raise CorruptionError("generation ids are not dense and ordered")
            if record.get("digest") != self._generation_digest(
                gid, record["active"], record["max_seq"], record["vocab_sha256"], record["vocab_count"]
            ):
                raise CorruptionError(f"generation {gid} digest mismatch")
            if not 0 <= record["vocab_count"] <= len(self._vocab_list):
                raise CorruptionError("generation vocab count out of range")
            if record["vocab_count"] < previous_vocab:
                raise CorruptionError("generation vocab counts decrease")
            previous_vocab = record["vocab_count"]
            prefix = encode_vocab(self._vocab_list[: record["vocab_count"]])
            if hashlib.sha256(prefix).hexdigest() != record["vocab_sha256"]:
                raise CorruptionError(f"generation {gid} vocabulary digest mismatch")
        max_seq = -1
        for document_id, document in manifest["documents"].items():
            revisions = document["revisions"]
            if not revisions:
                raise CorruptionError(f"document {document_id!r} has no revisions")
            self._documents[document_id] = {
                "reference": document["reference"],
                "revision_ids": [],
            }
            for record in revisions:
                revision_id = record["revision_id"]
                key = (document_id, revision_id)
                if key in self._records:
                    raise CorruptionError("duplicate revision record")
                if record["deleted"]:
                    if record["source_sha256"] is not None or record["frame_sha256"] is not None:
                        raise CorruptionError("tombstone carries source or frame bytes")
                else:
                    if not isinstance(record["source_sha256"], str):
                        raise CorruptionError("live revision is missing its source digest")
                    compact_record = record.get("frame_sha256") is None
                    if compact_record:
                        if not self._manifest_compact or not isinstance(
                            record.get("shared_sha256"), str
                        ):
                            raise CorruptionError("live revision is missing digests")
                    elif not isinstance(record["frame_sha256"], str):
                        raise CorruptionError("live revision has an invalid frame digest")
                for field in ("seq", "generation", "n_tokens"):
                    if not isinstance(record[field], int) or isinstance(record[field], bool):
                        raise CorruptionError(f"revision field {field} is not an int")
                self._records[key] = {**record, "document_id": document_id}
                self._documents[document_id]["revision_ids"].append(revision_id)
                max_seq = max(max_seq, record["seq"])
        self._next_seq = max_seq + 1
        self._current_generation = int(manifest["current_generation"])
        if not 0 <= self._current_generation < len(self._generations):
            raise CorruptionError("current_generation is out of range")
        # Every active entry must be a known revision committed in time, and the
        # active map must be exactly the last revision per document up to the
        # generation's sequence high-water mark.
        for record in self._generations:
            for document_id, revision_id in record["active"].items():
                key = (document_id, revision_id)
                if key not in self._records:
                    raise CorruptionError("generation names an unknown revision")
                if self._records[key]["generation"] > record["gid"]:
                    raise CorruptionError("generation names a revision from the future")
            expected: dict[str, str] = {}
            for document_id, state in self._documents.items():
                latest = None
                for revision_id in state["revision_ids"]:
                    candidate = self._records[(document_id, revision_id)]
                    if candidate["seq"] <= record["max_seq"]:
                        latest = candidate
                if latest is not None:
                    expected[document_id] = latest["revision_id"]
            if expected != record["active"]:
                raise CorruptionError(f"generation {record['gid']} active map is inconsistent")
        self._check_references()

    def _open_source_store(
        self, *, writable: bool, referenced_sources: set[str] | None = None
    ) -> None:
        config = self._source_config
        kind = config.get("kind")
        requested = self._requested_source_mode
        if kind == "raw":
            if requested not in (None, "raw"):
                raise SchemaError(
                    f"store uses uncompressed sources; requested source_mode={requested!r}"
                )
            self._sources = SourceStore(
                self.root / SOURCES,
                writable=writable,
                referenced_sources=referenced_sources,
            )
            return
        mode = config.get("mode")
        frame_size = config.get("frame_size")
        level = config.get("level")
        if mode not in SOURCE_MODES:
            raise CorruptionError("manifest source_store mode is invalid")
        if not isinstance(frame_size, int) or isinstance(frame_size, bool) or frame_size < 64:
            raise CorruptionError("manifest source_store frame_size is invalid")
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 19:
            raise CorruptionError("manifest source_store level is invalid")
        if requested not in (None, mode):
            raise SchemaError(
                f"store uses source_mode={mode!r}; requested source_mode={requested!r}"
            )
        self._sources = FrameSourceStore(
            self.root,
            mode=mode,
            frame_size=frame_size,
            level=level,
            writable=writable,
        )

    def _check_source_references(self) -> None:
        # Every committed revision must have its source payload present.  An
        # unreferenced trailing record may be an interrupted write, but a
        # committed reference is never silently dropped.
        committed: set[str] = set()
        for record in self._records.values():
            if record["deleted"]:
                continue
            digest = record["source_sha256"]
            if digest not in self._sources:
                raise CorruptionError(
                    f"committed source {digest} is missing from the store"
                )
            expected_map = record.get("source_map_sha256")
            if expected_map is not None:
                actual_map = getattr(self._sources, "mapping_digest", lambda _: None)(digest)
                if actual_map != expected_map:
                    raise CorruptionError(
                        f"committed source {digest} has an unauthenticated frame mapping"
                    )
            committed.add(digest)
        self._committed_sources = committed

    def _check_revision_source_digests(self) -> None:
        """Open-time half of the revision-source binding check.

        The generation digest covers generation summaries, not revision records,
        so a C1 edit can point a live revision at another committed source and
        still satisfy every other open-time check (OD-1, V2).  The full token
        identity comparison costs one tokenization per source, so it is deferred
        to the first read of each revision (:meth:`_verify_revision_binding`).

        At open only the cheap part runs: each source a live revision names is
        read back through the store and its whole-source digest is recomputed.
        That is one pass over the source bytes, and it covers framed and compact
        (frame-less) revisions alike.  It is **not** a binding check and it does
        not close OD-1.  A raw store has already hashed every payload while it
        loaded, so for that mode the loop adds no detection; for a framed store
        its marginal detection is the whole-source digest, which the frame load
        does not check.  The comparison is written out here, rather than left to
        the store's own verification, so this property does not rest on another
        module's implementation detail.
        """
        verified: set[str] = set()
        for record in self._records.values():
            if record["deleted"]:
                continue
            digest = record["source_sha256"]
            if digest in verified:
                continue
            payload = self._sources.get(digest)
            if sha256_hex(payload) != digest:
                raise CorruptionError(
                    f"source {digest} does not hash to the digest its revision records"
                )
            verified.add(digest)

    def _source_tokens(self, digest: str) -> tuple[tuple[str, int, int], ...]:
        """Text and byte span of every token the declared tokenizer produces."""
        cached = self._source_token_cache.get(digest)
        if cached is not None:
            return cached
        tokens = tuple(
            (token.text, token.start, token.end)
            for token in tokenizer.tokenize(self._sources.get(digest))
        )
        if len(self._source_token_cache) >= 32:
            self._source_token_cache.pop(next(iter(self._source_token_cache)))
        self._source_token_cache[digest] = tokens
        return tokens

    def _verify_revision_binding(self, record: Mapping[str, Any]) -> None:
        """Deferred half: a revision's tokens must be the tokens of its source.

        The recorded token ids and spans are compared with what the declared
        tokenizer produces for the bytes ``source_sha256`` names.  Equal layouts
        are not enough: the token *texts* must match too, so a rebinding between
        two sources with the same token count and the same byte spans is refused
        before any span is served from the revision.  Compact, frame-less
        revisions are reconstructed from their shared alignment and compared the
        same way.  The verdict is cached for the life of this engine instance,
        so the cost is paid once per revision that is actually read.

        The comparison is between the record's own two halves, so it is a
        consistency test, not a commitment (V2).  Two C1 edits keep the record
        self-consistent and pass it; both are recorded as accepted limits, with
        tests that assert the accepted behaviour:

        * pointing the record at another revision's existing
          ``(source_sha256, frame_sha256, n_tokens)`` triple, which then serves
          that revision's span for the same bytes;
        * naming a source that differs from the original only in case or in
          separators, which ``tokenizer._normalize`` (NFKC plus casefold) maps to
          the same token texts, so the served span slices the new bytes.

        A missing or undecodable frame raises here, because a read is the first
        place it is needed; that is the same rejection point as before.
        """
        key = (record["document_id"], record["revision_id"])
        if key in self._binding_verified:
            return
        digest = record["source_sha256"]
        label = f"{key[0]}/{key[1]}"
        source_tokens = self._source_tokens(digest)
        if record["n_tokens"] != len(source_tokens):
            raise CorruptionError(
                f"revision {label} records {record['n_tokens']} tokens but source "
                f"{digest} has {len(source_tokens)}"
            )
        expected_texts = tuple(token[0] for token in source_tokens)
        expected_spans = tuple((token[1], token[2]) for token in source_tokens)
        if record["frame_sha256"] is None:
            shared = self._shared(record)
            reference = self._records[
                (record["document_id"], self._documents[record["document_id"]]["reference"])
            ]
            token_ids = self._compact_token_array(
                record, shared, self._token_array(reference)
            )
            spans = tuple(self._local_token_spans(record, shared))
        else:
            frame = self._frame(record)
            token_ids = self._token_array(record)
            spans = tuple(frame.spans)
        vocabulary = self._vocab_list
        texts = tuple(
            vocabulary[token_id]
            if 0 <= token_id < len(vocabulary)
            else None
            for token_id in token_ids
        )
        if texts != expected_texts or spans != expected_spans:
            raise CorruptionError(
                f"revision {label} token identity does not match the bytes of "
                f"source {digest}"
            )
        self._binding_verified.add(key)

    def _bind_legacy_source_mappings(self) -> int:
        """Bind pre-digest compressed records to their canonical frame maps.

        Older CDG-002 stores recorded a source digest but not the digest of the
        source-to-frame mapping.  The mapping itself was still checksummed on
        disk, so the digest can be derived safely.  This never changes retrieval
        semantics and never invents a mapping: a missing attachment is a
        corruption error.
        """
        binder = getattr(self._sources, "mapping_digest", None)
        if binder is None:
            return 0
        migrated = 0
        for record in self._records.values():
            if record["deleted"] or record.get("source_map_sha256") is not None:
                continue
            digest = record["source_sha256"]
            actual = binder(digest)
            if actual is None:
                raise CorruptionError(
                    f"committed source {digest} has no frame mapping to bind"
                )
            record["source_map_sha256"] = actual
            migrated += 1
        return migrated

    def migrate_legacy_source_mappings(self) -> dict[str, int]:
        """Atomically publish manifest-bound digests for legacy compressed records.

        The caller must have opened the store writable.  Pending uncommitted
        revisions are refused so migration cannot publish them as a side effect.
        Re-running the migration is a no-op.  If the manifest replacement is
        interrupted, the previous manifest remains authoritative and the old
        records are still readable.
        """
        self._require_writable()
        if self._pending:
            raise StorageError("commit pending revisions before migrating source mappings")
        migrated = self._bind_legacy_source_mappings()
        if migrated:
            self._write_manifest()
        return {"migrated": migrated, "binding": "source_map_sha256"}

    def _check_references(self) -> None:
        for document_id, document in self._documents.items():
            reference = document["reference"]
            if reference is None:
                continue
            key = (document_id, reference)
            if key not in self._records:
                raise CorruptionError(f"document {document_id!r} names an unknown reference")
            if self._records[key]["deleted"]:
                raise CorruptionError(f"document {document_id!r} reference is a tombstone")
            first = self._first_live_revision(document_id)
            if first is None or first["revision_id"] != reference:
                raise CorruptionError(f"document {document_id!r} reference is not its first live revision")


    # ------------------------------------------------------------- manifest

    @staticmethod
    def _generation_digest(
        gid: int,
        active: Mapping[str, str],
        max_seq: int,
        vocab_sha256: str,
        vocab_count: int,
    ) -> str:
        return digest_object(
            {
                "gid": gid,
                "active": dict(sorted(active.items())),
                "max_seq": max_seq,
                "vocab_sha256": vocab_sha256,
                "vocab_count": vocab_count,
            }
        )

    def _manifest(self) -> dict[str, Any]:
        documents: dict[str, Any] = {}
        for document_id, state in self._documents.items():
            records = [
                self._records[(document_id, revision_id)]
                for revision_id in state["revision_ids"]
            ]
            records.sort(key=lambda record: record["seq"])
            documents[document_id] = {
                "reference": state["reference"],
                "revisions": [self._record_json(record) for record in records],
            }
        return {
            "schema": SCHEMA,
            "format": ENGINE_FORMAT,
            "tokenizer": tokenizer.fingerprint(),
            "shared_index": self._shared_mode,
            "compact_shared": self._manifest_compact,
            "compact_threshold": self._compact_threshold,
            "representation_policy": self._representation_policy,
            "representation_model": self._representation_model or None,
            "representation_shadow_price": self._representation_shadow_price,
            "frame_block_size": self._frame_block_size,
            "source_store": self._source_config,
            "limits": {
                "max_source_bytes": self._limits.max_source_bytes,
                "max_revisions": self._limits.max_revisions,
                "max_tokens_per_revision": self._limits.max_tokens_per_revision,
                "max_phrase_tokens": self._limits.max_phrase_tokens,
                "max_frame_bytes": self._limits.max_frame_bytes,
                "max_spans": self._limits.max_spans,
            },
            "vocab": {"sha256": self._vocab_sha256, "count": len(self._vocab_list)},
            **(
                {"frame_indexes": dict(sorted(self._frame_indexes.items()))}
                if self._frame_indexes
                else {}
            ),
            "documents": documents,
            "generations": self._generations,
            "current_generation": self._current_generation,
        }

    @staticmethod
    def _record_json(record: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "revision_id": record["revision_id"],
            "seq": record["seq"],
            "generation": record["generation"],
            "source_sha256": record["source_sha256"],
            "source_map_sha256": record.get("source_map_sha256"),
            "frame_sha256": record["frame_sha256"],
            "shared_sha256": record["shared_sha256"],
            "n_tokens": record["n_tokens"],
            "deleted": record["deleted"],
            "language": record["language"],
        }

    def _write_manifest(self) -> None:
        data = canonical_bytes(self._manifest()) + b"\n"
        _atomic_write(self.root / MANIFEST, data)

    @property
    def _vocab_sha256(self) -> str:
        if not hasattr(self, "_vocab_digest_cache") or self._vocab_dirty:
            return hashlib.sha256(encode_vocab(self._vocab_list)).hexdigest()
        return self._vocab_digest_cache

    def _vocab_snapshot_path(self, digest: str) -> Path:
        return self.root / VOCAB_DIR / f"{digest}.bin"

    def _read_vocab(self, digest: str) -> bytes:
        candidates = (self._vocab_snapshot_path(digest), self.root / VOCAB)
        for path in candidates:
            if path.exists():
                blob = path.read_bytes()
                if sha256_hex(blob) == digest:
                    return blob
        raise CorruptionError(
            f"vocabulary snapshot {digest} is missing or does not match its digest"
        )

    def _write_vocab(self) -> None:
        blob = encode_vocab(self._vocab_list)
        digest = hashlib.sha256(blob).hexdigest()
        snapshot = self._vocab_snapshot_path(digest)
        if snapshot.exists():
            if sha256_hex(snapshot.read_bytes()) != digest:
                raise CorruptionError("existing vocabulary snapshot does not match its name")
        else:
            _atomic_write(snapshot, blob)
        self._vocab_digest_cache = digest
        self._vocab_dirty = False

    # ------------------------------------------------------------- locking

    def _acquire_writer_lock(self) -> None:
        handle = open(self.root / LOCK, "a+b")
        try:
            import fcntl
        except ImportError as exc:  # pragma: no cover - non-POSIX
            handle.close()
            raise StorageError(
                "writable engines require POSIX fcntl locking; refusing to allow "
                "concurrent writers on this platform"
            ) from exc
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise StorageError("another writer already holds this engine root") from exc
        self._lock_handle = handle

    # ------------------------------------------------------------- mutation

    def add_revision(
        self,
        document_id: str,
        revision_id: str,
        source_bytes: bytes,
        *,
        language: str | None = None,
    ) -> RevisionRef:
        self._require_writable()
        document_id = _validate_identifier(document_id, "document_id")
        revision_id = _validate_identifier(revision_id, "revision_id")
        if not isinstance(source_bytes, (bytes, bytearray, memoryview)):
            raise TypeError("source_bytes must be bytes-like")
        source = bytes(source_bytes)
        if len(source) > self._limits.max_source_bytes:
            raise ResourceLimitError(
                f"source is {len(source)} bytes, limit is {self._limits.max_source_bytes}"
            )
        if len(self._records) + len(self._pending) >= self._limits.max_revisions:
            raise ResourceLimitError("revision limit reached")
        digest = sha256_hex(source)
        existing = self._records.get((document_id, revision_id))
        if existing is not None:
            if existing["deleted"] or existing["source_sha256"] != digest:
                raise DuplicateRevision(
                    f"{document_id}/{revision_id} already exists with different content"
                )
            return self._ref(existing)
        for candidate in self._pending:
            if candidate["document_id"] == document_id and candidate["revision_id"] == revision_id:
                if candidate["source_sha256"] != digest:
                    raise DuplicateRevision(
                        f"{document_id}/{revision_id} is already pending with different content"
                    )
                return self._ref(candidate)

        tokens = tokenizer.tokenize(source)
        if len(tokens) > self._limits.max_tokens_per_revision:
            raise ResourceLimitError(
                f"revision has {len(tokens)} tokens, limit is {self._limits.max_tokens_per_revision}"
            )
        token_ids, new_tokens = self._intern(tokens)
        state = self._documents.get(document_id)
        if state is None:
            state = {"reference": None, "revision_ids": []}
            self._documents[document_id] = state
        reference = state["reference"]
        # Shared revisions can be represented compactly or as a full frame.
        # The deterministic adaptive rule charges the measured local-token
        # fraction: revisions dominated by copied equal regions choose compact;
        # heavily rewritten or very short revisions keep a full frame.  The
        # reference revision always keeps a full positional frame.
        shared_sha = None
        shared = None
        if self._shared_mode and reference is not None:
            reference_record = self._records.get((document_id, reference))
            if reference_record is None:
                reference_record = next(
                    (
                        candidate
                        for candidate in self._pending
                        if candidate["document_id"] == document_id
                        and candidate["revision_id"] == reference
                    ),
                    None,
                )
            if reference_record is None:
                raise CorruptionError("reference revision record is missing")
            reference_ids = self._token_array(reference_record)
            shared = SharedIndex.build(reference_ids, token_ids)
            shared_blob = shared.encode()
            shared_sha = sha256_hex(shared_blob)
        compact_revision = False
        if self._manifest_compact and reference is not None and shared is not None:
            features = adaptive.features_from_shared(
                shared, len(self._token_array(reference_record))
            )
            compact_revision = adaptive.choose_compact(
                features,
                policy=self._representation_policy,
                threshold=self._compact_threshold,
                model=self._representation_model or None,
                shadow_price=self._representation_shadow_price,
            )
        frame_sha = None
        if not compact_revision:
            positions: dict[int, list[int]] = {}
            for position, token_id in enumerate(token_ids):
                positions.setdefault(token_id, []).append(position)
            spans = [(token.start, token.end) for token in tokens]
            frame_blob = encode_frame(
                positions, spans, len(tokens), block_size=self._frame_block_size
            )
            if len(frame_blob) > self._limits.max_frame_bytes:
                raise ResourceLimitError("frame exceeds max_frame_bytes")
            frame_sha = sha256_hex(frame_blob)
            self._install_blob(_frame_path(self.root, frame_sha), frame_blob)
        source_sha = self._sources.put(source)
        if shared is not None:
            self._install_blob(_shared_path(self.root, shared_sha), shared_blob)

        record = {
            "document_id": document_id,
            "revision_id": revision_id,
            "seq": self._next_seq,
            "generation": len(self._generations),
            "source_sha256": source_sha,
            "source_map_sha256": (
                self._sources.mapping_digest(source_sha)
                if hasattr(self._sources, "mapping_digest")
                else None
            ),
            "frame_sha256": frame_sha,
            "shared_sha256": shared_sha,
            "n_tokens": len(tokens),
            "deleted": False,
            "language": language,
        }
        self._next_seq += 1
        self._records[(document_id, revision_id)] = record
        state["revision_ids"].append(revision_id)
        if reference is None:
            state["reference"] = revision_id
        self._pending.append(record)
        if new_tokens:
            self._vocab_dirty = True
        return self._ref(record)

    def add_deletion(self, document_id: str, revision_id: str) -> RevisionRef:
        """Commit a tombstone revision; the document leaves the active set."""
        self._require_writable()
        document_id = _validate_identifier(document_id, "document_id")
        revision_id = _validate_identifier(revision_id, "revision_id")
        existing = self._records.get((document_id, revision_id))
        if existing is not None:
            if not existing["deleted"]:
                raise DuplicateRevision(
                    f"{document_id}/{revision_id} already exists as a live revision"
                )
            return self._ref(existing)
        state = self._documents.get(document_id)
        if state is None:
            state = {"reference": None, "revision_ids": []}
            self._documents[document_id] = state
        record = {
            "document_id": document_id,
            "revision_id": revision_id,
            "seq": self._next_seq,
            "generation": len(self._generations),
            "source_sha256": None,
            "source_map_sha256": None,
            "frame_sha256": None,
            "shared_sha256": None,
            "n_tokens": 0,
            "deleted": True,
            "language": None,
        }
        self._next_seq += 1
        self._records[(document_id, revision_id)] = record
        state["revision_ids"].append(revision_id)
        self._pending.append(record)
        return self._ref(record)

    def commit_generation(self, label: str | None = None) -> int:
        """Atomically publish every pending revision as a new generation."""
        self._require_writable()
        if not self._pending:
            return self._current_generation
        if self._vocab_dirty:
            self._write_vocab()
        gid = len(self._generations)
        previous_generation = self._current_generation
        pending = self._pending
        active = dict(self._generations[self._current_generation]["active"])
        max_seq = self._generations[self._current_generation]["max_seq"]
        for record in pending:
            record["generation"] = gid
            active[record["document_id"]] = record["revision_id"]
            max_seq = max(max_seq, record["seq"])
        vocab_sha = self._vocab_sha256
        record = {
            "gid": gid,
            "created_ns": self._clock(),
            "max_seq": max_seq,
            "active": active,
            "vocab_sha256": vocab_sha,
            "vocab_count": len(self._vocab_list),
            "digest": self._generation_digest(
                gid, active, max_seq, vocab_sha, len(self._vocab_list)
            ),
            "label": label,
        }
        self._generations.append(record)
        self._current_generation = gid
        self._pending = []
        indexes_before = dict(self._frame_indexes)
        try:
            if self._frame_read != "full":
                # Publish one side-car per new frame *before* the manifest that
                # names it.  A crash in between leaves an unreferenced file,
                # never a referenced one that is missing or half written.
                for item in pending:
                    frame_digest = item.get("frame_sha256")
                    if frame_digest is not None and frame_digest not in self._frame_indexes:
                        self._publish_frame_index(frame_digest)
            # New stores bind mappings at add time; this also upgrades any
            # legacy records when the next generation is published.
            self._bind_legacy_source_mappings()
            self._write_manifest()
        except Exception:
            # Publication failed; keep the in-memory writer consistent with the
            # last committed manifest so a later retry does not invent a gap in
            # the generation sequence.  Content-addressed blobs are harmless
            # orphans and remain reusable by the retry.
            del self._generations[gid:]
            self._current_generation = previous_generation
            self._pending = pending
            self._frame_indexes = indexes_before
            for item in pending:
                item["generation"] = previous_generation
            raise
        self._committed_sources.update(
            item["source_sha256"]
            for item in pending
            if not item["deleted"] and item.get("source_sha256") is not None
        )
        # The commit succeeded, so any side-car the manifest does not name is an
        # orphan from an earlier failed attempt.  Best effort: a locked or busy
        # file must not turn a published commit into an error.
        try:
            self.prune_sidecars()
        except OSError:
            pass
        self.clear_cache()
        return gid

    def _intern(self, tokens: Sequence[tokenizer.Token]) -> tuple[list[int], list[str]]:
        ids: list[int] = []
        new: list[str] = []
        index = self._vocab_index
        for token in tokens:
            token_id = index.get(token.text)
            if token_id is None:
                token_id = len(self._vocab_list)
                self._vocab_list.append(token.text)
                index[token.text] = token_id
                new.append(token.text)
            ids.append(token_id)
        return ids, new

    def _install_blob(self, path: Path, blob: bytes) -> None:
        if path.exists():
            if path.stat().st_size != len(blob):
                raise CorruptionError(f"content-addressed blob {path.name} has wrong size")
            return
        _atomic_write(path, blob)

    # ------------------------------------------------------------- reads

    def _require_open(self) -> None:
        if self._closed:
            raise StorageError("engine is closed")

    def _require_writable(self) -> None:
        self._require_open()
        if not self.write:
            raise UnsupportedOperation("engine was opened read-only")

    def _ref(self, record: Mapping[str, Any]) -> RevisionRef:
        return RevisionRef(
            document_id=record["document_id"],
            revision_id=record["revision_id"],
            seq=record["seq"],
            generation=record["generation"],
            source_sha256=record["source_sha256"],
            frame_sha256=record["frame_sha256"],
            n_tokens=record["n_tokens"],
            deleted=record["deleted"],
            language=record["language"],
        )

    def _records_in_generation(self, gid: int) -> list[dict[str, Any]]:
        record = self._generations[gid]
        max_seq = record["max_seq"]
        records = [
            item for item in self._records.values() if item["seq"] <= max_seq
        ]
        records.sort(key=lambda item: (item["document_id"], item["seq"]))
        return records

    def _first_live_revision(self, document_id: str) -> dict[str, Any] | None:
        state = self._documents.get(document_id)
        if state is None:
            return None
        for revision_id in state["revision_ids"]:
            record = self._records[(document_id, revision_id)]
            if not record["deleted"]:
                return record
        return None

    def _frame(self, record: Mapping[str, Any]) -> Frame:
        digest = record["frame_sha256"]
        if digest is None:
            raise UnsupportedOperation("compact shared revision has no full positional frame")
        cached = self._frame_cache.get(digest)
        if cached is not None:
            return cached
        path = _frame_path(self.root, digest)
        try:
            blob = path.read_bytes()
        except FileNotFoundError as exc:
            raise CorruptionError(f"frame {digest} is missing") from exc
        frame = decode_frame(blob, expected_sha256=digest, vocab_size=len(self._vocab_list))
        if len(self._frame_cache) >= 64:
            self._frame_cache.pop(next(iter(self._frame_cache)))
        self._frame_cache[digest] = frame
        return frame

    def _local_token_spans(
        self, record: Mapping[str, Any], shared: SharedIndex
    ) -> tuple[tuple[int, int], ...]:
        digest = record["source_sha256"]
        cached = self._local_span_cache.get(digest)
        if cached is not None:
            return cached
        source = self._sources.get(digest)
        tokens = tokenizer.tokenize(source)
        spans = tuple((token.start, token.end) for token in tokens)
        if len(spans) != shared.rev_len:
            raise CorruptionError("source tokenization disagrees with the shared revision length")
        for position, token_id in zip(shared.local_positions, shared.local_token_ids):
            if token_id >= len(self._vocab_list) or self._vocab_list[token_id] != tokens[position].text:
                raise CorruptionError("local token identity disagrees with the vocabulary")
        if len(self._local_span_cache) >= 32:
            self._local_span_cache.pop(next(iter(self._local_span_cache)))
        self._local_span_cache[digest] = spans
        return spans

    def _reference_frequencies(self, document_id: str) -> dict[int, int]:
        """Token-id counts in the reference frame, used only to pick an anchor."""
        cached = self._reference_frequency_cache.get(document_id)
        if cached is not None:
            return cached
        state = self._documents.get(document_id)
        if state is None or state["reference"] is None:
            return {}
        frame = self._frame(self._records[(document_id, state["reference"])])
        frequencies = {token_id: len(positions) for token_id, positions in frame.positions.items()}
        if len(self._reference_frequency_cache) >= 32:
            self._reference_frequency_cache.pop(next(iter(self._reference_frequency_cache)))
        self._reference_frequency_cache[document_id] = frequencies
        return frequencies

    def _anchor_context(
        self,
        record: Mapping[str, Any],
        shared: SharedIndex,
        token_ids: Sequence[int],
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]],
    ) -> tuple[int, list[int], Mapping[int, tuple[int, ...]]]:
        """Rarest-anchor selection shared by count and match enumeration.

        The anchor is chosen from posting *cardinalities*, not by materialising
        every phrase token's occurrence list.  Only the winning token is read,
        which removes one full reference-posting scan per additional non-anchor
        query token.
        """
        digest = record["shared_sha256"]
        local_postings = self._shared_postings_cache.get(digest)
        if local_postings is None:
            local_postings = shared.local_postings()
            if len(self._shared_postings_cache) >= 32:
                self._shared_postings_cache.pop(next(iter(self._shared_postings_cache)))
            self._shared_postings_cache[digest] = local_postings
        frequencies = self._reference_frequencies(record["document_id"])
        anchor_offset = 0
        anchor_weight = None
        for offset, token_id in enumerate(token_ids):
            weight = frequencies.get(token_id, 0) + len(local_postings.get(token_id, ()))
            if anchor_weight is None or weight < anchor_weight:
                anchor_weight = weight
                anchor_offset = offset
        anchor_token = token_ids[anchor_offset]
        anchor_occurrences = self._reference_occurrences(
            record["document_id"], (anchor_token,), reference_cache
        )
        return anchor_offset, anchor_occurrences, local_postings

    def _compact_match_starts(
        self,
        record: Mapping[str, Any],
        token_ids: Sequence[int],
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]],
    ) -> tuple[tuple[int, ...], SharedIndex, list[int]]:
        document_id = record["document_id"]
        state = self._documents[document_id]
        shared = self._shared(record)
        reference = self._records[(document_id, state["reference"])]
        reference_ids = self._token_array(reference)
        occurrences = self._reference_occurrences(document_id, token_ids, reference_cache)
        anchor_offset, anchor_occurrences, local_postings = self._anchor_context(
            record, shared, token_ids, reference_cache
        )
        starts = shared.match_starts(
            token_ids,
            occurrences,
            reference_ids,
            anchor_offset,
            anchor_occurrences,
            local_postings,
        )
        return starts, shared, reference_ids

    def _compact_spans(
        self,
        record: Mapping[str, Any],
        shared: SharedIndex,
        starts: Sequence[int],
        phrase_length: int,
    ) -> tuple[tuple[int, int], ...]:
        # Token equality does not imply source-byte equality: whitespace,
        # punctuation or a prior insertion can shift every later byte even when
        # a copied token region is identical.  Spans are therefore reconstructed
        # from the revision's verified source bytes, never borrowed from the
        # reference frame.
        spans = self._local_token_spans(record, shared)
        out = []
        for start in starts:
            if start < 0 or start + phrase_length > len(spans):
                raise CorruptionError("compact match start is outside the revision")
            out.append((spans[start][0], spans[start + phrase_length - 1][1]))
        return tuple(out)

    def _shared(self, record: Mapping[str, Any]) -> SharedIndex:
        digest = record["shared_sha256"]
        cached = self._shared_cache.get(digest)
        if cached is not None:
            return cached
        path = _shared_path(self.root, digest)
        try:
            blob = path.read_bytes()
        except FileNotFoundError as exc:
            raise CorruptionError("shared index blob is missing") from exc
        if sha256_hex(blob) != digest:
            raise CorruptionError("shared index digest mismatch")
        shared = SharedIndex.decode(blob, vocab_size=len(self._vocab_list))
        if len(self._shared_cache) >= 64:
            self._shared_cache.pop(next(iter(self._shared_cache)))
        self._shared_cache[digest] = shared
        return shared

    def _token_array(self, record: Mapping[str, Any]) -> tuple[int, ...]:
        """Reconstruct the token-id sequence of a revision from its postings."""
        digest = record["frame_sha256"]
        cached = self._token_array_cache.get(digest)
        if cached is not None:
            return cached
        frame = self._frame(record)
        array = [0] * frame.n_tokens
        covered = 0
        for token_id, positions in frame.positions.items():
            for position in positions:
                array[position] = token_id
                covered += 1
        if covered != frame.n_tokens:
            raise CorruptionError("frame does not cover every position")
        value = tuple(array)
        if len(self._token_array_cache) >= 64:
            self._token_array_cache.pop(next(iter(self._token_array_cache)))
        self._token_array_cache[digest] = value
        return value

    def _compact_cache_key(self, record: Mapping[str, Any]) -> tuple[str, str]:
        """An alignment blob identifies the delta, not the reference tokens.

        Two documents can have identical alignments and local token IDs while
        their copied tokens differ. Bind every reconstructed-token/frequency
        cache entry to both the shared blob and its immutable reference frame.
        """
        document_id = record["document_id"]
        reference_id = self._documents[document_id]["reference"]
        reference = self._records[(document_id, reference_id)]
        frame_digest = reference["frame_sha256"]
        if frame_digest is None:
            raise CorruptionError("compact reference lacks a positional frame")
        return (record["shared_sha256"], frame_digest)

    def _compact_token_array(
        self, record: Mapping[str, Any], shared: SharedIndex, reference_ids: Sequence[int]
    ) -> tuple[int, ...]:
        """Materialise one revision's token ids for fast exact verification."""
        digest = self._compact_cache_key(record)
        cached = self._compact_token_cache.get(digest)
        if cached is not None:
            return cached
        array = [0] * shared.rev_len
        for region in shared.alignment.regions:
            array[region.rev_start : region.rev_end] = reference_ids[
                region.ref_start : region.ref_end
            ]
        for position, token_id in zip(shared.local_positions, shared.local_token_ids):
            array[position] = token_id
        value = tuple(array)
        if len(self._compact_token_cache) >= 64:
            oldest = next(iter(self._compact_token_cache))
            self._compact_token_cache.pop(oldest)
            self._compact_frequency_cache.pop(oldest, None)
        self._compact_token_cache[digest] = value
        self._compact_frequency_cache[digest] = dict(Counter(value))
        return value

    def _compact_frequency(self, record, shared, reference_ids, token_id: int) -> int | None:
        digest = self._compact_cache_key(record)
        frequencies = self._compact_frequency_cache.get(digest)
        if frequencies is None:
            self._compact_token_array(record, shared, reference_ids)
            frequencies = self._compact_frequency_cache[digest]
        return frequencies.get(token_id, 0)

    def _resolve_generation(self, generation: int | None) -> int:
        if generation is None:
            return self._current_generation
        if not isinstance(generation, int) or isinstance(generation, bool):
            raise UnknownGeneration("generation must be an int")
        if not 0 <= generation < len(self._generations):
            raise UnknownGeneration(f"generation {generation} was never committed")
        return generation

    def _select(self, scope: Scope, generation: int) -> list[dict[str, Any]]:
        record = self._generations[generation]
        if scope.kind == "active":
            selected = []
            for document_id, revision_id in record["active"].items():
                candidate = self._records.get((document_id, revision_id))
                if candidate is not None and not candidate["deleted"]:
                    selected.append(candidate)
        elif scope.kind == "all_history":
            selected = [
                candidate
                for candidate in self._records.values()
                if candidate["seq"] <= record["max_seq"]
                and candidate["generation"] < len(self._generations)
                and not candidate["deleted"]
            ]
        elif scope.kind == "revision_range":
            # Only committed revisions up to the generation's high-water mark: a
            # pending or later sequence number is not visible to a query pinned
            # at this generation, even when it falls inside the interval.
            selected = [
                candidate
                for candidate in self._records.values()
                if scope.start_seq <= candidate["seq"] < scope.end_seq
                and candidate["seq"] <= record["max_seq"]
                and candidate["generation"] < len(self._generations)
                and not candidate["deleted"]
            ]
        else:  # pragma: no cover - Scope validates
            raise ValueError(f"unknown scope {scope.kind}")
        selected.sort(key=lambda item: (item["document_id"], item["seq"]))
        return selected

    def _phrase(self, phrase: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
        if not isinstance(phrase, str):
            raise TypeError("phrase must be str")
        tokens = tokenizer.tokenize_phrase(phrase)
        if not tokens:
            raise InvalidQuery("phrase contains no token under the declared tokenizer")
        if len(tokens) > self._limits.max_phrase_tokens:
            raise ResourceLimitError(
                f"phrase has {len(tokens)} tokens, limit is {self._limits.max_phrase_tokens}"
            )
        ids = tuple(self._vocab_index.get(token, -1) for token in tokens)
        return tokens, ids

    @staticmethod
    def _occurrences_from_positions(
        frame: Frame, token_ids: Sequence[int]
    ) -> list[int]:
        return Engine._occurrences_from_lists(
            [frame.positions.get(token_id) for token_id in token_ids]
        )

    @staticmethod
    def _occurrences_from_lists(lists_in: Sequence[Sequence[int] | None]) -> list[int]:
        """Phrase intersection over posting lists, shared by both frame read paths."""
        lists: list[Sequence[int]] = []
        for positions in lists_in:
            if not positions:
                return []
            lists.append(positions)
        if len(lists) == 1:
            return list(lists[0])
        pivot = min(range(len(lists)), key=lambda index: len(lists[index]))
        pivot_list = lists[pivot]
        others = [(index - pivot, lists[index]) for index in range(len(lists)) if index != pivot]
        starts: list[int] = []
        for position in pivot_list:
            for shift, other in others:
                target = position + shift
                found = bisect_left(other, target)
                if found == len(other) or other[found] != target:
                    break
            else:
                starts.append(position - pivot)
        return starts

    def _span_tuples(
        self, frame: Frame, starts: Iterable[int], phrase_length: int
    ) -> tuple[tuple[int, int], ...]:
        spans = frame.spans
        return tuple((spans[start][0], spans[start + phrase_length - 1][1]) for start in starts)

    def _count_positional(
        self, record: Mapping[str, Any], token_ids: Sequence[int]
    ) -> tuple[int, list[int]]:
        if self._frame_read != "full":
            postings = self._partial_postings(record, token_ids)
            if postings is not None:
                starts = self._occurrences_from_lists(
                    [postings.get(token_id) for token_id in token_ids]
                )
                return len(starts), starts
            # No published side-car: the full read is the safe fallback.
            self.partial_full_read_fallbacks += 1
        frame = self._frame(record)
        starts = self._occurrences_from_positions(frame, token_ids)
        return len(starts), starts

    def _publish_frame_index(self, digest: str) -> dict[str, Any] | None:
        """Build, publish atomically and record one side-car; return its entry.

        The file is written with an fsync and an atomic rename, so a reader sees
        either the old state or a complete new file.  The manifest entry is what
        makes it trusted: it names the side-car's own digest and the block size
        it was built for.  Until the manifest is published the file is an orphan
        and no reader can reach it.
        """
        source = _frame_path(self.root, digest)
        try:
            blob = source.read_bytes()
        except FileNotFoundError:
            return None
        data = build_frame_block_index(blob, block_records=self._frame_block_records)
        path = _frame_index_path(self.root, digest)
        # The cached object was verified against the file this write replaces.
        self._forget_frame_index(digest)
        write_frame_index(path, data)
        entry = {
            "format": FRAME_INDEX_FORMAT,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "block_records": self._frame_block_records,
        }
        self._frame_indexes[digest] = entry
        return entry

    def publish_sidecars(self, block_records: int | None = None) -> dict[str, int]:
        """Publish a side-car for every frame this store already holds.

        A store built without the flag has none, and a flagged reader of it falls
        back to the full read for every query.  This method makes the benefit
        reachable without rewriting the store: it builds one side-car per frame
        digest the manifest can name, writes each with an atomic rename, records
        the entries and publishes the manifest once.  Frames, sources and
        generations are not changed.

        ``block_records`` selects the block size of the side-car; the default is
        the engine's own ``frame_block_records``.  Side-cars of another block size
        are replaced, because a frame has one entry and one file.
        """
        self._require_writable()
        if block_records is None:
            block_records = self._frame_block_records
        if (
            not isinstance(block_records, int)
            or isinstance(block_records, bool)
            or not MIN_BLOCK_RECORDS <= block_records <= MAX_BLOCK_RECORDS
        ):
            raise ValueError("block_records is out of range")
        previous_records = self._frame_block_records
        previous_indexes = dict(self._frame_indexes)
        self._frame_block_records = block_records
        try:
            self._frame_indexes = {
                digest: entry
                for digest, entry in self._frame_indexes.items()
                if entry["block_records"] == block_records
            }
            digests = sorted(
                {
                    record["frame_sha256"]
                    for record in self._records.values()
                    if record["frame_sha256"] is not None
                }
            )
            published = 0
            for digest in digests:
                if digest in self._frame_indexes and _frame_index_path(
                    self.root, digest
                ).exists():
                    continue
                if self._publish_frame_index(digest) is not None:
                    published += 1
            self._write_manifest()
        except Exception:
            self._frame_indexes = previous_indexes
            self._frame_block_records = previous_records
            raise
        self._frame_block_records = previous_records
        if block_records != previous_records:
            # Every cached index was verified against the previous manifest and
            # the file it named.  The manifest now names side-cars of another
            # block size, so nothing in either cache is bound to it any more.
            self._clear_frame_index_cache()
            self._clear_partial_cache()
        pruned = self.prune_sidecars()
        return {
            "frames": len(digests),
            "published": published,
            "bytes": sum(entry["bytes"] for entry in self._frame_indexes.values()),
            "pruned": pruned,
        }

    def prune_sidecars(self) -> int:
        """Delete side-car files that no manifest entry names; return the count.

        A commit writes side-cars before the manifest that names them, so a commit
        that fails leaves files behind.  A crash can also leave a temporary file
        from the atomic write.  This is what removes them: it walks the
        ``frame_index`` tree and deletes every file that is not
        ``<hex>/<hex>.pbi`` for a digest the current manifest names.  It never
        removes a file the manifest names.
        """
        self._require_writable()
        directory = self.root / FRAME_INDEX
        if not directory.exists():
            return 0
        wanted = {
            Path(digest[:2]) / f"{digest}.pbi" for digest in self._frame_indexes
        }
        removed = 0
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            if path.relative_to(directory) in wanted:
                continue
            path.unlink()
            removed += 1
        for shard in sorted(directory.iterdir()):
            if shard.is_dir() and not any(shard.iterdir()):
                shard.rmdir()
        return removed

    def _frame_index(self, record: Mapping[str, Any]) -> FrameBlockIndex | None:
        """The published block index of one frame, or ``None`` if there is none.

        The side-car is used only when the committed manifest names it, its
        recorded digest matches the file on disk, and it was built for this
        engine's block size.  Anything else means "absent", and the caller falls
        back to the full read.  That includes a file the manifest names but that
        cannot be read (permissions, a directory) or does not parse as an index,
        so a bad side-car or a hand-edited manifest entry costs speed, not an
        error.
        """
        digest = record["frame_sha256"]
        if digest is None:
            return None
        cached = self._frame_index_cache.get(digest)
        if cached is not None:
            return cached
        entry = self._frame_indexes.get(digest)
        if entry is None or entry["block_records"] != self._frame_block_records:
            return None
        path = _frame_index_path(self.root, digest)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError:
            # Unreadable for any other reason (permissions, a directory where
            # the file should be): absent, so the full read answers.
            return None
        if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            return None
        try:
            index = FrameBlockIndex(path, frame_digest=digest)
        except (CorruptionError, OSError):
            # The manifest named this file and its digest and length match, but
            # the content is not a valid index.  A side-car is trusted only when
            # it parses; anything else takes the full read.
            return None
        self._remember_index(digest, index)
        return index

    def _evict_oldest_postings(self) -> None:
        oldest = next(iter(self._partial_cache))
        self._partial_cache_bytes -= self._partial_cache_sizes.pop(oldest, 0)
        self._partial_cache.pop(oldest, None)
        self.partial_cache_evictions += 1

    def _evict_oldest_index(self) -> None:
        oldest = next(iter(self._frame_index_cache))
        self._frame_index_bytes -= self._frame_index_cache.pop(oldest).memory_bytes
        self.partial_cache_evictions += 1

    def _remember_index(self, digest: str, index: FrameBlockIndex) -> None:
        """Cache a parsed index without ever exceeding the byte budget."""
        budget = self._frame_read_memory_bytes
        while self._partial_cache and self.partial_memory_used + index.memory_bytes > budget:
            self._evict_oldest_postings()
        while self._frame_index_cache and (
            len(self._frame_index_cache) >= 64
            or self.partial_memory_used + index.memory_bytes > budget
        ):
            self._evict_oldest_index()
        if self.partial_memory_used + index.memory_bytes <= budget:
            self._frame_index_cache[digest] = index
            self._frame_index_bytes += index.memory_bytes

    @staticmethod
    def _postings_bytes(value: tuple[int, ...]) -> int:
        """Resident bytes of one decoded posting list, conservatively counted."""
        return 56 + 8 * len(value) + 28 * len(value)

    def _clear_partial_cache(self) -> None:
        self._partial_cache.clear()
        self._partial_cache_sizes.clear()
        self._partial_cache_bytes = 0

    def _clear_frame_index_cache(self) -> None:
        self._frame_index_cache.clear()
        self._frame_index_bytes = 0

    def _forget_frame_index(self, digest: str) -> None:
        """Drop a cached index whose published file is about to be replaced."""
        index = self._frame_index_cache.pop(digest, None)
        if index is not None:
            self._frame_index_bytes -= index.memory_bytes

    def _remember_postings(self, key: tuple[str, int], value: tuple[int, ...]) -> None:
        size = self._postings_bytes(value)
        budget = self._frame_read_memory_bytes
        while self._partial_cache and (
            len(self._partial_cache) >= self._partial_cache_entries
            or self.partial_memory_used + size > budget
        ):
            self._evict_oldest_postings()
        if self.partial_memory_used + size <= budget:
            self._partial_cache[key] = value
            self._partial_cache_sizes[key] = size
            self._partial_cache_bytes += size

    @property
    def partial_memory_used(self) -> int:
        """Bytes the flag currently holds: parsed indexes plus decoded postings."""
        return self._partial_cache_bytes + self._frame_index_bytes

    @property
    def partial_memory_budget(self) -> int:
        """The byte budget ``frame_read_memory_bytes`` set for that memory."""
        return self._frame_read_memory_bytes

    def _partial_postings(
        self, record: Mapping[str, Any], token_ids: Sequence[int]
    ) -> dict[int, tuple[int, ...]] | None:
        """Fetch only the posting records named by ``token_ids``.

        Decoded lists are cached per ``(frame, token id)`` so a repeated query
        is a dictionary lookup and does not touch the frame.  This is what keeps
        the flag from regressing a warm workload, where the default path pays
        nothing at all.
        """
        digest = record["frame_sha256"]
        if digest is None:
            raise UnsupportedOperation(
                "compact shared revision has no full positional frame"
            )
        wanted = [int(token_id) for token_id in token_ids]
        found: dict[int, tuple[int, ...]] = {}
        missing: list[int] = []
        for token_id in wanted:
            key = (digest, token_id)
            cached = self._partial_cache.get(key)
            if cached is not None:
                found[token_id] = cached
            elif token_id not in missing:
                missing.append(token_id)
        if not missing:
            self.last_frame_read_ranges = []
            self.last_frame_index_bytes = 0
            return found
        index = self._frame_index(record)
        if index is None:
            self.last_frame_read_ranges = []
            self.last_frame_index_bytes = 0
            return None
        try:
            fetched = index.read_tokens(
                _frame_path(self.root, digest), missing, vocab_size=len(self._vocab_list)
            )
        except FrameIndexStale:
            # Another connection republished this frame's side-car at a different
            # block size after this process parsed it.  The cached header no
            # longer describes the file it would read, so drop it and answer from
            # the full read: a republish must cost speed, never an answer.
            self._forget_frame_index(digest)
            self.last_frame_read_ranges = []
            self.last_frame_index_bytes = 0
            return None
        self.last_frame_read_ranges = list(index.last_end_ranges)
        self.last_frame_index_bytes = index.last_index_bytes
        for token_id in missing:
            value = fetched.get(token_id, ())
            self._remember_postings((digest, token_id), value)
            found[token_id] = value
        return {token_id: found[token_id] for token_id in wanted}

    def _reference_occurrences(
        self,
        document_id: str,
        token_ids: Sequence[int],
        cache: dict[tuple[str, tuple[int, ...]], list[int]],
    ) -> list[int]:
        key = (document_id, tuple(token_ids))
        if key in cache:
            return cache[key]
        if self._reference_cache_enabled:
            cached = self._reference_occurrence_cache.get(key)
            if cached is not None:
                self._reference_cache_hits += 1
                self._reference_occurrence_cache[key] = self._reference_occurrence_cache.pop(key)
                cache[key] = cached[0]
                return cached[0]
            self._reference_cache_misses += 1
        state = self._documents.get(document_id)
        if state is None or state["reference"] is None:
            cache[key] = []
            return []
        reference = self._records[(document_id, state["reference"])]
        if reference["deleted"]:
            cache[key] = []
            return []
        frame = self._frame(reference)
        starts = self._occurrences_from_positions(frame, token_ids)
        cache[key] = starts
        if self._reference_cache_enabled and starts:
            estimate = 96 + 8 * len(starts) + 8 * len(token_ids)
            if estimate <= self._reference_cache_limit_bytes:
                while (
                    self._reference_occurrence_cache
                    and (
                        len(self._reference_occurrence_cache) >= self._reference_cache_entries
                        or self._reference_occurrence_bytes + estimate
                        > self._reference_cache_limit_bytes
                    )
                ):
                    oldest = next(iter(self._reference_occurrence_cache))
                    _, (_, old_estimate) = self._reference_occurrence_cache.pop(oldest)
                    self._reference_occurrence_bytes -= old_estimate
                    self._reference_cache_evictions += 1
                self._reference_occurrence_cache[key] = (starts, estimate)
                self._reference_occurrence_bytes += estimate
        return starts

    def _count_revision(
        self,
        record: Mapping[str, Any],
        token_ids: Sequence[int],
        strategy: str,
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]],
    ) -> int:
        if strategy not in ("positional", "shared"):
            raise ValueError(f"unknown count strategy {strategy!r}")
        self._verify_revision_binding(record)
        if strategy == "positional" and record["frame_sha256"] is not None:
            return self._count_positional(record, token_ids)[0]
        if not self._shared_mode:
            raise UnsupportedOperation("this store has no shared index")
        document_id = record["document_id"]
        state = self._documents[document_id]
        if state["reference"] == record["revision_id"]:
            return self._count_positional(record, token_ids)[0]
        if record["shared_sha256"] is None:
            raise UnsupportedOperation("revision has no shared index")
        shared = self._shared(record)
        reference = self._records[(document_id, state["reference"])]
        reference_ids = self._token_array(reference)
        if len(token_ids) == 1:
            frequency = self._compact_frequency(
                record, shared, reference_ids, token_ids[0]
            )
            if frequency is not None:
                return frequency
        occurrences = self._reference_occurrences(document_id, token_ids, reference_cache)
        anchor_offset, anchor_occurrences, local_postings = self._anchor_context(
            record, shared, token_ids, reference_cache
        )
        prepared = self._prepared_endpoints(record["shared_sha256"], shared, len(token_ids))
        return shared.count_anchor(
            token_ids,
            occurrences,
            reference_ids,
            anchor_offset,
            anchor_occurrences,
            local_postings,
            prepared=prepared,
            revision_token_ids=self._compact_token_array(record, shared, reference_ids),
        )

    def _prepared_endpoints(self, shared_digest: str, shared: SharedIndex, phrase_length: int):
        """Reuse endpoint rows across queries of the same phrase length."""
        key = (shared_digest, phrase_length)
        cached = self._endpoint_prepared_cache.get(key)
        if cached is not None:
            return cached
        row = shared.alignment.endpoints_for(phrase_length)
        prepared = get_kernel("hybrid").prepare(row)
        if len(self._endpoint_prepared_cache) >= 512:
            self._endpoint_prepared_cache.pop(next(iter(self._endpoint_prepared_cache)))
        self._endpoint_prepared_cache[key] = prepared
        return prepared

    def count_phrase(
        self,
        phrase: str,
        scope: Scope,
        *,
        strategy: str = "positional",
        receipt: bool = False,
    ) -> CountResult:
        """Exact occurrence count over an explicit scope.

        ``entries`` contains only revisions with a positive count; the sum is
        ``total_count``.  ``strategy='shared'`` requires a shared-index store and
        answers exactly the same numbers (verified differentially in tests).
        """
        self._require_open()
        if not isinstance(scope, Scope):
            raise TypeError("scope must be a cdg.model.Scope")
        generation = self._resolve_generation(scope.generation)
        tokens, token_ids = self._phrase(phrase)
        cache_key = None
        if self._query_cache_enabled and not receipt:
            cache_key = (
                generation,
                scope.kind,
                scope.start_seq,
                scope.end_seq,
                strategy,
                tokens,
            )
            cached = self._query_cache.get(cache_key)
            if cached is not None:
                self._query_cache_hits += 1
                # Refresh insertion order (bounded LRU, not an unbounded map).
                self._query_cache[cache_key] = self._query_cache.pop(cache_key)
                return cached[0]
            self._query_cache_misses += 1
        selected = self._select(scope, generation)
        entries: list[CountEntry] = []
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]] = {}
        missing = any(token_id < 0 for token_id in token_ids)
        if not missing:
            for record in selected:
                count = self._count_revision(record, token_ids, strategy, reference_cache)
                if count:
                    entries.append(
                        CountEntry(
                            document_id=record["document_id"],
                            revision_id=record["revision_id"],
                            count=count,
                        )
                    )
        total = sum(entry.count for entry in entries)
        receipt_id = None
        if receipt:
            receipt_id = self._issue_receipt(
                phrase=phrase,
                tokens=tokens,
                token_ids=token_ids,
                scope=scope,
                generation=generation,
                entries=entries,
                selected=selected,
            )
        result = CountResult(
            phrase=phrase,
            scope=scope.resolved(generation),
            generation=generation,
            total_count=total,
            entries=tuple(entries),
            receipt_id=receipt_id,
        )
        if cache_key is not None:
            self._cache_count(cache_key, result)
        return result

    def _cache_count(self, key: tuple, result: CountResult) -> None:
        estimate = 192 + len(result.phrase)
        estimate += sum(
            64 + len(entry.document_id) + len(entry.revision_id) for entry in result.entries
        )
        if self._query_cache_entries <= 0 or estimate > self._query_cache_limit_bytes:
            return
        while (
            self._query_cache
            and (
                len(self._query_cache) >= self._query_cache_entries
                or self._query_cache_bytes + estimate > self._query_cache_limit_bytes
            )
        ):
            oldest = next(iter(self._query_cache))
            _, (_, old_estimate) = self._query_cache.pop(oldest)
            self._query_cache_bytes -= old_estimate
            self._query_cache_evictions += 1
        self._query_cache[key] = (result, estimate)
        self._query_cache_bytes += estimate

    def reference_cache_stats(self) -> dict[str, int]:
        return {
            "enabled": int(self._reference_cache_enabled),
            "entries": len(self._reference_occurrence_cache),
            "bytes": self._reference_occurrence_bytes,
            "max_entries": self._reference_cache_entries,
            "max_bytes": self._reference_cache_limit_bytes,
            "hits": self._reference_cache_hits,
            "misses": self._reference_cache_misses,
            "evictions": self._reference_cache_evictions,
        }

    def cache_stats(self) -> dict[str, int]:
        return {
            "enabled": int(self._query_cache_enabled),
            "entries": len(self._query_cache),
            "bytes": self._query_cache_bytes,
            "max_entries": self._query_cache_entries,
            "max_bytes": self._query_cache_limit_bytes,
            "hits": self._query_cache_hits,
            "misses": self._query_cache_misses,
            "evictions": self._query_cache_evictions,
        }

    def clear_cache(self) -> None:
        self._query_cache.clear()
        self._query_cache_bytes = 0

    def find_matches(self, phrase: str, scope: Scope) -> tuple[Match, ...]:
        """Exact matches with source-byte spans (positional index only)."""
        self._require_open()
        if not isinstance(scope, Scope):
            raise TypeError("scope must be a cdg.model.Scope")
        generation = self._resolve_generation(scope.generation)
        tokens, token_ids = self._phrase(phrase)
        matches: list[Match] = []
        total_spans = 0
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]] = {}
        if all(token_id >= 0 for token_id in token_ids):
            for record in self._select(scope, generation):
                self._verify_revision_binding(record)
                if record["frame_sha256"] is None:
                    starts, shared, _reference_ids = self._compact_match_starts(
                        record, token_ids, reference_cache
                    )
                    spans = self._compact_spans(record, shared, starts, len(tokens))
                else:
                    frame = self._frame(record)
                    starts = tuple(self._occurrences_from_positions(frame, token_ids))
                    spans = self._span_tuples(frame, starts, len(tokens))
                if not starts:
                    continue
                total_spans += len(starts)
                if total_spans > self._limits.max_spans:
                    raise ResourceLimitError(
                        f"result would exceed max_spans={self._limits.max_spans}"
                    )
                matches.append(
                    Match(
                        document_id=record["document_id"],
                        revision_id=record["revision_id"],
                        count=len(starts),
                        byte_spans=spans,
                        source_sha256=record["source_sha256"],
                    )
                )
        return tuple(matches)

    def open_generation(self, generation_id: int) -> GenerationView:
        self._require_open()
        return GenerationView(self, self._resolve_generation(generation_id))

    @property
    def current_generation(self) -> int:
        return self._current_generation

    def generations(self) -> tuple[int, ...]:
        return tuple(range(len(self._generations)))

    def revision(self, document_id: str, revision_id: str) -> RevisionRef:
        try:
            record = self._records[(document_id, revision_id)]
        except KeyError as exc:
            raise KeyError(f"unknown revision {document_id}/{revision_id}") from exc
        return self._ref(record)

    def document_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._documents))

    def reference_revision(self, document_id: str) -> str | None:
        state = self._documents.get(document_id)
        return None if state is None else state["reference"]

    def ranked_search(self, *args: Any, **kwargs: Any) -> None:
        raise UnsupportedOperation(
            "ranked retrieval is not implemented; exact counts and matches only"
        )

    # ------------------------------------------------------------- receipts

    def _issue_receipt(
        self,
        *,
        phrase: str,
        tokens: Sequence[str],
        token_ids: Sequence[int],
        scope: Scope,
        generation: int,
        entries: Sequence[CountEntry],
        selected: Sequence[Mapping[str, Any]],
    ) -> str:
        self._require_writable()
        by_key = {(record["document_id"], record["revision_id"]): record for record in selected}
        results = []
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]] = {}
        for entry in entries:
            record = by_key[(entry.document_id, entry.revision_id)]
            if record["frame_sha256"] is None:
                starts, shared, _reference_ids = self._compact_match_starts(
                    record, token_ids, reference_cache
                )
                spans = self._compact_spans(record, shared, starts, len(tokens))
            else:
                frame = self._frame(record)
                starts = tuple(self._occurrences_from_positions(frame, token_ids))
                spans = self._span_tuples(frame, starts, len(tokens))
            if len(starts) != entry.count:
                raise CorruptionError("count disagrees with span enumeration")
            results.append(
                {
                    "document_id": entry.document_id,
                    "revision_id": entry.revision_id,
                    "count": entry.count,
                    "byte_spans_sha256": digest_spans(spans),
                    "source_sha256": record["source_sha256"],
                    "frame_sha256": record["frame_sha256"],
                }
            )
        body = {
            "schema": SCHEMA,
            "engine": ENGINE_ID,
            "generation": generation,
            "generation_digest": self._generations[generation]["digest"],
            "scope": scope.resolved(generation),
            "phrase": phrase,
            "phrase_tokens": list(tokens),
            "tokenizer": tokenizer.fingerprint(),
            # Bind the selected generation's vocabulary commitment, not the
            # engine's current (mutable) vocabulary.  A receipt for a historical
            # generation must carry the digest that generation was published
            # with, which is what verify_receipt compares against.
            "vocab_sha256": self._generations[generation]["vocab_sha256"],
            "results": results,
            "total_count": sum(entry.count for entry in entries),
            "issued_ns": self._clock(),
        }
        receipt = build_receipt(body, self._receipt_log.last_id)
        self._receipt_log.append(receipt)
        return receipt["receipt_id"]

    def _resolve_receipt(self, receipt: Receipt | Mapping[str, Any] | str) -> dict[str, Any]:
        if isinstance(receipt, str):
            return self._receipt_log.get(receipt)
        if isinstance(receipt, Receipt):
            candidate = receipt.to_json()
        elif isinstance(receipt, Mapping):
            candidate = dict(receipt)
        else:
            raise TypeError("receipt must be a Receipt, mapping or receipt id")
        validate_structure(candidate)
        stored = self._receipt_log.get(candidate["receipt_id"])
        if canonical_bytes(stored) != canonical_bytes(candidate):
            raise ReceiptVerificationError("receipt differs from the one this engine issued")
        return stored

    def verify_receipt(self, receipt: Receipt | Mapping[str, Any] | str) -> dict[str, Any]:
        """Recompute a receipt's counts and evidence from persisted state."""
        self._require_open()
        stored = self._resolve_receipt(receipt)
        body = stored["body"]
        generation = body["generation"]
        if generation >= len(self._generations):
            raise StaleEvidenceError(f"generation {generation} is not in the manifest")
        generation_record = self._generations[generation]
        if generation_record["digest"] != body["generation_digest"]:
            raise StaleEvidenceError("generation digest no longer matches")
        if body["tokenizer"] != tokenizer.fingerprint():
            raise SchemaError("receipt was issued under a different tokenizer")
        if body["vocab_sha256"] != generation_record["vocab_sha256"]:
            raise StaleEvidenceError("receipt vocabulary digest disagrees with its generation")
        count = generation_record["vocab_count"]
        if count > len(self._vocab_list):
            raise StaleEvidenceError("vocabulary prefix is shorter than the receipt requires")
        if hashlib.sha256(encode_vocab(self._vocab_list[:count])).hexdigest() != body[
            "vocab_sha256"
        ]:
            raise StaleEvidenceError("vocabulary prefix changed since the receipt was issued")
        tokens = tokenizer.tokenize_phrase(body["phrase"])
        if list(tokens) != body["phrase_tokens"]:
            raise ReceiptVerificationError("phrase tokens do not re-tokenize identically")
        # A receipt is a statement about one pinned scope.  It is not enough to
        # recompute the entries the caller chose: the expected result set must be
        # derived from the generation and scope, and the receipt must match it
        # exactly (no omissions, duplicates or out-of-scope revisions).
        scope_info = body["scope"]
        if scope_info["kind"] == "revision_range":
            scope = Scope(
                "revision_range",
                start_seq=scope_info["start_seq"],
                end_seq=scope_info["end_seq"],
            )
        else:
            if scope_info.get("generation") != generation:
                raise ReceiptVerificationError("receipt scope generation disagrees with its body")
            scope = Scope(scope_info["kind"], generation=generation)
        token_ids = tuple(self._vocab_index.get(token, -1) for token in tokens)
        expected: dict[tuple[str, str], int] = {}
        reference_cache: dict[tuple[str, tuple[int, ...]], list[int]] = {}
        if all(token_id >= 0 for token_id in token_ids):
            for record in self._select(scope, generation):
                strategy = "shared" if record["frame_sha256"] is None else "positional"
                candidate_count = self._count_revision(
                    record, token_ids, strategy, reference_cache
                )
                if candidate_count:
                    expected[(record["document_id"], record["revision_id"])] = candidate_count
        seen: set[tuple[str, str]] = set()
        total = 0
        for entry in body["results"]:
            key = (entry["document_id"], entry["revision_id"])
            if key in seen:
                raise ReceiptVerificationError(f"duplicate result for {key}")
            seen.add(key)
            if key not in expected:
                raise ReceiptVerificationError(
                    f"receipt names a revision outside its pinned scope: {key}"
                )
            record = self._records.get(key)
            if record is None:
                raise StaleEvidenceError(f"revision {key} is gone")
            if record["deleted"]:
                raise ReceiptVerificationError("receipt names a tombstone revision")
            if record["source_sha256"] != entry["source_sha256"]:
                raise StaleEvidenceError("source digest changed")
            if record["frame_sha256"] != entry["frame_sha256"]:
                raise StaleEvidenceError("frame digest changed")
            if entry["count"] != expected[key]:
                raise ReceiptVerificationError(
                    f"count mismatch for {key}: receipt says {entry['count']}, scope says {expected[key]}"
                )
            if record["frame_sha256"] is None:
                starts, shared, _reference_ids = self._compact_match_starts(
                    record, token_ids, reference_cache
                )
                spans = self._compact_spans(record, shared, starts, len(tokens))
            else:
                frame = self._frame(record)
                starts = tuple(self._occurrences_from_positions(frame, token_ids))
                spans = self._span_tuples(frame, starts, len(tokens))
            if len(starts) != entry["count"]:
                raise ReceiptVerificationError(
                    f"count mismatch for {key}: receipt says {entry['count']}, index says {len(starts)}"
                )
            if digest_spans(spans) != entry["byte_spans_sha256"]:
                raise ReceiptVerificationError(f"span digest mismatch for {key}")
            self._sources.get(entry["source_sha256"])
            total += entry["count"]
        if seen != set(expected):
            missing = sorted(set(expected) - seen)
            raise ReceiptVerificationError(
                f"receipt omits revisions that its pinned scope selects: {missing}"
            )
        if total != body["total_count"]:
            raise ReceiptVerificationError("receipt total does not recompute")
        return {
            "receipt_id": stored["receipt_id"],
            "generation": generation,
            "results": len(body["results"]),
            "occurrences": total,
            "verified": True,
        }

    def read_evidence(
        self, receipt: Receipt | Mapping[str, Any] | str
    ) -> dict[tuple[str, str], bytes]:
        """Return exact source bytes for every revision named by a receipt."""
        self.verify_receipt(receipt)
        stored = self._resolve_receipt(receipt)
        evidence: dict[tuple[str, str], bytes] = {}
        for entry in stored["body"]["results"]:
            key = (entry["document_id"], entry["revision_id"])
            evidence[key] = self._sources.get(entry["source_sha256"])
        return evidence

    def verify_all_receipts(self) -> int:
        self._require_open()
        count = self._receipt_log.verify_chain()
        for receipt in self._receipt_log.all():
            self.verify_receipt(receipt)
        return count

    # ------------------------------------------------------------- source access

    def _require_committed_source(self, source_sha256: str) -> None:
        self._require_open()
        if not isinstance(source_sha256, str) or source_sha256 not in self._committed_sources:
            raise CorruptionError("source is not referenced by a committed revision")

    def source_bytes(self, source_sha256: str) -> bytes:
        """Return the exact source payload, verifying its whole-source digest."""
        self._require_committed_source(source_sha256)
        return self._sources.get(source_sha256)

    def source_span(self, source_sha256: str, start: int, end: int) -> bytes:
        """Reconstruct a byte span.

        For compressed stores this verifies only the frames covering the span;
        it does not prove the whole-source digest.  Use :meth:`source_bytes`
        when whole-source authentication is required.
        """
        self._require_committed_source(source_sha256)
        if not isinstance(start, int) or not isinstance(end, int):
            raise TypeError("span bounds must be ints")
        return self._sources.get_span(source_sha256, start, end)

    def source_read_stats(self) -> dict[str, int]:
        self._require_open()
        return {
            "last_bytes_read": int(getattr(self._sources, "last_bytes_read", 0)),
            "last_bytes_decompressed": int(
                getattr(self._sources, "last_bytes_decompressed", 0)
            ),
            "last_frames_read": int(getattr(self._sources, "last_frames_read", 0)),
            "total_bytes_read": int(getattr(self._sources, "total_bytes_read", 0)),
            "total_bytes_decompressed": int(
                getattr(self._sources, "total_bytes_decompressed", 0)
            ),
            "total_frames_read": int(getattr(self._sources, "total_frames_read", 0)),
        }

    def reset_source_read_stats(self) -> None:
        self._require_open()
        self._sources.reset_read_stats()

    # ------------------------------------------------------------- stats

    def _directory_bytes(self, path: Path) -> int:
        if not path.exists():
            return 0
        return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())

    def storage_stats(self) -> StorageStats:
        self._require_open()
        frames_bytes = self._directory_bytes(self.root / FRAMES)
        shared_bytes = self._directory_bytes(self.root / SHARED)
        referenced_frames = {
            record["frame_sha256"] for record in self._records.values() if record["frame_sha256"]
        }
        referenced_shared = {
            record["shared_sha256"] for record in self._records.values() if record["shared_sha256"]
        }
        live_frame_bytes = sum(
            _frame_path(self.root, digest).stat().st_size
            for digest in referenced_frames
            if _frame_path(self.root, digest).exists()
        )
        live_shared_bytes = sum(
            _shared_path(self.root, digest).stat().st_size
            for digest in referenced_shared
            if _shared_path(self.root, digest).exists()
        )
        source_stats = self._sources.stats()
        manifest_bytes = (self.root / MANIFEST).stat().st_size
        snapshot_bytes = self._directory_bytes(self.root / VOCAB_DIR)
        legacy_vocab = self.root / VOCAB
        legacy_vocab_bytes = legacy_vocab.stat().st_size if legacy_vocab.exists() else 0
        vocabulary_bytes = snapshot_bytes + legacy_vocab_bytes
        live_vocab_digest = self._generations[self._current_generation]["vocab_sha256"]
        live_snapshot = self._vocab_snapshot_path(live_vocab_digest)
        vocab_live_bytes = (
            live_snapshot.stat().st_size if live_snapshot.exists() else legacy_vocab_bytes
        )
        lock_bytes = (self.root / LOCK).stat().st_size if (self.root / LOCK).exists() else 0
        components = {
            "manifest": manifest_bytes,
            "vocabulary": vocab_live_bytes,
            "vocab_snapshots": vocabulary_bytes,
            "sources_pack": self._sources.bytes,
            "source_frames": int(source_stats.get("pack_bytes", 0)),
            "source_index": int(source_stats.get("index_bytes", 0)),
            "source_payload": int(source_stats.get("payload_bytes", 0)),
            "source_compressed_payload": int(source_stats.get("compressed_payload_bytes", 0)),
            "source_frame_count": int(source_stats.get("frame_count", 0)),
            "frames": frames_bytes,
            "shared": shared_bytes,
            "receipts_log": self._receipt_log.bytes,
            "lock": lock_bytes,
            "orphan_frames": frames_bytes - live_frame_bytes,
            "orphan_shared": shared_bytes - live_shared_bytes,
        }
        serialized = vocab_live_bytes + live_frame_bytes + live_shared_bytes
        durable = manifest_bytes + vocabulary_bytes + self._sources.bytes + frames_bytes
        durable += shared_bytes + self._receipt_log.bytes + lock_bytes
        live = [record for record in self._records.values() if not record["deleted"]]
        active_tokens = sum(
            self._records[(document_id, revision_id)]["n_tokens"]
            for document_id, revision_id in self._generations[self._current_generation][
                "active"
            ].items()
            if not self._records[(document_id, revision_id)]["deleted"]
        )
        return StorageStats(
            components=components,
            serialized_index_bytes=serialized,
            durable_bytes=durable,
            resident_bytes=self._resident_estimate(),
            revisions=len(self._records),
            live_revisions=len(live),
            generations=len(self._generations),
            tokens_live=active_tokens,
            distinct_tokens=len(self._vocab_list),
        )

    def _resident_estimate(self) -> int:
        total = sys.getsizeof(self._records) + sys.getsizeof(self._documents)
        total += sys.getsizeof(self._vocab_list) + sys.getsizeof(self._vocab_index)
        for token in self._vocab_list:
            total += sys.getsizeof(token)
        for frame in self._frame_cache.values():
            total += sys.getsizeof(frame)
            total += sys.getsizeof(frame.spans)
            total += sys.getsizeof(frame.positions)
            for values in frame.positions.values():
                total += sys.getsizeof(values)
        for array in self._token_array_cache.values():
            total += sys.getsizeof(array)
        for array in self._compact_token_cache.values():
            total += sys.getsizeof(array)
        for frequencies in self._compact_frequency_cache.values():
            total += sys.getsizeof(frequencies)
        for starts, estimate in self._reference_occurrence_cache.values():
            total += estimate
        return total

    # ------------------------------------------------------------- lifecycle

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._frame_cache.clear()
        self._clear_frame_index_cache()
        self._clear_partial_cache()
        self._shared_cache.clear()
        self._shared_postings_cache.clear()
        self._local_span_cache.clear()
        self._token_array_cache.clear()
        self._binding_verified.clear()
        self._source_token_cache.clear()
        self._compact_token_cache.clear()
        self._compact_frequency_cache.clear()
        self._endpoint_prepared_cache.clear()
        self._reference_frequency_cache.clear()
        self._reference_occurrence_cache.clear()
        self._reference_occurrence_bytes = 0
        self.clear_cache()
        if self._lock_handle is not None:
            try:
                self._lock_handle.close()
            finally:
                self._lock_handle = None

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
