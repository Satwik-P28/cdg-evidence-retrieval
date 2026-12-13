#!/usr/bin/env python3
"""Experiment harness: put either tokenizer on the engine's phrase step.

The engine has **no** switch for this.  The harness installs a per-instance
replacement for ``Engine._phrase`` that runs the engine's own guard sequence in
the engine's own order and differs only in which tokenizer it calls:

    isinstance check -> tokenize -> empty-token reject -> max-phrase-tokens
    check -> vocabulary-id tuple

`count_phrase`, `find_matches`, the query cache and receipts call
``self._phrase(phrase)``, so installing the replacement changes nothing else on
the path.  Both arms are installed the same way, so neither pays for the
indirection differently.

`equality.py` checks the replacement against the engine's own ``_phrase`` for
every query before a clock is read.
"""

from __future__ import annotations

from cdg.errors import InvalidQuery, ResourceLimitError


def phrase_step(engine, tokenize_phrase):
    """Build the replacement ``_phrase`` for ``engine`` and one tokenizer."""

    index = engine._vocab_index
    limit = engine._limits.max_phrase_tokens

    def step(phrase: str):
        if not isinstance(phrase, str):
            raise TypeError("phrase must be str")
        tokens = tokenize_phrase(phrase)
        if not tokens:
            raise InvalidQuery("phrase contains no token under the declared tokenizer")
        if len(tokens) > limit:
            raise ResourceLimitError(
                f"phrase has {len(tokens)} tokens, limit is {limit}"
            )
        return tokens, tuple(index.get(token, -1) for token in tokens)

    return step


def install(engine, tokenize_phrase):
    """Install the replacement on one engine instance and return it."""

    engine._phrase = phrase_step(engine, tokenize_phrase)
    return engine
