"""Independent brute-force oracle.

This module deliberately shares *nothing* with the candidate retrieval path: no
positional decoder, no gap codec, no endpoint arithmetic, no query planner.  It
answers phrase questions by looking at every start position of the token
sequence, which is the definition in the query contract:

    count(T, P) = |{ i : T[i : i + len(P)] == P }|

The oracle's tokenizer is a second, independently written implementation of the
declared ``cdg-word-v1`` rules.  It exists so that tokenization itself can be
differentially checked; it is not used by the engine.
"""

from __future__ import annotations

import unicodedata
from typing import Sequence

from .errors import InvalidQuery

_WORD_CATEGORIES = frozenset(
    {"Lu", "Ll", "Lt", "Lm", "Lo", "Nd", "Nl", "No", "Mn", "Mc", "Me", "Pc"}
)


def count_occurrences(tokens: Sequence[str], phrase: Sequence[str]) -> int:
    """Number of (possibly overlapping) occurrences of ``phrase`` in ``tokens``."""
    m = len(phrase)
    if m == 0:
        raise InvalidQuery("empty phrase has no defined occurrence count")
    n = len(tokens)
    if m > n:
        return 0
    count = 0
    for start in range(n - m + 1):
        matched = True
        for offset in range(m):
            if tokens[start + offset] != phrase[offset]:
                matched = False
                break
        if matched:
            count += 1
    return count


def occurrence_starts(tokens: Sequence[str], phrase: Sequence[str]) -> list[int]:
    """Every start position of an occurrence, ascending; overlaps included."""
    m = len(phrase)
    if m == 0:
        raise InvalidQuery("empty phrase has no defined occurrence list")
    n = len(tokens)
    starts: list[int] = []
    for start in range(max(0, n - m + 1)):
        for offset in range(m):
            if tokens[start + offset] != phrase[offset]:
                break
        else:
            starts.append(start)
    return starts


def tokenize_reference(source: bytes) -> tuple[str, ...]:
    """Second implementation of ``cdg-word-v1`` used only for cross-checking.

    Written as a direct character scan with an explicit byte cursor instead of
    the production run scanner.  Raises ``UnicodeDecodeError`` on invalid UTF-8
    so tests can distinguish tokenizer bugs from encoding policy.
    """
    text = source.decode("utf-8")
    tokens: list[str] = []
    run: list[str] = []
    for ch in text:
        if unicodedata.category(ch) in _WORD_CATEGORIES:
            run.append(ch)
        elif run:
            tokens.append(unicodedata.normalize("NFKC", "".join(run)).casefold())
            run = []
    if run:
        tokens.append(unicodedata.normalize("NFKC", "".join(run)).casefold())
    return tuple(tokens)


def count_source_occurrences(source: bytes, phrase: str) -> int:
    """End-to-end oracle: independent tokenizer + brute force count."""
    return count_occurrences(tokenize_reference(source), tokenize_reference(phrase.encode("utf-8")))


def spans(tokens: Sequence[object], phrase: Sequence[str]) -> list[tuple[int, int]]:
    """Exact byte spans of every occurrence from ``(text, start, end)`` tokens."""
    m = len(phrase)
    if m == 0:
        raise InvalidQuery("empty phrase has no defined spans")
    out: list[tuple[int, int]] = []
    n = len(tokens)
    for start in range(max(0, n - m + 1)):
        for offset in range(m):
            if getattr(tokens[start + offset], "text") != phrase[offset]:
                break
        else:
            out.append(
                (
                    getattr(tokens[start], "start"),
                    getattr(tokens[start + m - 1], "end"),
                )
            )
    return out
