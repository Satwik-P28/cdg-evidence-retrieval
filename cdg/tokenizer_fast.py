"""Opt-in faster phrase tokenizer, token-identical to ``cdg-word-v1``.

**Experiment module, not part of the engine.**  Nothing in ``cdg`` imports this
module and the engine has no switch for it.  It is reached only from the
CDG-EXP-002 harness (``research/cdg-exp-002/harness.py``), which installs it on
one engine instance for a measurement.  CDG-EXP-002 measured it at 1.188x on the
paired ``count_phrase`` ratio, under the 1.25x bar, so it stays out of the
production path.

The rule is the same one :mod:`cdg.tokenizer` implements:

1. the text is decoded as strict UTF-8;
2. a word run is a maximal run of code points in ``WORD_CATEGORIES``;
3. the token identity is ``NFKC(run).casefold()``.

Only the run scan changes: instead of a per-character Python loop that calls
:func:`unicodedata.category` for every character, the input is translated with a
C-level ``str.translate`` that maps each non-word code point of the *input* to a
space, then split with ``str.split``.  Characters absent from the translate
table are copied unchanged, so word code points need no entry.  The category of
a code point is looked up once and cached in ``_CATEGORY``.

Two costs move instead of disappearing: the translate table is built per call
from the distinct characters of the input, and ``_CATEGORY`` grows with the
distinct characters seen.
"""

from __future__ import annotations

import unicodedata

from cdg.errors import TokenizationError
from cdg.tokenizer import WORD_CATEGORIES

TOKENIZER_ID = "cdg-word-v1"

_CATEGORY: dict[str, bool] = {}
_CATEGORY_LIMIT = 65_536


def _is_word(ch: str) -> bool:
    value = _CATEGORY.get(ch)
    if value is None:
        value = unicodedata.category(ch) in WORD_CATEGORIES
        if len(_CATEGORY) >= _CATEGORY_LIMIT:
            _CATEGORY.clear()
        _CATEGORY[ch] = value
    return value


def _tokens(text: str) -> tuple[str, ...]:
    separators = {ord(ch): " " for ch in set(text) if not _is_word(ch)}
    return tuple(
        unicodedata.normalize("NFKC", run).casefold()
        for run in text.translate(separators).split()
    )


def tokenize_phrase(phrase: str) -> tuple[str, ...]:
    """Map a phrase to its token identity sequence.

    Byte-for-byte the contract of :func:`cdg.tokenizer.tokenize_phrase`: the
    phrase is encoded then decoded as strict UTF-8 first, so a lone surrogate
    raises ``UnicodeEncodeError`` at the same point as the default path.
    """

    if not isinstance(phrase, str):
        raise TypeError("phrase must be str")
    return _tokens(phrase.encode("utf-8").decode("utf-8"))


def token_texts(source: bytes) -> tuple[str, ...]:
    """Token identities of a document source; same errors as the default path."""

    if not isinstance(source, (bytes, bytearray, memoryview)):
        raise TypeError("source must be bytes-like")
    raw = bytes(source)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise TokenizationError(
            f"source is not valid UTF-8 at byte {exc.start}: {exc.reason}"
        ) from exc
    return _tokens(text)


def cache_entries() -> int:
    """Number of cached code-point categories (the only table this module builds)."""

    return len(_CATEGORY)
