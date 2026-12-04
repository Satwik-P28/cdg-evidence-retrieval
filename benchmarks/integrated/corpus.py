"""Deterministic development corpora for the integrated benchmark.

Three sources, all development-only and exposed:

``real_git``
    Histories of documentation files taken from this repository's own git
    history.  Every revision is pinned by commit SHA and source digest, so the
    corpus is exactly reproducible without the network.
``synthetic_*``
    Bounded generated histories (append, replace, adversarial) used to probe
    regimes the small real corpus does not cover.

Every revision stores the exact source bytes and the tokenizer's token
sequence.  A corpus is rejected if joining its tokens and re-tokenizing does not
reproduce them, which keeps every arm on an identical token identity.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from cdg import tokenizer

ROOT = Path(__file__).resolve().parents[2]
MAX_DOCUMENT_BYTES = 65536


@dataclass(frozen=True, slots=True)
class Revision:
    document_id: str
    revision_id: str
    source: bytes
    tokens: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str]:
        return (self.document_id, self.revision_id)

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.source).hexdigest()


@dataclass(frozen=True, slots=True)
class Corpus:
    name: str
    revisions: tuple[Revision, ...]
    active: tuple[tuple[str, str], ...]
    queries: tuple[str, ...]
    provenance: dict

    def revision(self, key: tuple[str, str]) -> Revision:
        for candidate in self.revisions:
            if candidate.key == key:
                return candidate
        raise KeyError(key)

    @property
    def active_revisions(self) -> tuple[Revision, ...]:
        return tuple(self.revision(key) for key in self.active)

    def document_keys(self, document_id: str) -> tuple[tuple[str, str], ...]:
        return tuple(revision.key for revision in self.revisions if revision.document_id == document_id)


def _revision(document_id: str, revision_id: str, source: bytes) -> Revision:
    tokens = tokenizer.token_texts(source)
    if tokenizer.tokenize_phrase(" ".join(tokens)) != tokens:
        raise ValueError(
            f"token identity is not representable as a space-joined phrase for {document_id}/{revision_id}"
        )
    return Revision(document_id, revision_id, source, tokens)


def _active_keys(revisions: Sequence[Revision]) -> tuple[tuple[str, str], ...]:
    latest: dict[str, Revision] = {}
    for revision in revisions:
        latest[revision.document_id] = revision
    return tuple(revision.key for revision in latest.values())


def _queries(corpus_revisions: Sequence[Revision], active: Sequence[tuple[str, str]], seed: int,
             lengths: Sequence[int] = (1, 2, 3, 4, 8), per_length: int = 3) -> tuple[str, ...]:
    by_key = {revision.key: revision for revision in corpus_revisions}
    rng = random.Random(seed)
    queries: set[str] = set()
    for key in active:
        tokens = by_key[key].tokens
        for length in lengths:
            if len(tokens) < length:
                continue
            for _ in range(per_length):
                start = rng.randrange(len(tokens) - length + 1)
                queries.add(" ".join(tokens[start : start + length]))
    queries.add("absenttoken9347")
    return tuple(sorted(queries))


def synthetic_corpus(kind: str, *, documents: int = 3, revisions: int = 8, seed: int = 20261203) -> Corpus:
    rng = random.Random(seed + len(kind))
    alphabet = "abcdefghij"
    all_revisions: list[Revision] = []
    for document in range(documents):
        document_id = f"{kind}-{document}"
        if kind == "append":
            tokens = [rng.choice(alphabet) for _ in range(160)]
        elif kind == "replace":
            tokens = [rng.choice(alphabet) for _ in range(220)]
        elif kind == "adversarial":
            tokens = [rng.choice(alphabet) for _ in range(180)]
        else:
            raise ValueError(f"unknown synthetic corpus {kind!r}")
        for number in range(revisions):
            if number:
                if kind == "append":
                    tokens = tokens + [rng.choice(alphabet) for _ in range(18)]
                elif kind == "replace":
                    for _ in range(6):
                        at = rng.randrange(len(tokens))
                        tokens[at] = rng.choice(alphabet)
                else:
                    tokens = [rng.choice(alphabet) for _ in range(180)]
            all_revisions.append(
                _revision(document_id, f"r{number:02d}", " ".join(tokens).encode("utf-8"))
            )
    active = _active_keys(all_revisions)
    return Corpus(
        name=f"synthetic_{kind}",
        revisions=tuple(all_revisions),
        active=active,
        queries=_queries(all_revisions, active, seed),
        provenance={
            "kind": "synthetic",
            "generator": kind,
            "seed": seed,
            "documents": documents,
            "revisions": revisions,
        },
    )


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True
    )
    return completed.stdout


def git_corpus(
    paths: Sequence[str] = (
        "docs/methodology.md",
        "research-governance/README.md",
        "docs/research-decisions.md",
        "README.md",
    ),
    max_revisions: int = 6,
) -> Corpus:
    base = _git("rev-parse", "HEAD").strip()
    revisions: list[Revision] = []
    provenance: dict = {"kind": "real_git", "repository": str(ROOT), "base_commit": base, "files": {}}
    for path in paths:
        commits = [
            line
            for line in _git("log", "--format=%H", "--", path).splitlines()
            if line.strip()
        ][:max_revisions]
        if not commits:
            continue
        commits.reverse()
        file_entries = []
        for commit in commits:
            try:
                blob = subprocess.run(
                    ["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
                    check=True,
                    capture_output=True,
                ).stdout
            except subprocess.CalledProcessError:
                continue
            if len(blob) > MAX_DOCUMENT_BYTES:
                continue
            revision = _revision(path, commit[:12], blob)
            revisions.append(revision)
            file_entries.append(
                {
                    "commit": commit,
                    "revision_id": revision.revision_id,
                    "sha256": revision.digest,
                    "bytes": len(blob),
                    "tokens": len(revision.tokens),
                }
            )
        if file_entries:
            provenance["files"][path] = file_entries
    if not revisions:
        raise RuntimeError("no real git history available for the requested paths")
    active = _active_keys(revisions)
    return Corpus(
        name="real_git",
        revisions=tuple(revisions),
        active=active,
        queries=_queries(revisions, active, 20261203),
        provenance=provenance,
    )


def bips_corpus(max_revisions: int = 8) -> Corpus:
    """Bounded external family: Bitcoin Improvement Proposals.

    The clone is not committed to this repository.  Acquire it with:

        git clone --filter=blob:limit=200k --depth 40 \
            https://github.com/bitcoin/bips .scratch-pinned/bips
        git -C .scratch-pinned/bips fetch --deepen=400 --filter=blob:limit=200k origin master

    and set ``CDG_BIPS_REPO`` to override the default path.  Only proposal
    text is read; license terms are those of the upstream repository.
    """
    repo = Path(os.environ.get("CDG_BIPS_REPO", ROOT / ".scratch-pinned" / "bips"))
    if not repo.exists():
        raise RuntimeError(f"bips clone not found at {repo}; see corpus.bips_corpus")
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    paths = (
        "bip-0001.mediawiki",
        "bip-0002.mediawiki",
        "bip-0016.mediawiki",
        "bip-0141.mediawiki",
    )
    revisions: list[Revision] = []
    provenance: dict = {
        "kind": "external_git",
        "family": "bitcoin/bips",
        "repository": "https://github.com/bitcoin/bips",
        "base_commit": head,
        "license": "upstream repository terms; sources not redistributed",
        "files": {},
    }
    for path in paths:
        log = subprocess.run(
            ["git", "-C", str(repo), "log", "--format=%H", "--", path],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        commits = [line for line in log if line.strip()][:max_revisions]
        commits.reverse()
        file_entries = []
        for commit in commits:
            blob = subprocess.run(
                ["git", "-C", str(repo), "show", f"{commit}:{path}"],
                capture_output=True,
            )
            if blob.returncode != 0 or len(blob.stdout) > MAX_DOCUMENT_BYTES:
                continue
            revision = _revision(path, commit[:12], blob.stdout)
            revisions.append(revision)
            file_entries.append(
                {
                    "commit": commit,
                    "revision_id": revision.revision_id,
                    "sha256": revision.digest,
                    "bytes": len(blob.stdout),
                    "tokens": len(revision.tokens),
                }
            )
        if file_entries:
            provenance["files"][path] = file_entries
    if not revisions:
        raise RuntimeError("no BIP history available; check the clone")
    active = _active_keys(revisions)
    return Corpus(
        name="bips",
        revisions=tuple(revisions),
        active=active,
        queries=_queries(revisions, active, 20261203),
        provenance=provenance,
    )


def fixture_corpus() -> Corpus:
    path = ROOT / "fixtures" / "demo.jsonl"
    revisions: list[Revision] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        revisions.append(
            _revision(record["document_id"], record["revision_id"], record["source"].encode("utf-8"))
        )
    active = _active_keys(revisions)
    return Corpus(
        name="fixture",
        revisions=tuple(revisions),
        active=active,
        queries=_queries(revisions, active, 20261203),
        provenance={"kind": "fixture", "path": str(path.relative_to(ROOT))},
    )


def load(name: str) -> Corpus:
    if name == "real_git":
        return git_corpus()
    if name == "bips":
        return bips_corpus()
    if name == "fixture":
        return fixture_corpus()
    if name.startswith("synthetic_"):
        return synthetic_corpus(name[len("synthetic_") :])
    raise ValueError(f"unknown corpus {name!r}")


def describe(corpus: Corpus) -> dict:
    return {
        "name": corpus.name,
        "revisions": len(corpus.revisions),
        "documents": len({revision.document_id for revision in corpus.revisions}),
        "active": len(corpus.active),
        "queries": len(corpus.queries),
        "tokens": sum(len(revision.tokens) for revision in corpus.revisions),
        "source_bytes": sum(len(revision.source) for revision in corpus.revisions),
        "provenance": corpus.provenance,
    }
