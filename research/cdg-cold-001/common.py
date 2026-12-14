"""Shared corpus, store and I/O helpers for CDG-COLD-001.

The corpus is the CDG-EXP-001 committed corpus (``data/`` here), byte-identical:
``revisions.jsonl.gz`` hashed to 5e23806b7f36852ce239b9447f7e8278cc17dffe2bcc960e61b8ca3ea80db7a2
and the uncompressed stream is checked against the manifest digest on load.
Reusing it means the cold-frame numbers here are comparable to the 14.27 ms in
CDG-EXP-001.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cdg import Engine, Scope  # noqa: E402
from cdg.partial_frame import scan_frame  # noqa: E402

DATA = HERE / "data"
NOW = time.perf_counter_ns


# ------------------------------------------------------------------ corpus


def load_corpus(data_dir: Path = DATA) -> dict:
    manifest = json.loads((Path(data_dir) / "manifest.json").read_text(encoding="utf-8"))
    raw = gzip.decompress((Path(data_dir) / manifest["corpus_file"]).read_bytes())
    if hashlib.sha256(raw).hexdigest() != manifest["revisions_sha256"]:
        raise RuntimeError("committed corpus digest does not match its manifest")
    revisions = []
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        source = row["source"].encode("utf-8")
        if hashlib.sha256(source).hexdigest() != row["sha256"]:
            raise RuntimeError(
                f"revision digest mismatch: {row['document_id']}/{row['revision_id']}"
            )
        revisions.append(
            {
                "document_id": row["document_id"],
                "revision_id": row["revision_id"],
                "source": source,
            }
        )
    return {
        "manifest": manifest,
        "revisions": revisions,
        "queries": tuple(manifest["queries"]),
        "active": dict(manifest["active"]),
    }


def subset(corpus: dict, documents: int, revisions_per_document: int) -> dict:
    """First ``revisions_per_document`` revisions of the first ``documents`` documents."""
    kept: list[dict] = []
    documents_seen: list[str] = []
    for revision in corpus["revisions"]:
        document_id = revision["document_id"]
        if document_id not in documents_seen:
            if len(documents_seen) >= documents:
                continue
            documents_seen.append(document_id)
        if (
            sum(1 for item in kept if item["document_id"] == document_id)
            >= revisions_per_document
        ):
            continue
        kept.append(revision)
    active = {}
    for revision in kept:
        active[revision["document_id"]] = revision["revision_id"]
    return {
        "manifest": corpus["manifest"],
        "revisions": kept,
        "queries": corpus["queries"],
        "active": active,
    }


def build_store(
    root: Path,
    corpus: dict,
    *,
    source_mode: str = "cdc",
    source_frame_size: int = 4096,
    **engine_options,
) -> tuple[Engine, int]:
    engine = Engine(
        root,
        write=True,
        source_mode=source_mode,
        source_frame_size=source_frame_size,
        **engine_options,
    )
    for revision in corpus["revisions"]:
        engine.add_revision(
            revision["document_id"], revision["revision_id"], revision["source"]
        )
    generation = engine.commit_generation()
    return engine, generation


def frame_path(root: Path, digest: str) -> Path:
    return Path(root) / "frames" / digest[:2] / f"{digest}.bin"


def active_records(engine: Engine, generation: int) -> list[dict]:
    return engine._select(Scope.active(), generation)


# ------------------------------------------------------------------ counting


def io_counters() -> dict[str, int]:
    """Read this process's I/O counters (``rchar``/``syscr`` and disk bytes)."""
    out: dict[str, int] = {}
    try:
        with open("/proc/self/io", "r", encoding="utf-8") as handle:
            for line in handle:
                key, _, value = line.partition(": ")
                out[key.strip()] = int(value)
    except OSError:  # pragma: no cover - not Linux
        pass
    return out


def counted_read(path: Path) -> tuple[bytes, dict[str, int]]:
    """Read a file with explicit open/lseek/read/close so the calls are counted."""
    calls = {"open": 0, "seek": 0, "read": 0, "close": 0, "bytes": 0}
    calls["open"] += 1
    handle = os.open(os.fspath(path), os.O_RDONLY)
    try:
        size = os.fstat(handle).st_size
        calls["seek"] += 1
        os.lseek(handle, 0, os.SEEK_SET)
        chunks = []
        while True:
            chunk = os.read(handle, size)
            calls["read"] += 1
            if not chunk:
                break
            calls["bytes"] += len(chunk)
            chunks.append(chunk)
    finally:
        calls["close"] += 1
        os.close(handle)
    return b"".join(chunks), calls


# ------------------------------------------------------------------ sections


def section_bytes(blob: bytes) -> dict[str, int]:
    """Exact byte counts of one frame: header, postings, spans, digest."""
    scan = scan_frame(blob)
    return {
        "header": scan["postings_start"],
        "postings": scan["postings_end"] - scan["postings_start"],
        "spans": scan["spans_end"] - scan["spans_start"],
        "digest": len(blob) - scan["spans_end"],
        "total": len(blob),
        "records": len(scan["records"]),
    }


def percentiles(values: list[int], points=(50, 95)) -> dict[str, float]:
    if not values:
        return {f"p{point}": 0.0 for point in points}
    ordered = sorted(values)
    out = {}
    for point in points:
        index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
        out[f"p{point}"] = ordered[index] / 1000.0
    return out


def mean_us(values: list[int]) -> float:
    return (sum(values) / len(values) / 1000.0) if values else 0.0
