"""Exception hierarchy for the CDG experimental engine.

Every failure mode named by the query contract has a distinct class so that
callers (and tests) can distinguish "unsupported", "corrupt", "stale" and
"invalid input" instead of catching one broad exception.
"""

from __future__ import annotations


class CDGError(Exception):
    """Base class for every engine failure."""


class InvalidIdentifier(CDGError, ValueError):
    """A document/revision identifier is empty, non-str or contains NUL."""


class InvalidQuery(CDGError, ValueError):
    """The query itself is outside the supported contract (e.g. empty phrase)."""


class UnsupportedOperation(CDGError, NotImplementedError):
    """Operation is deliberately not implemented; never answered approximately."""


class TokenizationError(CDGError, ValueError):
    """Source bytes are not valid UTF-8 under the declared tokenizer."""


class DuplicateRevision(CDGError, ValueError):
    """The same (document, revision) id was reused with different source bytes."""


class UnknownGeneration(CDGError, KeyError):
    """The requested generation was never committed."""


class CorruptionError(CDGError):
    """Persisted bytes failed a structural or digest check."""


class SchemaError(CDGError):
    """Unsupported format version, magic or tokenizer fingerprint."""


class StaleEvidenceError(CDGError):
    """A receipt refers to a snapshot that is no longer trustworthy."""


class ReceiptVerificationError(CDGError):
    """A receipt is malformed, unknown, tampered with or does not recompute."""


class ResourceLimitError(CDGError):
    """A declared resource bound would be exceeded."""


class StorageError(CDGError):
    """The store cannot be opened or written as requested (lock, IO, layout)."""


class MissingDependency(CDGError):
    """An explicitly optional dependency is required for the requested mode."""
