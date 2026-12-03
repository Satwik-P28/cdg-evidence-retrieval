"""Shared helpers for the integrated test suite.

Nothing here derives an expected answer from the candidate implementation: the
expected values always come from :mod:`cdg.oracle` or from a literal in the
test.  Witnesses are written to the campaign counterexample directory so a
failure is preserved instead of being deleted after a fix.
"""

from __future__ import annotations

import json
import random
import shutil
import tempfile
import time
from pathlib import Path
from typing import Iterable, Sequence

import cdg.oracle as oracle
from cdg import Engine

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / "research" / "campaigns" / "freebuff-cdg-001" / "counterexamples"


class EngineCase:
    """Temporary engine root with deterministic cleanup."""

    def __init__(self, prefix: str = "cdg-test-"):
        self.directory = Path(tempfile.mkdtemp(prefix=prefix))
        self.root = self.directory / "engine"

    def cleanup(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)


def tokens_source(tokens: Sequence[str]) -> bytes:
    return " ".join(tokens).encode("utf-8")


def build_engine(root: Path, revisions: Iterable[tuple[str, str, bytes]], *, shared: bool = False) -> Engine:
    engine = Engine(root, write=True, shared_index=shared)
    for document_id, revision_id, source in revisions:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    return engine


def random_tokens(rng: random.Random, alphabet: str = "abc", max_length: int = 12) -> list[str]:
    return [rng.choice(alphabet) for _ in range(rng.randrange(max_length + 1))]


def edit_sequence(rng: random.Random, base: Sequence[str], alphabet: str = "abc") -> list[str]:
    """A revision of ``base`` with a small random edit (never an oracle call)."""
    tokens = list(base)
    operation = rng.choice(("insert", "delete", "replace", "append", "delete_range"))
    if operation == "insert" and tokens:
        at = rng.randrange(len(tokens) + 1)
        tokens[at:at] = [rng.choice(alphabet)]
    elif operation == "delete" and tokens:
        del tokens[rng.randrange(len(tokens))]
    elif operation == "replace" and tokens:
        tokens[rng.randrange(len(tokens))] = rng.choice(alphabet)
    elif operation == "delete_range" and len(tokens) > 2:
        at = rng.randrange(len(tokens) - 1)
        del tokens[at : at + rng.randrange(1, 3)]
    else:
        tokens.extend(rng.choice(alphabet) for _ in range(rng.randrange(1, 4)))
    return tokens


def phrase_of(tokens: Sequence[str], length: int) -> str:
    start = 0
    if len(tokens) > length:
        start = 0
    return " ".join(tokens[start : start + length]) if tokens else "x"


def write_witness(payload: dict, directory: Path | None = None) -> Path:
    target = Path(directory) if directory is not None else CAMPAIGN
    target.mkdir(parents=True, exist_ok=True)
    name = f"witness-{int(time.time() * 1e6)}-{payload.get('seed', 0)}.json"
    path = target / name
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def oracle_count(tokens: Sequence[str], phrase: Sequence[str]) -> int:
    return oracle.count_occurrences(tokens, phrase)


def span_bytes_exact(source: bytes, phrase: str, spans: Sequence[tuple[int, int]]) -> bool:
    """Every span must delimit bytes that re-tokenize to exactly the phrase."""
    expected = oracle.tokenize_reference(phrase.encode("utf-8"))
    for start, end in spans:
        if not (0 <= start < end <= len(source)):
            return False
        if oracle.tokenize_reference(source[start:end]) != expected:
            return False
    return True
