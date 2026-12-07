#!/usr/bin/env python3
"""Phase 0.1 candidate evidence sets and admissible physical storage layouts.

This module enumerates the two decision spaces the joint oracle compares:

* the **evidence sets** a workload can acquire (one atomic unit per annotated
  paragraph/source span, each covering a set of evidence facets), and
* the **physical layouts** that map those source bytes onto independently
  decompressible compressed frames.

Layouts are built from exact source bytes and compressed with
``zstandard`` level 3 (checksum on), matching
``cdg.compressed_store.FrameSourceStore``.  Storage bytes are computed with the
same pack/index record formulas that store writes, so a layout's ``S`` is a
physical byte count and not a modelled estimate; tests materialise the
store-backed modes and compare byte-for-byte.

Gold separation
---------------
``Candidate.facets`` is the annotated (gold) facet association.  It is oracle
material.  Deployable code only ever sees ``DeployableObservation``, which
carries predicted facets and predicted required sets and has no field capable
of holding the gold map.  ``test_oracle.py`` enforces this.

Boundaries
----------
Frames are real compressed bytes; read cost is compressed payload bytes, which
is exactly what the store reports for a frame read.  Nothing here measures
wall-clock latency, decoded-byte amplification or device I/O.

Two different storage limits are involved, and they are not the same limit.
The shipped ``FrameSourceStore`` **can** deduplicate identical whole frames
across documents (content addressing already does that).  It **cannot** express
an arbitrary subrange of a grouped frame: its index record stores each chunk's
own raw length and the loader requires that length to equal the frame's length,
so a document that occupies bytes 100-300 of a frame shared with another
document has nowhere to record the frame-relative start.  ``Layout.store_expressible``
records which modes round-trip through the shipped format.

Hypothetical (grouped/shared) layouts therefore carry their own experimental
serialisation, ``serialize_linked_layout``: a pack plus per-source segment
records that include the frame-relative offset.  Its **actual serialised bytes**
are what those layouts are charged (``storage_bytes``); expressible layouts keep
the real store formula.  Both values are retained on every layout
(``storage_store_bytes``, ``storage_serialized_bytes``) so the two accounting
bases can never be confused.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import zstandard as _zstd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:  # pragma: no cover - import-time path setup
    sys.path.insert(0, str(ROOT))

from cdg.compressed_store import content_defined_chunks  # noqa: E402
from cdg.postings import read_uvarint, uvarint_bytes  # noqa: E402

ZSTD_LEVEL = 3
PACK_MAGIC = b"CDGSF1\n"
INDEX_MAGIC = b"CDGSI1\n"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def uvarint_len(value: int) -> int:
    if value < 0:
        raise ValueError("uvarint payload must be non-negative")
    return len(uvarint_bytes(value))


# --------------------------------------------------------------------------- #
# Instance model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Document:
    document_id: str
    text: bytes


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    document_id: str
    start: int
    end: int
    facets: frozenset[int]  # GOLD association: oracle-side only
    role: str = "paragraph"

    @property
    def byte_cost(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class Query:
    query_id: str
    required: frozenset[int]  # GOLD requirement: oracle-side only


@dataclass(frozen=True)
class Instance:
    instance_id: str
    family: str
    documents: tuple[Document, ...]
    candidates: tuple[Candidate, ...]
    queries: tuple[Query, ...]
    parameters: dict = field(default_factory=dict)

    def candidate(self, candidate_id: str) -> Candidate:
        for item in self.candidates:
            if item.candidate_id == candidate_id:
                return item
        raise KeyError(candidate_id)

    def document(self, document_id: str) -> Document:
        for item in self.documents:
            if item.document_id == document_id:
                return item
        raise KeyError(document_id)

    def document_paragraphs(self, document_id: str) -> tuple[Candidate, ...]:
        rows = [c for c in self.candidates if c.document_id == document_id]
        return tuple(sorted(rows, key=lambda c: (c.start, c.end)))

    @property
    def facets(self) -> frozenset[int]:
        out: set[int] = set()
        for candidate in self.candidates:
            out.update(candidate.facets)
        return frozenset(out)


# --------------------------------------------------------------------------- #
# Frames and layouts
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Frame:
    frame_id: int
    digest: str
    raw: bytes
    compressed: bytes
    document_ids: tuple[str, ...]

    @property
    def read_cost(self) -> int:
        return len(self.compressed)


@dataclass(frozen=True)
class Segment:
    """A contiguous document byte range that lives inside one frame."""

    frame_id: int
    frame_start: int
    document_start: int
    document_end: int

    @property
    def length(self) -> int:
        return self.document_end - self.document_start


@dataclass(frozen=True)
class Layout:
    name: str
    family: str
    mode: str  # whole | fixed | cdc | group | shared
    detail: dict
    frames: tuple[Frame, ...]
    segments: tuple[tuple[Segment, ...], ...]  # aligned with instance.documents
    candidate_frames: dict[str, tuple[int, ...]]
    storage_bytes: int
    storage_store_bytes: int
    storage_serialized_bytes: int
    update_bytes: float
    store_expressible: bool

    @property
    def read_costs(self) -> tuple[int, ...]:
        return tuple(frame.read_cost for frame in self.frames)

    def frames_for(self, candidate_id: str) -> tuple[int, ...]:
        return self.candidate_frames[candidate_id]

    def frame_bytes_touching(self, document_id: str, documents) -> int:
        index = next(i for i, d in enumerate(documents) if d.document_id == document_id)
        frame_ids = {seg.frame_id for seg in self.segments[index]}
        return sum(self.frames[f].read_cost for f in sorted(frame_ids))


def modelled_storage(frames: tuple[Frame, ...], records: list[dict]) -> int:
    """Exact persisted byte count for the FrameSourceStore pack + index format.

    Mirrors ``FrameSourceStore._install_frame`` (tag byte, raw digest,
    compressed digest, two uvarints, payload) and ``FrameSourceStore.put``
    (tag byte, uvarint length, canonical JSON record, 32-byte checksum).
    """
    pack_bytes = len(PACK_MAGIC)
    for frame in frames:
        pack_bytes += 1 + 32 + 32
        pack_bytes += uvarint_len(len(frame.raw)) + uvarint_len(len(frame.compressed))
        pack_bytes += len(frame.compressed)
    index_bytes = len(INDEX_MAGIC)
    for record in records:
        encoded = json.dumps(
            record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        index_bytes += 1 + uvarint_len(len(encoded)) + len(encoded) + 32
    return pack_bytes + index_bytes


def _tiling(instance: Instance, document_id: str) -> list[tuple[int, int, str]]:
    """Contiguous paragraph slots covering the whole document, with candidate id."""
    text_length = len(instance.document(document_id).text)
    paragraphs = instance.document_paragraphs(document_id)
    if not paragraphs:
        return [(0, text_length, "")]
    slots: list[tuple[int, int, str]] = []
    for index, paragraph in enumerate(paragraphs):
        end = paragraphs[index + 1].start if index + 1 < len(paragraphs) else text_length
        slots.append((paragraph.start, max(end, paragraph.end), paragraph.candidate_id))
    if slots and slots[0][0] != 0:
        slots[0] = (0, slots[0][1], slots[0][2])
    return slots


def _chunk_pieces(text: bytes, size: int, mode: str) -> list[tuple[int, int, str | None]]:
    if mode == "fixed":
        spans = [(start, min(start + size, len(text))) for start in range(0, len(text), size)]
    else:
        spans = []
        cursor = 0
        for chunk in content_defined_chunks(text, size):
            spans.append((cursor, cursor + len(chunk)))
            cursor += len(chunk)
    return [(start, end, None) for start, end in spans if end > start]


def _assemble(
    instance: Instance,
    *,
    name: str,
    family: str,
    mode: str,
    detail: dict,
    pieces: list[list[tuple[int, int, str | None]]],
    compressor,
    compress_cache: dict[str, bytes],
    store_expressible: bool,
    dedupe_content: bool = False,
) -> Layout:
    """Build frames and per-document segments from grouped document pieces.

    ``pieces[doc_index]`` is a contiguous tiling of that document; a piece with a
    non-``None`` group key shares one physical frame with every other piece in
    the instance carrying the same key.
    """
    if len(pieces) != len(instance.documents):
        raise ValueError("piece plan must cover every document")

    groups: dict[str, list[tuple[int, int, int, str]]] = {}
    ordered_keys: list[str] = []
    for doc_index, document in enumerate(instance.documents):
        covered = 0
        for start, end, key in pieces[doc_index]:
            if start != covered:
                raise ValueError(f"{name}: document {document.document_id} is not tiled")
            if end <= start or end > len(document.text):
                raise ValueError(f"{name}: bad piece bounds for {document.document_id}")
            covered = end
            group_key = key if key is not None else f"#own:{doc_index}:{start}"
            if group_key not in groups:
                groups[group_key] = []
                ordered_keys.append(group_key)
            groups[group_key].append((doc_index, start, end, document.document_id))
        if covered != len(document.text):
            raise ValueError(f"{name}: tiling does not reach the end of {document.document_id}")

    frames: list[Frame] = []
    by_digest: dict[str, int] = {}
    document_ids_of: list[set[str]] = []
    segments: list[list[Segment]] = [[] for _ in instance.documents]

    def compress(raw: bytes) -> bytes:
        digest = sha256_hex(raw)
        cached = compress_cache.get(digest)
        if cached is None:
            cached = compressor.compress(raw)
            compress_cache[digest] = cached
        return cached

    for key in ordered_keys:
        members = groups[key]
        parts = [instance.documents[d].text[s:e] for d, s, e, _ in members]
        # Grouping and content deduplication are different decisions.  A group
        # keyed by content digest holds identical bytes, so concatenating its
        # members would store N copies of one paragraph and charge the layout
        # for them.  With ``dedupe_content`` the frame holds each distinct
        # payload once and every member records the same frame-relative start.
        if dedupe_content:
            starts_of: dict[bytes, int] = {}
            unique: list[bytes] = []
            cursor = 0
            for part in parts:
                if part not in starts_of:
                    starts_of[part] = cursor
                    unique.append(part)
                    cursor += len(part)
            raw = b"".join(unique)
            starts = [starts_of[part] for part in parts]
        else:
            starts = []
            cursor = 0
            for part in parts:
                starts.append(cursor)
                cursor += len(part)
            raw = b"".join(parts)
        digest = sha256_hex(raw)
        frame_id = by_digest.get(digest)
        if frame_id is None:
            frame_id = len(frames)
            by_digest[digest] = frame_id
            frames.append(Frame(frame_id, digest, raw, compress(raw), ()))
            document_ids_of.append(set())
        document_ids_of[frame_id].update(item[3] for item in members)
        for (doc_index, start, end, _), frame_start in zip(members, starts):
            segments[doc_index].append(Segment(frame_id, frame_start, start, end))

    frames = tuple(
        Frame(f.frame_id, f.digest, f.raw, f.compressed, tuple(sorted(document_ids_of[f.frame_id])))
        for f in frames
    )
    ordered_segments: list[tuple[Segment, ...]] = []
    for doc_index, document in enumerate(instance.documents):
        rows = sorted(segments[doc_index], key=lambda s: s.document_start)
        rebuilt = bytearray()
        for segment in rows:
            frame = frames[segment.frame_id]
            rebuilt += frame.raw[segment.frame_start : segment.frame_start + segment.length]
        if bytes(rebuilt) != document.text:
            raise AssertionError(f"{name}: layout does not reconstruct {document.document_id}")
        ordered_segments.append(tuple(rows))

    candidate_frames: dict[str, tuple[int, ...]] = {}
    doc_index_of = {d.document_id: i for i, d in enumerate(instance.documents)}
    for candidate in instance.candidates:
        index = doc_index_of[candidate.document_id]
        hits = {
            segment.frame_id
            for segment in ordered_segments[index]
            if segment.document_start < candidate.end and segment.document_end > candidate.start
        }
        if not hits:
            raise AssertionError(f"{name}: candidate {candidate.candidate_id} has no frame")
        candidate_frames[candidate.candidate_id] = tuple(sorted(hits))

    records: list[dict] = []
    seen_sources: set[str] = set()
    for index, document in enumerate(instance.documents):
        source = sha256_hex(document.text)
        if source in seen_sources:
            # The store indexes one record per source digest, so identical
            # documents share one index record as well as their frames.
            continue
        seen_sources.add(source)
        records.append(
            {
                "source": source,
                "mode": mode,
                "length": len(document.text),
                "frames": [
                    [frames[segment.frame_id].digest, segment.length]
                    for segment in ordered_segments[index]
                ],
            }
        )
    storage_store = modelled_storage(frames, records)
    update_bytes = 0.0
    for index in range(len(instance.documents)):
        frame_ids = {segment.frame_id for segment in ordered_segments[index]}
        update_bytes += sum(frames[f].read_cost for f in sorted(frame_ids))
    update_bytes /= max(1, len(instance.documents))

    layout = Layout(
        name=name,
        family=family,
        mode=mode,
        detail=dict(detail, documents=len(instance.documents), frames=len(frames)),
        frames=frames,
        segments=tuple(ordered_segments),
        candidate_frames=candidate_frames,
        storage_bytes=storage_store,
        storage_store_bytes=storage_store,
        storage_serialized_bytes=0,
        update_bytes=update_bytes,
        store_expressible=store_expressible,
    )
    serialized = serialize_linked_layout(layout, instance)
    return replace(
        layout,
        storage_serialized_bytes=len(serialized),
        # Charge the format the mode would actually be persisted in: the real
        # store for expressible modes, the experimental linked pack otherwise.
        storage_bytes=storage_store if store_expressible else len(serialized),
    )


# --------------------------------------------------------------------------- #
# Layout families
# --------------------------------------------------------------------------- #


def pair_key(left: str, right: str) -> tuple[str, str]:
    """Canonical key for an unordered candidate pair.

    Co-access is symmetric, so ``("p1", "p2")`` and ``("p2", "p1")`` are the
    same fact.  Every store and every lookup must go through this helper:
    storing canonical keys and then looking up raw argument order silently
    loses every edge whose arguments arrive reversed, which is exactly the
    structure the co-access layout family is supposed to exploit.
    """
    return (left, right) if left <= right else (right, left)


def pair_count(counts: dict[tuple[str, str], int], left: str, right: str) -> int:
    """Symmetric co-access count between two candidates."""
    return counts.get(pair_key(left, right), 0)


def coaccess_counts(instance: Instance) -> dict[tuple[str, str], int]:
    """Query-level paragraph co-access counts (oracle-grade workload structure)."""
    counts: dict[tuple[str, str], int] = {}
    for query in instance.queries:
        access = sorted(
            candidate.candidate_id
            for candidate in instance.candidates
            if candidate.facets & query.required
        )
        for left in range(len(access)):
            for right in range(left, len(access)):
                key = pair_key(access[left], access[right])
                counts[key] = counts.get(key, 0) + 1
    return counts


def _coaccess_clusters(
    instance: Instance, document_id: str, max_size: int, counts: dict[tuple[str, str], int]
) -> dict[str, int]:
    """Greedy co-access chains capped at ``max_size`` paragraphs per frame.

    Linear in the number of paragraphs times ``max_size``, which keeps layout
    enumeration tractable on paper-scale documents (tens of paragraphs).
    """
    paragraphs = [p.candidate_id for p in instance.document_paragraphs(document_id)]
    remaining = set(paragraphs)
    clusters: list[list[str]] = []
    while remaining:
        seed = max(
            remaining,
            key=lambda cid: (sum(pair_count(counts, cid, other) for other in remaining), cid),
        )
        cluster = [seed]
        remaining.discard(seed)
        while remaining and len(cluster) < max_size:
            best = None
            best_weight = 0
            for candidate in sorted(remaining):
                value = sum(pair_count(counts, candidate, member) for member in cluster)
                if value > best_weight:
                    best, best_weight = candidate, value
            if best is None:
                break
            cluster.append(best)
            remaining.discard(best)
        clusters.append(cluster)
    out: dict[str, int] = {}
    for index, cluster in enumerate(clusters):
        for candidate_id in cluster:
            out[candidate_id] = index
    return out


def enumerate_layouts(instance: Instance) -> dict[str, Layout]:
    """Every admissible layout for one workload, keyed by name."""
    compressor = _zstd.ZstdCompressor(level=ZSTD_LEVEL, write_checksum=True)
    cache: dict[str, bytes] = {}
    layouts: dict[str, Layout] = {}
    counts = coaccess_counts(instance)

    def add(layout: Layout) -> None:
        layouts[layout.name] = layout

    # 1. Independent Zstandard frames: one whole-document frame per source.
    add(
        _assemble(
            instance,
            name="independent_zstd",
            family="independent_zstd",
            mode="whole",
            detail={"strategy": "one whole-document zstd frame per source"},
            pieces=[
                [(0, len(document.text), f"doc:{document.document_id}")]
                for document in instance.documents
            ],
            compressor=compressor,
            compress_cache=cache,
            store_expressible=True,
        )
    )

    # 2. Fixed-size frames.
    for size in (4096, 16384, 65536):
        add(
            _assemble(
                instance,
                name=f"fixed_{size}",
                family="fixed_size",
                mode="fixed",
                detail={"frame_size": size},
                pieces=[_chunk_pieces(d.text, size, "fixed") for d in instance.documents],
                compressor=compressor,
                compress_cache=cache,
                store_expressible=True,
            )
        )

    # 3. Content-defined frames.
    for average in (1024, 4096, 16384):
        add(
            _assemble(
                instance,
                name=f"cdc_{average}",
                family="content_defined",
                mode="cdc",
                detail={"average_frame_size": average},
                pieces=[_chunk_pieces(d.text, average, "cdc") for d in instance.documents],
                compressor=compressor,
                compress_cache=cache,
                store_expressible=True,
            )
        )

    # 4. Adjacent paragraph grouping.
    for group_size in (2, 4, 8):
        plan = []
        for document in instance.documents:
            slots = _tiling(instance, document.document_id)
            plan.append(
                [
                    (start, end, f"adj:{document.document_id}:{index // group_size}")
                    for index, (start, end, _) in enumerate(slots)
                ]
            )
        add(
            _assemble(
                instance,
                name=f"adjacent_para_{group_size}",
                family="adjacent_paragraph_group",
                mode="group",
                detail={"paragraphs_per_frame": group_size},
                pieces=plan,
                compressor=compressor,
                compress_cache=cache,
                store_expressible=False,
            )
        )

    # 5. Evidence co-access grouping.
    for group_size in (2, 4, 8):
        plan = []
        for document in instance.documents:
            slots = _tiling(instance, document.document_id)
            clusters = _coaccess_clusters(instance, document.document_id, group_size, counts)
            plan.append(
                [
                    (start, end, f"co:{document.document_id}:{clusters.get(candidate_id, candidate_id)}")
                    for start, end, candidate_id in slots
                ]
            )
        add(
            _assemble(
                instance,
                name=f"coaccess_para_{group_size}",
                family="evidence_coaccess_group",
                mode="group",
                detail={"paragraphs_per_frame": group_size, "input": "annotated query co-access"},
                pieces=plan,
                compressor=compressor,
                compress_cache=cache,
                store_expressible=False,
            )
        )

    # 6. Shared content-addressed dependencies.
    plan = []
    for document in instance.documents:
        rows = []
        for start, end, candidate_id in _tiling(instance, document.document_id):
            candidate = instance.candidate(candidate_id) if candidate_id else None
            key = sha256_hex(document.text[start:end])
            if candidate is None:  # pragma: no cover - defensive
                key = f"tail:{document.document_id}"
            rows.append((start, end, f"shared_para:{key}"))
        plan.append(rows)
    add(
        _assemble(
            instance,
            name="shared_para",
            family="shared_content_addressed_dependency",
            mode="shared",
            detail={"strategy": "one frame per distinct paragraph text, shared across documents"},
            pieces=plan,
            compressor=compressor,
            compress_cache=cache,
            store_expressible=False,
            dedupe_content=True,
        )
    )

    plan = []
    for document in instance.documents:
        rows: list[tuple[int, int, str | None]] = []
        for start, end, _ in _tiling(instance, document.document_id):
            for chunk_start, chunk_end, _key in _chunk_pieces(
                document.text[start:end], 1024, "cdc"
            ):
                rows.append((start + chunk_start, start + chunk_end, None))
        plan.append(rows)
    add(
        _assemble(
            instance,
            name="shared_cdc_1024",
            family="shared_content_addressed_dependency",
            mode="shared",
            detail={"strategy": "paragraph-local CDC frames, deduplicated across documents"},
            pieces=plan,
            compressor=compressor,
            compress_cache=cache,
            # Paragraph-local CDC boundaries differ from the shipped store's
            # whole-source CDC chunking, so this layout is not store-round-trippable.
            store_expressible=False,
        )
    )

    return layouts


# --------------------------------------------------------------------------- #
# Experimental serialisation for hypothetical (grouped / shared) layouts
# --------------------------------------------------------------------------- #

LINKED_MAGIC = b"CDGLK1\n"


class LinkedLayoutFormatError(ValueError):
    """Serialised layout is malformed, truncated or fails its checksum."""


def _put_blob(out: bytearray, value: bytes) -> None:
    out += uvarint_bytes(len(value))
    out += value


def serialize_linked_layout(layout: Layout, instance: Instance) -> bytes:
    """Experimental linked pack: frames plus the per-source segment mapping.

    The shipped store cannot express a subrange of a grouped frame, because its
    index record has no frame-relative start field.  This format exists only so
    hypothetical layouts can be charged for the metadata they genuinely need:
    frame id, frame-relative start, segment length and source length are all
    serialised, and the returned bytes are what the layout is charged.
    """
    if len(layout.segments) != len(instance.documents):
        raise ValueError("layout does not cover every document")
    out = bytearray(LINKED_MAGIC)
    out += uvarint_bytes(len(layout.frames))
    for frame in layout.frames:
        out += uvarint_bytes(len(frame.raw))
        out += uvarint_bytes(len(frame.compressed))
        out += bytes.fromhex(frame.digest)
        out += hashlib.sha256(frame.compressed).digest()
        out += frame.compressed
    out += uvarint_bytes(len(instance.documents))
    for index, document in enumerate(instance.documents):
        _put_blob(out, document.document_id.encode("utf-8"))
        out += uvarint_bytes(len(document.text))
        segments = layout.segments[index]
        out += uvarint_bytes(len(segments))
        for segment in segments:
            out += uvarint_bytes(segment.frame_id)
            out += uvarint_bytes(segment.frame_start)
            out += uvarint_bytes(segment.length)
    out += hashlib.sha256(bytes(out)).digest()
    return bytes(out)


def deserialize_linked_layout(blob: bytes) -> dict:
    """Parse a linked pack, verifying its checksum and frame digests."""
    if not blob.startswith(LINKED_MAGIC) or len(blob) <= len(LINKED_MAGIC) + 32:
        raise LinkedLayoutFormatError("bad header")
    body, trailer = blob[: -32], blob[-32:]
    if hashlib.sha256(body).digest() != trailer:
        raise LinkedLayoutFormatError("checksum mismatch")
    offset = len(LINKED_MAGIC)
    frame_count, offset = read_uvarint(body, offset)
    frames: list[dict] = []
    for _ in range(frame_count):
        raw_len, offset = read_uvarint(body, offset)
        compressed_len, offset = read_uvarint(body, offset)
        raw_digest = body[offset : offset + 32]
        offset += 32
        compressed_digest = body[offset : offset + 32]
        offset += 32
        if offset + compressed_len > len(body):
            raise LinkedLayoutFormatError("truncated frame payload")
        payload = body[offset : offset + compressed_len]
        offset += compressed_len
        if hashlib.sha256(payload).digest() != compressed_digest:
            raise LinkedLayoutFormatError("compressed frame digest mismatch")
        frames.append({"raw_len": raw_len, "compressed": payload, "raw_digest": raw_digest})
    source_count, offset = read_uvarint(body, offset)
    sources: dict[str, dict] = {}
    for _ in range(source_count):
        name_len, offset = read_uvarint(body, offset)
        if offset + name_len > len(body):
            raise LinkedLayoutFormatError("truncated source name")
        name = body[offset : offset + name_len].decode("utf-8")
        offset += name_len
        text_len, offset = read_uvarint(body, offset)
        segment_count, offset = read_uvarint(body, offset)
        segments: list[tuple[int, int, int]] = []
        for _ in range(segment_count):
            frame_id, offset = read_uvarint(body, offset)
            frame_start, offset = read_uvarint(body, offset)
            length, offset = read_uvarint(body, offset)
            segments.append((frame_id, frame_start, length))
        sources[name] = {"length": text_len, "segments": segments}
    if offset != len(body):
        raise LinkedLayoutFormatError("trailing bytes")
    return {"frames": frames, "sources": sources}


def reconstruct_from_serialized(blob: bytes) -> dict[str, bytes]:
    """Rebuild every source from serialised bytes alone (no in-memory layout)."""
    parsed = deserialize_linked_layout(blob)
    decompressor = _zstd.ZstdDecompressor()
    raw_frames: list[bytes] = []
    for frame in parsed["frames"]:
        raw = decompressor.decompress(frame["compressed"])
        if len(raw) != frame["raw_len"] or hashlib.sha256(raw).digest() != frame["raw_digest"]:
            raise LinkedLayoutFormatError("frame does not match its recorded digest")
        raw_frames.append(raw)
    out: dict[str, bytes] = {}
    for name, source in parsed["sources"].items():
        buffer = bytearray()
        for frame_id, frame_start, length in source["segments"]:
            if frame_id >= len(raw_frames):
                raise LinkedLayoutFormatError("frame id out of range")
            raw = raw_frames[frame_id]
            if frame_start + length > len(raw):
                raise LinkedLayoutFormatError("segment out of range")
            buffer += raw[frame_start : frame_start + length]
        if len(buffer) != source["length"]:
            raise LinkedLayoutFormatError("source length mismatch")
        out[name] = bytes(buffer)
    return out


def verify_serialized_roundtrip(layout: Layout, instance: Instance) -> dict:
    """Serialize, drop the layout, reload and reconstruct from bytes only."""
    blob = serialize_linked_layout(layout, instance)
    if len(blob) != layout.storage_serialized_bytes:
        raise AssertionError(
            f"{layout.name}: charged {layout.storage_serialized_bytes} serialized bytes, got {len(blob)}"
        )
    texts = reconstruct_from_serialized(blob)
    if set(texts) != {document.document_id for document in instance.documents}:
        raise AssertionError(f"{layout.name}: serialized layout lost a source")
    for document in instance.documents:
        if texts[document.document_id] != document.text:
            raise AssertionError(f"{layout.name}: serialized reconstruction mismatch")
    return {
        "layout": layout.name,
        "serialized_bytes": len(blob),
        "charged_serialized_bytes": layout.storage_serialized_bytes,
        "frames": len(layout.frames),
        "documents": len(instance.documents),
    }


# --------------------------------------------------------------------------- #
# Verification helpers
# --------------------------------------------------------------------------- #


def verify_reconstruction(layout: Layout, instance: Instance) -> dict:
    """Recompress-free check: every candidate span decodes to its exact bytes."""
    checked = 0
    for candidate in instance.candidates:
        rebuilt = bytearray()
        for frame_id in layout.candidate_frames[candidate.candidate_id]:
            frame = layout.frames[frame_id]
            raw = _zstd.ZstdDecompressor().decompress(frame.compressed)
            if raw != frame.raw or sha256_hex(raw) != frame.digest:
                raise AssertionError(f"{layout.name}: frame {frame_id} failed verification")
        # Rebuild the span from its document's segments, in document order.
        index = next(
            i for i, d in enumerate(instance.documents) if d.document_id == candidate.document_id
        )
        for segment in layout.segments[index]:
            if segment.document_start >= candidate.end or segment.document_end <= candidate.start:
                continue
            frame = layout.frames[segment.frame_id]
            raw = _zstd.ZstdDecompressor().decompress(frame.compressed)
            local_start = max(candidate.start - segment.document_start, 0)
            local_end = min(candidate.end - segment.document_start, segment.length)
            rebuilt += raw[segment.frame_start + local_start : segment.frame_start + local_end]
        expected = instance.document(candidate.document_id).text[candidate.start : candidate.end]
        if bytes(rebuilt) != expected:
            raise AssertionError(f"{layout.name}: candidate {candidate.candidate_id} mismatch")
        checked += 1
    return {"candidates_verified": checked, "frames": len(layout.frames)}


def verify_with_store(layout: Layout, instance: Instance, root: Path) -> dict:
    """Materialise a store-backed layout and compare bytes and read accounting.

    Only layouts whose mapping fits the shipped ``FrameSourceStore`` record
    format can be checked this way; grouped/shared frames need a span-offset
    field the format does not have.
    """
    from cdg.compressed_store import FrameSourceStore

    if not layout.store_expressible:
        raise ValueError(f"{layout.name} is not expressible in the shipped record format")
    mode = layout.mode
    frame_size = int(layout.detail.get("frame_size", layout.detail.get("average_frame_size", 4096)))
    store = FrameSourceStore(root, mode=mode, frame_size=max(64, frame_size), level=ZSTD_LEVEL, writable=True)
    digests = {}
    for document in instance.documents:
        digests[document.document_id] = store.put(document.text)
    if store.bytes != layout.storage_bytes:
        raise AssertionError(
            f"{layout.name}: modelled storage {layout.storage_bytes} != store bytes {store.bytes}"
        )
    checked = 0
    for candidate in instance.candidates:
        store.reset_read_stats()
        span = store.get_span(
            digests[candidate.document_id], candidate.start, candidate.end
        )
        expected = instance.document(candidate.document_id).text[candidate.start : candidate.end]
        if span != expected:
            raise AssertionError(f"{layout.name}: store span mismatch for {candidate.candidate_id}")
        modelled = sum(layout.frames[f].read_cost for f in layout.candidate_frames[candidate.candidate_id])
        if store.last_bytes_read != modelled:
            raise AssertionError(
                f"{layout.name}: store read {store.last_bytes_read} != modelled {modelled}"
            )
        checked += 1
    return {
        "store_bytes": store.bytes,
        "modelled_bytes": layout.storage_bytes,
        "candidates_verified": checked,
        "frames": store.frame_count,
    }


# --------------------------------------------------------------------------- #
# Deployable observation view (no gold channel)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class DeployableCandidate:
    candidate_id: str
    byte_cost: int
    frames: tuple[int, ...]
    predicted_facets: frozenset[int]


@dataclass(frozen=True)
class DeployableObservation:
    """Everything a deployable policy may see.  No gold facet map, no gold required set."""

    query_id: str
    predicted_required: frozenset[int]
    candidates: tuple[DeployableCandidate, ...]
    frame_read_costs: tuple[int, ...]


def deployable_observation(
    instance: Instance,
    layout: Layout,
    query: Query,
    predicted_covers: dict[str, frozenset[int]],
    predicted_required: frozenset[int],
) -> DeployableObservation:
    return DeployableObservation(
        query_id=query.query_id,
        predicted_required=frozenset(predicted_required),
        candidates=tuple(
            DeployableCandidate(
                candidate_id=candidate.candidate_id,
                byte_cost=candidate.byte_cost,
                frames=layout.candidate_frames[candidate.candidate_id],
                predicted_facets=frozenset(predicted_covers[candidate.candidate_id]),
            )
            for candidate in instance.candidates
        ),
        frame_read_costs=layout.read_costs,
    )


def noisy_prediction(
    instance: Instance, query: Query, seed: int, label_noise: float
) -> tuple[dict[str, frozenset[int]], frozenset[int]]:
    """The declared observation model; independent label flips, both directions."""
    import random

    rng = random.Random(seed)
    covers: dict[str, frozenset[int]] = {}
    universe = sorted(instance.facets | query.required)
    for candidate in instance.candidates:
        predicted = {
            facet
            for facet in universe
            if ((facet in candidate.facets) != (rng.random() < label_noise))
        }
        covers[candidate.candidate_id] = frozenset(predicted)
    required = {
        facet for facet in query.required if rng.random() >= label_noise
    }
    spurious = max(0, int(round(label_noise * len(query.required))))
    for _ in range(spurious):
        facet = rng.choice(universe)
        required.add(facet)
    return covers, frozenset(required)


if __name__ == "__main__":  # pragma: no cover - manual smoke check
    print(json.dumps({"module": "candidate_layouts", "layout_families": 6}, indent=2))
