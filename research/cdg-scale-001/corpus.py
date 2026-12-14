"""Deterministic synthetic corpora for CDG-SCALE-001.

This module does not read or reuse the CDG-EXP-001 survey corpus.  It builds
corpora for the three scale sizes from a seeded PRNG and a fixed syllable table:

* a vocabulary of 2,000 synthetic words, drawn once;
* 600-word revisions (about 4,100 source bytes) with a Zipf-like rank weight;
* 10 revisions per document, each revision a partial rewrite of the previous
  text, so a store of N frames holds N/10 documents;
* 61 queries taken from the corpus itself, so every query has matches.

The generator is a pure function of ``frames`` and ``SEED``; two runs with the
same size produce byte-identical sources.
"""

from __future__ import annotations

import random

SEED = 20261214
VOCAB_SIZE = 2_000
REVISIONS_PER_DOCUMENT = 10
WORDS_PER_REVISION = 600

SYLLABLES = (
    "ka", "lo", "mi", "ru", "ten", "sa", "vor", "ni", "pel", "da",
    "zu", "rin", "mo", "tal", "bes", "qui", "nor", "la", "tis", "gran",
    "cho", "mer", "vix", "sol", "dra", "wen", "phy", "tor", "lum", "bra",
)


def vocabulary() -> tuple[str, ...]:
    """2,000 distinct words, in a fixed order, from the syllable table."""
    words: list[str] = []
    seen: set[str] = set()
    for first in SYLLABLES:
        for second in SYLLABLES:
            word = first + second
            if word not in seen:
                seen.add(word)
                words.append(word)
    for first in SYLLABLES:
        for second in SYLLABLES:
            for third in SYLLABLES:
                if len(words) >= VOCAB_SIZE:
                    return tuple(words)
                word = first + second + third
                if word not in seen:
                    seen.add(word)
                    words.append(word)
    return tuple(words[:VOCAB_SIZE])


def _weights() -> tuple[float, ...]:
    """Zipf-like rank weight, so token frequency is skewed as in text."""
    return tuple(1.0 / (rank + 1) for rank in range(VOCAB_SIZE))


def _revision_text(rng: random.Random, base: list[str], revision: int) -> list[str]:
    """Base text with every ninth word (offset by revision) replaced."""
    if revision == 0:
        return list(base)
    words = list(base)
    for index in range(revision, len(words), 9):
        words[index] = rng.choice(_WORDS)
    return words


def _queries(rng: random.Random, first_document: list[str]) -> tuple[str, ...]:
    """41 distinct single words, 12 distinct two-word spans, 8 three-word spans."""
    phrases: list[str] = []
    seen: set[str] = set()

    def add(phrase: str) -> bool:
        if phrase in seen:
            return False
        seen.add(phrase)
        phrases.append(phrase)
        return True

    def fill(target: int, draw) -> None:
        attempts = 0
        while len(phrases) < target:
            attempts += 1
            if attempts > 10_000:
                raise RuntimeError("cannot draw enough distinct queries")
            draw()

    fill(41, lambda: add(rng.choices(_WORDS, cum_weights=_CUMULATIVE, k=1)[0]))
    fill(
        53,
        lambda: add(" ".join(first_document[rng.randrange(0, len(first_document) - 1) :][:2])),
    )
    fill(
        61,
        lambda: add(" ".join(first_document[rng.randrange(0, len(first_document) - 2) :][:3])),
    )
    return tuple(phrases)


_WORDS = vocabulary()
_CUMULATIVE: list[float] = []
_running = 0.0
for _weight in _weights():
    _running += _weight
    _CUMULATIVE.append(_running)


def build(frames: int) -> dict:
    """Build the corpus of ``frames`` frames.  Raises if a size is invalid."""
    if frames % REVISIONS_PER_DOCUMENT:
        raise ValueError("frames must be a multiple of 10")
    documents = frames // REVISIONS_PER_DOCUMENT
    rng = random.Random(SEED)

    revisions: list[dict] = []
    for document in range(documents):
        document_rng = random.Random(SEED + 1_000_003 * (document + 1))
        base = document_rng.choices(
            _WORDS, cum_weights=_CUMULATIVE, k=WORDS_PER_REVISION
        )
        for revision in range(REVISIONS_PER_DOCUMENT):
            words = _revision_text(document_rng, base, revision)
            source = (" ".join(words) + "\n").encode("utf-8")
            revisions.append(
                {
                    "document_id": f"doc{document + 1:05d}",
                    "revision_id": f"rev{revision:02d}",
                    "source": source,
                }
            )

    sources = [item["source"] for item in revisions]
    if len(set(sources)) != len(sources):
        raise RuntimeError("generated sources are not distinct")

    first_document = revisions[0]["source"].decode("utf-8").split()
    queries = _queries(rng, first_document)
    if len(set(queries)) != len(queries):
        raise RuntimeError("generated queries are not distinct")

    return {
        "frames": frames,
        "documents": documents,
        "revisions": revisions,
        "queries": queries,
        "vocabulary_size": VOCAB_SIZE,
        "seed": SEED,
        "source_bytes_mean": sum(len(source) for source in sources) / len(sources),
    }
