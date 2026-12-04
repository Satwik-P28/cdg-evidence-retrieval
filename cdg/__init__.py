"""CDG experimental engine: exact, evidence-preserving temporal retrieval.

The package is deliberately small and dependency-free (Python standard library
only).  See ``research/campaigns/freebuff-cdg-001/protocol.json`` for the frozen
query contract and ``docs`` in the campaign directory for the current evidence
state.

Quick start::

    from cdg import Engine, Scope

    with Engine("index-root") as engine:
        engine.add_revision("doc", "r1", b"a a a a a")
        engine.commit_generation()
        result = engine.count_phrase("a a", Scope.active())
        assert result.total_count == 4

This is research code.  It provides exact counting and exact source spans; it
does not implement ranked retrieval, distributed storage or formal proofs.
"""

from __future__ import annotations

from .engine import Engine, GenerationView
from .errors import (
    CDGError,
    CorruptionError,
    DuplicateRevision,
    InvalidIdentifier,
    InvalidQuery,
    ReceiptVerificationError,
    ResourceLimitError,
    SchemaError,
    StaleEvidenceError,
    StorageError,
    TokenizationError,
    UnsupportedOperation,
    UnknownGeneration,
)
from .kernels import EndpointRow, KERNELS, get_kernel, reference_count
from .model import CountEntry, CountResult, Limits, Match, Receipt, RevisionRef, Scope, StorageStats

__all__ = [
    "CDGError",
    "CorruptionError",
    "CountEntry",
    "CountResult",
    "DuplicateRevision",
    "EndpointRow",
    "Engine",
    "GenerationView",
    "InvalidIdentifier",
    "InvalidQuery",
    "KERNELS",
    "Limits",
    "Match",
    "Receipt",
    "ReceiptVerificationError",
    "ResourceLimitError",
    "RevisionRef",
    "SchemaError",
    "Scope",
    "StaleEvidenceError",
    "StorageError",
    "StorageStats",
    "TokenizationError",
    "UnknownGeneration",
    "UnsupportedOperation",
    "get_kernel",
    "reference_count",
]

__version__ = "0.2.0"
