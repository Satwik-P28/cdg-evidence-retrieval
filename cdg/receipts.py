"""Hash-chained evidence receipts.

A receipt is a statement that *this* engine, at *this* generation, answered a
particular phrase/scope query with particular per-revision counts and evidence
digests.  The receipt id is the SHA-256 of the canonical JSON body, and each
receipt carries the id of the previous receipt in the log, so deleting,
reordering or editing history is detectable.

Structure and hashing are checked here.  Semantic checks (does the index still
recompute the count, do the source bytes still hash to the recorded digest) need
the engine and live in :mod:`cdg.engine`; this module never pretends those
checks happened.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Mapping

from .errors import ReceiptVerificationError

SCHEMA = 1
ENGINE_ID = "cdg-engine/1"
_HEX = re.compile(r"^[0-9a-f]{64}$")

BODY_KEYS = (
    "schema",
    "engine",
    "generation",
    "generation_digest",
    "scope",
    "phrase",
    "phrase_tokens",
    "tokenizer",
    "vocab_sha256",
    "results",
    "total_count",
    "issued_ns",
)

RESULT_KEYS = (
    "document_id",
    "revision_id",
    "count",
    "byte_spans_sha256",
    "source_sha256",
    "frame_sha256",
)


def canonical_bytes(value: Any) -> bytes:
    """Canonical JSON: sorted keys, no whitespace, UTF-8, finite numbers only."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest_object(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def digest_spans(spans: tuple[tuple[int, int], ...]) -> str:
    return digest_object([[start, end] for start, end in spans])


def build_receipt(body: Mapping[str, Any], prev: str | None) -> dict[str, Any]:
    """Return a complete receipt dict with a fresh id."""
    payload = dict(body)
    payload["schema"] = SCHEMA
    receipt_id = digest_object(payload)
    return {"schema": SCHEMA, "receipt_id": receipt_id, "body": payload, "prev": prev}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ReceiptVerificationError(message)


def validate_structure(receipt: Mapping[str, Any]) -> None:
    """Validate every structural invariant that does not need the engine."""
    _require(isinstance(receipt, Mapping), "receipt must be a mapping")
    _require(set(receipt) == {"schema", "receipt_id", "body", "prev"}, "unexpected receipt fields")
    _require(receipt["schema"] == SCHEMA, "unsupported receipt schema")
    _require(isinstance(receipt["receipt_id"], str) and bool(_HEX.match(receipt["receipt_id"])), "bad receipt id")
    _require(receipt["prev"] is None or (isinstance(receipt["prev"], str) and bool(_HEX.match(receipt["prev"]))), "bad previous id")
    body = receipt["body"]
    _require(isinstance(body, Mapping), "receipt body must be a mapping")
    _require(set(body) == set(BODY_KEYS), "unexpected receipt body fields")
    _require(body["schema"] == SCHEMA, "body schema mismatch")
    _require(body["engine"] == ENGINE_ID, "unexpected engine identity")
    _require(isinstance(body["generation"], int) and not isinstance(body["generation"], bool) and body["generation"] >= 0, "bad generation")
    _require(isinstance(body["generation_digest"], str) and bool(_HEX.match(body["generation_digest"])), "bad generation digest")
    _require(isinstance(body["scope"], Mapping), "scope must be a mapping")
    scope = body["scope"]
    _require(scope.get("kind") in ("active", "all_history", "revision_range"), "bad scope kind")
    if scope["kind"] == "revision_range":
        _require(set(scope) == {"kind", "start_seq", "end_seq"}, "unexpected range scope fields")
        _require(isinstance(scope["start_seq"], int) and not isinstance(scope["start_seq"], bool), "bad range start")
        _require(isinstance(scope["end_seq"], int) and not isinstance(scope["end_seq"], bool), "bad range end")
        _require(0 <= scope["start_seq"] <= scope["end_seq"], "bad range bounds")
    else:
        _require(set(scope) == {"kind", "generation"}, "unexpected pinned scope fields")
        _require(isinstance(scope["generation"], int) and not isinstance(scope["generation"], bool), "bad scope generation")
        _require(scope["generation"] == body["generation"], "scope generation disagrees with body")
    _require(isinstance(body["phrase"], str) and body["phrase"] != "", "bad phrase")
    _require(isinstance(body["phrase_tokens"], list) and body["phrase_tokens"], "bad phrase tokens")
    _require(all(isinstance(token, str) and token for token in body["phrase_tokens"]), "bad phrase token")
    _require(isinstance(body["tokenizer"], str) and body["tokenizer"], "bad tokenizer identity")
    _require(isinstance(body["vocab_sha256"], str) and bool(_HEX.match(body["vocab_sha256"])), "bad vocabulary digest")
    results = body["results"]
    _require(isinstance(results, list), "results must be a list")
    total = 0
    keys: set[tuple[str, str]] = set()
    for entry in results:
        _require(isinstance(entry, Mapping) and set(entry) == set(RESULT_KEYS), "unexpected result fields")
        _require(isinstance(entry["document_id"], str) and entry["document_id"], "bad document id")
        _require(isinstance(entry["revision_id"], str) and entry["revision_id"], "bad revision id")
        _require(isinstance(entry["count"], int) and not isinstance(entry["count"], bool) and entry["count"] >= 0, "bad count")
        _require(isinstance(entry["byte_spans_sha256"], str) and bool(_HEX.match(entry["byte_spans_sha256"])), "bad span digest")
        _require(isinstance(entry["source_sha256"], str) and bool(_HEX.match(entry["source_sha256"])), "bad source digest")
        _require(
            entry["frame_sha256"] is None
            or (isinstance(entry["frame_sha256"], str) and bool(_HEX.match(entry["frame_sha256"]))),
            "bad frame digest",
        )
        key = (entry["document_id"], entry["revision_id"])
        _require(key not in keys, "duplicate result revision")
        keys.add(key)
        total += entry["count"]
    _require(isinstance(body["total_count"], int) and not isinstance(body["total_count"], bool), "bad total")
    _require(body["total_count"] == total, "total_count does not equal the sum of entries")
    _require(isinstance(body["issued_ns"], int) and not isinstance(body["issued_ns"], bool), "bad issue time")
    _require(digest_object(body) == receipt["receipt_id"], "receipt id does not match its body")


class ReceiptLog:
    """Append-only JSONL receipt log with an explicit tail check."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._receipts: list[dict[str, Any]] = []
        self._by_id: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        raw = self.path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            raise ReceiptVerificationError("receipt log ends with a partial record")
        for number, line in enumerate(raw.splitlines(), 1):
            if not line:
                raise ReceiptVerificationError(f"receipt log line {number} is empty")
            try:
                receipt = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ReceiptVerificationError(f"receipt log line {number}: {exc}") from exc
            validate_structure(receipt)
            receipt_id = receipt["receipt_id"]
            if receipt_id in self._by_id:
                raise ReceiptVerificationError(f"duplicate receipt id {receipt_id}")
            previous = self._receipts[-1]["receipt_id"] if self._receipts else None
            if receipt["prev"] != previous:
                raise ReceiptVerificationError(f"receipt chain broken at line {number}")
            self._receipts.append(receipt)
            self._by_id[receipt_id] = receipt

    @property
    def last_id(self) -> str | None:
        return self._receipts[-1]["receipt_id"] if self._receipts else None

    def append(self, receipt: Mapping[str, Any]) -> None:
        validate_structure(receipt)
        if self._receipts and receipt["prev"] != self.last_id:
            raise ReceiptVerificationError("receipt does not extend the current chain")
        if not self._receipts and receipt["prev"] is not None:
            raise ReceiptVerificationError("first receipt must not name a predecessor")
        if receipt["receipt_id"] in self._by_id:
            raise ReceiptVerificationError("receipt id already present")
        line = canonical_bytes(receipt) + b"\n"
        with open(self.path, "ab") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        self._receipts.append(dict(receipt))
        self._by_id[receipt["receipt_id"]] = dict(receipt)

    def get(self, receipt_id: str) -> dict[str, Any]:
        try:
            return self._by_id[receipt_id]
        except KeyError as exc:
            raise ReceiptVerificationError(f"unknown receipt {receipt_id}") from exc

    def all(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._receipts)

    def verify_chain(self) -> int:
        previous = None
        for receipt in self._receipts:
            validate_structure(receipt)
            if receipt["prev"] != previous:
                raise ReceiptVerificationError("receipt chain broken")
            previous = receipt["receipt_id"]
        return len(self._receipts)

    @property
    def bytes(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0
