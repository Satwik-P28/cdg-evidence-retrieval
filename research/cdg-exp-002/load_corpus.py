#!/usr/bin/env python3
"""Load the committed CDG-EXP-001 corpus for the CDG-EXP-002 experiment.

The corpus files in ``data/`` are byte-identical copies of the ones committed
beside the CDG-EXP-001 report (same ``corpus_file_sha256``,
``5e23806b7f36852ce239b9447f7e8278cc17dffe2bcc960e61b8ca3ea80db7a2``).  Every
revision is digest-checked against its own ``sha256`` before it is used, and the
compressed file is checked against the manifest.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

from cdg import tokenizer  # noqa: E402
from corpus import Corpus, Revision, _active_keys  # noqa: E402


def load_corpus(data_dir: Path = HERE / "data") -> tuple[Corpus, dict]:
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    archive = data_dir / manifest["corpus_file"]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest["corpus_file_sha256"]:
        raise RuntimeError("committed corpus archive does not match its manifest digest")
    raw = gzip.decompress(archive.read_bytes())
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
            Revision(
                document_id=row["document_id"],
                revision_id=row["revision_id"],
                source=source,
                tokens=tokenizer.token_texts(source),
            )
        )
    corpus = Corpus(
        name="exp001_repo_docs",
        revisions=tuple(revisions),
        active=_active_keys(revisions),
        queries=tuple(manifest["queries"]),
        provenance={"kind": "committed", "pin": manifest["pin"]},
    )
    if len(corpus.revisions) != manifest["revisions"]:
        raise RuntimeError("revision count differs from the committed manifest")
    if len(corpus.active) != len(manifest["active"]):
        raise RuntimeError("active set differs from the committed manifest")
    if len(corpus.queries) != len(manifest["queries"]):
        raise RuntimeError("query count differs from the committed manifest")
    return corpus, manifest
