"""Deterministic tokenizer with exact source-byte spans.

Tokenizer version ``cdg-word-v1``
--------------------------------
1. The source is decoded as strict UTF-8.  Invalid bytes raise
   :class:`~cdg.errors.TokenizationError`; the engine never silently replaces
   them.
2. A *word run* is a maximal run of Unicode code points whose general category
   is a letter, a digit, a combining mark or a connector punctuation
   (``_`` and friends).  Marks are included so that a decomposed ``e`` +
   combining acute stays one token instead of being split.
3. The token identity is ``NFKC(run).casefold()``.  Normalization therefore can
   collide two different source runs into one token; that is a declared
   property of the tokenizer, not an accident, and source bytes are never
   rewritten.
4. Every token records the half-open byte interval of the *original* source
   bytes that produced it.  Spans are computed while decoding, so multibyte
   UTF-8 never shifts them.

The fingerprint includes the Unicode database version, because a Python or
Unicode upgrade can change categories and therefore token identity; a store
built under a different fingerprint is rejected rather than silently
re-tokenized.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from .errors import TokenizationError

TOKENIZER_ID = "cdg-word-v1"

WORD_CATEGORIES = frozenset(
    {
        "Lu",
        "Ll",
        "Lt",
        "Lm",
        "Lo",
        "Nd",
        "Nl",
        "No",
        "Mn",
        "Mc",
        "Me",
        "Pc",
    }
)

_BYTE_LEN_CACHE: dict[str, int] = {}


@dataclass(frozen=True, slots=True)
class Token:
    """One token with its normalized identity and exact source-byte span."""

    text: str
    start: int
    end: int


def fingerprint() -> str:
    """Stable tokenizer identity stored in every manifest."""
    return f"{TOKENIZER_ID}/unicode-{unicodedata.unidata_version}"


def is_word_char(ch: str) -> bool:
    return unicodedata.category(ch) in WORD_CATEGORIES


def _byte_len(ch: str) -> int:
    value = _BYTE_LEN_CACHE.get(ch)
    if value is None:
        value = len(ch.encode("utf-8"))
        _BYTE_LEN_CACHE[ch] = value
    return value


def _normalize(run: str) -> str:
    return unicodedata.normalize("NFKC", run).casefold()


def tokenize(source: bytes) -> tuple[Token, ...]:
    """Tokenize ``source`` into tokens with exact byte spans.

    Empty input and input made only of separators both produce ``()``.
    """

    if not isinstance(source, (bytes, bytearray, memoryview)):
        raise TypeError("source must be bytes-like")
    raw = bytes(source)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise TokenizationError(
            f"source is not valid UTF-8 at byte {exc.start}: {exc.reason}"
        ) from exc

    tokens: list[Token] = []
    char_index = 0
    byte_offset = 0
    length = len(text)
    while char_index < length:
        ch = text[char_index]
        if is_word_char(ch):
            run_end = char_index + 1
            while run_end < length and is_word_char(text[run_end]):
                run_end += 1
            run = text[char_index:run_end]
            start = byte_offset
            for run_char in run:
                byte_offset += _byte_len(run_char)
            tokens.append(Token(_normalize(run), start, byte_offset))
            char_index = run_end
        else:
            byte_offset += _byte_len(ch)
            char_index += 1
    return tuple(tokens)


def token_texts(source: bytes) -> tuple[str, ...]:
    """Token identities only; used by phrase queries and the oracle harness."""
    return tuple(token.text for token in tokenize(source))


def tokenize_phrase(phrase: str) -> tuple[str, ...]:
    """Map a phrase to the exact token identity sequence a document must match.

    Punctuation and whitespace are separators, exactly as in documents.  A
    phrase that contains no token is outside the contract; callers reject it
    rather than inventing an empty-phrase answer.
    """

    if not isinstance(phrase, str):
        raise TypeError("phrase must be str")
    return token_texts(phrase.encode("utf-8"))
