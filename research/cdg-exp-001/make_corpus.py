#!/usr/bin/env python3
"""Build the committed CDG-EXP-001 cost-decomposition corpus.

The original CDG-FB-003 measurement used the external ``bitcoin/bips`` clone.
That clone is not committed and is not present in this workspace (``.scratch-pinned``
is absent), so it cannot be re-read here.  Substituting a different external
repository would be a new corpus, not the measured one; this script therefore
builds a *separate* corpus from this repository's own history at a fixed pin and
records every commit, byte count and digest, so the corpus is fully
reproducible offline.

Revisions are real git blobs: the last eight commits that touch each file at the
pin, oldest first.  No text is edited, truncated or synthesised.  A revision that
does not exist at a commit (a file added later) is skipped, never filled in.

The corpus is written to ``data/revisions.jsonl.gz`` with a deterministic gzip
header (``mtime=0``, no filename) so the file digest is reproducible, and the
digest of the uncompressed bytes is recorded in ``data/manifest.json``.

Usage:
    python3 research/cdg-exp-001/make_corpus.py --out research/cdg-exp-001/data
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cdg import tokenizer  # noqa: E402

PIN = "000b276847fecc9d7f82fe0c10f170e776eee028"
PATHS = (
    "README.md",
    "docs/research-decisions.md",
    "research/rounds/round-156/report.md",
    "research/proposals/phase-0.2-dependency-certified-reuse.md",
)
MAX_REVISIONS = 8
MAX_DOCUMENT_BYTES = 256 * 1024
QUERY_SEED = 20261203
QUERY_LENGTHS = (1, 2, 3, 4, 8)
QUERY_PER_LENGTH = 3


def _git(*args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], check=True, capture_output=True
    ).stdout


def _commits(path: str) -> list[str]:
    log = _git("log", "--format=%H", PIN, "--", path).decode().splitlines()
    return [line for line in log if line.strip()][:MAX_REVISIONS]


def _blob(commit: str, path: str) -> bytes | None:
    completed = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
        capture_output=True,
    )
    if completed.returncode != 0:
        return None
    if len(completed.stdout) > MAX_DOCUMENT_BYTES:
        return None
    return completed.stdout


def _queries(revisions: list[dict]) -> tuple[str, ...]:
    """Same query generator and seed as ``benchmarks/integrated/corpus._queries``."""
    import random

    active = {}
    for revision in revisions:
        active[revision["document_id"]] = revision
    queries: set[str] = set()
    rng = random.Random(QUERY_SEED)
    for key in sorted(active):
        tokens = tokenizer.token_texts(active[key]["source"].encode("utf-8"))
        for length in QUERY_LENGTHS:
            if len(tokens) < length:
                continue
            for _ in range(QUERY_PER_LENGTH):
                start = rng.randrange(len(tokens) - length + 1)
                queries.add(" ".join(tokens[start : start + length]))
    queries.add("absenttoken9347")
    return tuple(sorted(queries))


def build_queries_snapshot(revisions: list[dict]) -> list[str]:
    return list(_queries(revisions))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "research" / "cdg-exp-001" / "data")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    provenance: dict[str, list[dict]] = {}
    for path in PATHS:
        entries = []
        for commit in reversed(_commits(path)):
            source = _blob(commit, path)
            if source is None:
                continue
            texts = tokenizer.token_texts(source)
            if tokenizer.tokenize_phrase(" ".join(texts)) != texts:
                raise RuntimeError(f"token identity is not space-joinable: {path} {commit}")
            entries.append(
                {
                    "document_id": path,
                    "revision_id": commit[:12],
                    "commit": commit,
                    "bytes": len(source),
                    "tokens": len(texts),
                    "sha256": hashlib.sha256(source).hexdigest(),
                    "source": source.decode("utf-8"),
                }
            )
        if entries:
            provenance[path] = [
                {key: entry[key] for key in ("commit", "revision_id", "sha256", "bytes", "tokens")}
                for entry in entries
            ]
        rows.extend(entries)

    if not rows:
        raise RuntimeError("no revisions found; is the pin present in this clone?")

    queries = build_queries_snapshot(rows)
    raw = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows
    ).encode("utf-8")
    data_path = out / "revisions.jsonl.gz"
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, compresslevel=9) as handle:
        handle.write(raw)
    data_path.write_bytes(buffer.getvalue())

    active = {}
    for row in rows:
        active[row["document_id"]] = row["revision_id"]
    manifest = {
        "schema": 1,
        "experiment": "CDG-EXP-001",
        "pin": PIN,
        "corpus": "repository-own-docs",
        "why": (
            "The CDG-FB-003 bips clone is not in this workspace. This corpus is a "
            "separate, offline-reproducible corpus from this repository's own history; "
            "every revision is a real git blob at the pin, nothing is synthesised."
        ),
        "selection": {
            "paths": list(PATHS),
            "max_revisions_per_path": MAX_REVISIONS,
            "max_document_bytes": MAX_DOCUMENT_BYTES,
            "order": "oldest first among the last N commits touching the path at the pin",
            "skipped": "revision absent at a commit, or larger than max_document_bytes",
        },
        "query_seed": QUERY_SEED,
        "query_lengths": list(QUERY_LENGTHS),
        "query_per_length": QUERY_PER_LENGTH,
        "queries": list(queries),
        "revisions": len(rows),
        "documents": len({row["document_id"] for row in rows}),
        "active": active,
        "tokens_total": sum(row["tokens"] for row in rows),
        "bytes_total": sum(row["bytes"] for row in rows),
        "corpus_file": data_path.name,
        "corpus_file_bytes": data_path.stat().st_size,
        "corpus_file_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "revisions_sha256": hashlib.sha256(raw).hexdigest(),
        "provenance": provenance,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "revisions": manifest["revisions"],
                "documents": manifest["documents"],
                "tokens": manifest["tokens_total"],
                "source_bytes": manifest["bytes_total"],
                "queries": len(queries),
                "per_document": {
                    path: [f"{e['bytes']}B/{e['tokens']}tok" for e in entries]
                    for path, entries in provenance.items()
                },
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
