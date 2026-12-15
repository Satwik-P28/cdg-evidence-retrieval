"""Deterministic synthetic corpora for CDG-COST-002.

A *graded frame-size family*: the same generator, the same 2,000-word synthetic
vocabulary and the same Zipf-like rank weights as the earlier synthetic corpora,
with the number of words per revision swept over one order of magnitude per step.
Each size class therefore produces frames of a different size but of the same
token structure.

This module reads no earlier corpus.  It is a pure function of the class table
and ``SEED``; two runs with the same arguments produce byte-identical sources.

Classes are named by their words-per-revision ladder, not by their byte size:
the reported frame bytes are measured, never assumed.
"""

from __future__ import annotations

import random

SEED = 20261215
VOCAB_SIZE = 2_000
REVISIONS_PER_DOCUMENT = 2
DOCUMENTS_PER_CLASS = 3

# Words per revision for each size class.  Chosen so the measured frame bytes
# span roughly two orders of magnitude; PILOT.md records the bytes each one
# produced before the protocol was frozen.
CLASSES = (
    ("S1", 250),
    ("S2", 1_000),
    ("S3", 4_000),
    ("S4", 16_000),
    ("S5", 64_000),
)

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


_WORDS = vocabulary()
_CUMULATIVE: list[float] = []
_running = 0.0
for _index in range(VOCAB_SIZE):
    _running += 1.0 / (_index + 1)
    _CUMULATIVE.append(_running)


def _rewrite(rng: random.Random, base: list[str], revision: int) -> list[str]:
    """Base text with every seventh word (offset by revision) replaced."""
    if revision == 0:
        return list(base)
    words = list(base)
    for index in range(revision, len(words), 7):
        words[index] = rng.choice(_WORDS)
    return words


def build_class(name: str, words: int) -> dict:
    """Build one size class: ``DOCUMENTS_PER_CLASS`` documents, 2 revisions each."""
    revisions: list[dict] = []
    for document in range(DOCUMENTS_PER_CLASS):
        document_rng = random.Random(SEED + 1_000_003 * (document + 1) + words)
        base = document_rng.choices(_WORDS, cum_weights=_CUMULATIVE, k=words)
        for revision in range(REVISIONS_PER_DOCUMENT):
            text = _rewrite(document_rng, base, revision)
            revisions.append(
                {
                    "class": name,
                    "document_id": f"{name.lower()}doc{document + 1:02d}",
                    "revision_id": f"rev{revision:02d}",
                    "source": (" ".join(text) + "\n").encode("utf-8"),
                }
            )
    sources = [item["source"] for item in revisions]
    if len(set(sources)) != len(sources):
        raise RuntimeError("generated sources are not distinct")
    return {
        "class": name,
        "words_per_revision": words,
        "documents": DOCUMENTS_PER_CLASS,
        "revisions_per_document": REVISIONS_PER_DOCUMENT,
        "revisions": revisions,
        "source_bytes_mean": sum(len(source) for source in sources) / len(sources),
        "vocabulary_size": VOCAB_SIZE,
        "seed": SEED,
    }


def build() -> dict:
    return {"classes": [build_class(name, words) for name, words in CLASSES]}
