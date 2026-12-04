"""Typed public model for the CDG experimental engine.

The contract is deliberately small and explicit.  Everything that can be
ambiguous in a versioned retrieval system is a named type here:

* :class:`Scope` distinguishes the *active set* from *all history* and from a
  half-open *revision range*; the engine never substitutes one for another.
* :class:`RevisionRef` carries the source and frame digests, so evidence can be
  verified without trusting a caller-supplied path.
* :class:`Match` separates token positions (internal) from exact source-byte
  spans (public) and carries the source digest that those spans are relative
  to.
* :class:`Receipt` is an immutable, hash-chained statement about a query.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

SCOPE_KINDS = ("active", "all_history", "revision_range")


@dataclass(frozen=True, slots=True)
class Limits:
    """Declared resource bounds; exceeding one raises ``ResourceLimitError``."""

    max_source_bytes: int = 8 * 1024 * 1024
    max_revisions: int = 100_000
    max_tokens_per_revision: int = 2_000_000
    max_phrase_tokens: int = 64
    max_frame_bytes: int = 64 * 1024 * 1024
    max_spans: int = 100_000


@dataclass(frozen=True, slots=True)
class Scope:
    """Explicit query scope.

    ``active`` selects, for every document, only the revision that is live at
    the generation.  ``all_history`` selects every non-tombstone revision
    committed at or before the generation, including superseded ones.
    ``revision_range`` selects revisions by global commit sequence in the
    half-open interval ``[start_seq, end_seq)``; ``start_seq == end_seq`` is a
    valid empty query, not an error.
    """

    kind: str
    generation: int | None = None
    start_seq: int | None = None
    end_seq: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in SCOPE_KINDS:
            raise ValueError(f"unknown scope kind {self.kind!r}")
        if self.kind == "revision_range":
            if self.generation is not None:
                raise ValueError("revision_range scope does not pin a generation")
            if self.start_seq is None or self.end_seq is None:
                raise ValueError("revision_range requires start_seq and end_seq")
            if not isinstance(self.start_seq, int) or not isinstance(self.end_seq, int):
                raise ValueError("revision_range bounds must be ints")
            if isinstance(self.start_seq, bool) or isinstance(self.end_seq, bool):
                raise ValueError("revision_range bounds must be ints")
            if self.start_seq < 0 or self.end_seq < self.start_seq:
                raise ValueError("revision_range must satisfy 0 <= start_seq <= end_seq")
        else:
            if self.start_seq is not None or self.end_seq is not None:
                raise ValueError(f"{self.kind} scope does not take sequence bounds")
            if self.generation is not None:
                if not isinstance(self.generation, int) or isinstance(self.generation, bool):
                    raise ValueError("generation must be an int")
                if self.generation < 0:
                    raise ValueError("generation must be non-negative")

    @classmethod
    def active(cls, generation: int | None = None) -> "Scope":
        return cls("active", generation=generation)

    @classmethod
    def all_history(cls, generation: int | None = None) -> "Scope":
        return cls("all_history", generation=generation)

    @classmethod
    def revision_range(cls, start_seq: int, end_seq: int) -> "Scope":
        return cls("revision_range", start_seq=start_seq, end_seq=end_seq)

    def resolved(self, generation: int) -> dict[str, Any]:
        """Canonical, JSON-safe scope description for receipts."""
        if self.kind == "revision_range":
            return {
                "kind": self.kind,
                "start_seq": self.start_seq,
                "end_seq": self.end_seq,
            }
        return {"kind": self.kind, "generation": generation}


@dataclass(frozen=True, slots=True)
class RevisionRef:
    """Immutable identity of one committed revision."""

    document_id: str
    revision_id: str
    seq: int
    generation: int
    source_sha256: str | None
    frame_sha256: str | None
    n_tokens: int
    deleted: bool = False
    language: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.document_id, self.revision_id)


@dataclass(frozen=True, slots=True)
class CountEntry:
    document_id: str
    revision_id: str
    count: int


@dataclass(frozen=True, slots=True)
class Match:
    """Exact occurrences of a phrase inside one revision.

    ``byte_spans`` are half-open ``(start, end)`` offsets into the exact source
    bytes identified by ``source_sha256``.  They delimit the matched token
    sequence, not an arbitrary substring: ``source[start:end]`` re-tokenizes to
    exactly the phrase tokens.
    """

    document_id: str
    revision_id: str
    count: int
    byte_spans: tuple[tuple[int, int], ...]
    source_sha256: str


@dataclass(frozen=True, slots=True)
class CountResult:
    phrase: str
    scope: Mapping[str, Any]
    generation: int
    total_count: int
    entries: tuple[CountEntry, ...]
    receipt_id: str | None = None


@dataclass(frozen=True, slots=True)
class Receipt:
    """Hash-chained evidence statement produced by the engine."""

    schema: int
    receipt_id: str
    body: Mapping[str, Any]
    prev: str | None

    def to_json(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "receipt_id": self.receipt_id,
            "body": dict(self.body),
            "prev": self.prev,
        }


@dataclass(frozen=True, slots=True)
class StorageStats:
    """Byte accounting with the distinctions the campaign requires.

    * ``serialized_index_bytes``: vocabulary, frames and auxiliary indexes.
    * ``durable_bytes``: every byte the engine owns in its root directory,
      including source payloads, receipts and the manifest.
    * ``resident_bytes``: estimate of decoded structures held in memory.
    """

    components: Mapping[str, int]
    serialized_index_bytes: int
    durable_bytes: int
    resident_bytes: int
    revisions: int
    live_revisions: int
    generations: int
    tokens_live: int
    distinct_tokens: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "components": dict(self.components),
            "serialized_index_bytes": self.serialized_index_bytes,
            "durable_bytes": self.durable_bytes,
            "resident_bytes": self.resident_bytes,
            "revisions": self.revisions,
            "live_revisions": self.live_revisions,
            "generations": self.generations,
            "tokens_live": self.tokens_live,
            "distinct_tokens": self.distinct_tokens,
        }


@dataclass
class QueryWorkspace:
    """Internal scratch data; never part of the public contract."""

    frame_cache: dict[str, Any] = field(default_factory=dict)
    token_cache: dict[str, tuple[str, ...]] = field(default_factory=dict)
