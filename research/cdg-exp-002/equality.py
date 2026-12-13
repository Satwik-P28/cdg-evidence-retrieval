#!/usr/bin/env python3
"""CDG-EXP-002, step 1: prove the candidate tokenizer is token-identical.

Nothing is timed here.  The script fails (non-zero exit) if any of these is not
exactly zero mismatches:

* token **text** and token **id** sequences of all corpus revisions
  (documents, 30 revisions, through the store's own vocabulary index);
* token **text** and token **id** sequences of all queries (61 phrases);
* the oracle check on counts and byte spans, run twice: once on an engine using
  the default tokenizer, once on an engine using the candidate through the
  ``phrase_tokenizer`` flag.

The corpus is the committed CDG-EXP-001 corpus, copied byte-identically, and is
checked against its own manifest digests before it is used.

Usage:
    python research/cdg-exp-002/equality.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

import cdg.oracle as oracle  # noqa: E402
from cdg import Engine, Scope, tokenizer  # noqa: E402
from cdg import tokenizer_fast  # noqa: E402
from corpus import Corpus, Revision, _active_keys  # noqa: E402
from load_corpus import load_corpus  # noqa: E402

DATA = HERE / "data"
OUT = HERE / "results" / "equality.json"


def build_store(root: Path, corpus: Corpus, tokenize_phrase=None) -> tuple[Engine, int, float]:
    started = time.perf_counter_ns()
    engine = Engine(
        root,
        write=True,
        source_mode="cdc",
        source_frame_size=4096,
        phrase_tokenizer=tokenize_phrase,
    )
    for revision in corpus.revisions:
        engine.add_revision(revision.document_id, revision.revision_id, revision.source)
    generation = engine.commit_generation()
    return engine, generation, (time.perf_counter_ns() - started) / 1e6


def oracle_check(engine: Engine, corpus: Corpus, generation: int) -> dict:
    """The CDG-FB-003 exactness check: per-document counts and byte spans."""

    queries = list(corpus.queries)
    active = corpus.active_revisions
    active_keys = set(corpus.active)
    active_tokens = {revision.key: revision.tokens for revision in active}
    active_source = {revision.key: revision.source for revision in active}
    count_failures = []
    span_failures = []
    checked = 0
    for phrase in queries:
        phrase_tokens = tokenizer.tokenize_phrase(phrase)
        result = engine.count_phrase(phrase, Scope.active())
        got = {(entry.document_id, entry.revision_id): entry.count for entry in result.entries}
        expected = {
            key: oracle.count_occurrences(tokens, phrase_tokens)
            for key, tokens in active_tokens.items()
            if key in active_keys
        }
        expected = {key: value for key, value in expected.items() if value}
        if got != expected:
            count_failures.append({"query": phrase, "got": got, "expected": expected})

        matches = engine.find_matches(phrase, Scope.active())
        got_spans = {
            (match.document_id, match.revision_id): tuple(sorted(match.byte_spans))
            for match in matches
            if match.byte_spans
        }
        expected_spans = {
            key: tuple(oracle.spans(tokenizer.tokenize(active_source[key]), phrase_tokens))
            for key in active_keys
        }
        expected_spans = {key: value for key, value in expected_spans.items() if value}
        if got_spans != expected_spans:
            span_failures.append({"query": phrase})
        checked += 1
    return {
        "queries_checked": checked,
        "count_failures": len(count_failures),
        "span_failures": len(span_failures),
        "failures": (count_failures + span_failures)[:3],
    }


def main() -> int:
    corpus, manifest = load_corpus(DATA)
    queries = list(corpus.queries)
    print(
        f"corpus: {len(corpus.revisions)} revisions, {len(corpus.active)} active documents, "
        f"{len(queries)} queries, digest-checked",
        file=sys.stderr,
    )

    with tempfile.TemporaryDirectory(prefix="cdg-exp002-eq-") as temporary:
        root = Path(temporary)

        default_engine, generation, build_ms = build_store(root, corpus)
        candidate_engine, candidate_generation, candidate_build_ms = build_store(
            root / "candidate", corpus, tokenizer_fast.tokenize_phrase
        )
        if generation != candidate_generation:
            raise SystemExit("two stores disagree on the generation id")
        if default_engine._vocab_list != candidate_engine._vocab_list:
            raise SystemExit("the two stores built different vocabularies")

        index = default_engine._vocab_index
        revision_rows = []
        revision_mismatches = 0
        for revision in corpus.revisions:
            default_tokens = tokenizer.token_texts(revision.source)
            candidate_tokens = tokenizer_fast.token_texts(revision.source)
            default_ids = tuple(index.get(token, -1) for token in default_tokens)
            candidate_ids = tuple(index.get(token, -1) for token in candidate_tokens)
            texts_equal = default_tokens == candidate_tokens
            ids_equal = default_ids == candidate_ids
            if not (texts_equal and ids_equal):
                revision_mismatches += 1
            revision_rows.append(
                {
                    "document_id": revision.document_id,
                    "revision_id": revision.revision_id,
                    "tokens": len(default_tokens),
                    "texts_equal": texts_equal,
                    "ids_equal": ids_equal,
                }
            )

        query_rows = []
        query_mismatches = 0
        for phrase in queries:
            default_tokens = tokenizer.tokenize_phrase(phrase)
            candidate_tokens = tokenizer_fast.tokenize_phrase(phrase)
            default_ids = tuple(index.get(token, -1) for token in default_tokens)
            candidate_ids = tuple(index.get(token, -1) for token in candidate_tokens)
            texts_equal = default_tokens == candidate_tokens
            ids_equal = default_ids == candidate_ids
            if not (texts_equal and ids_equal):
                query_mismatches += 1
            query_rows.append(
                {
                    "query": phrase,
                    "tokens": len(default_tokens),
                    "ids": list(default_ids),
                    "texts_equal": texts_equal,
                    "ids_equal": ids_equal,
                }
            )

        # The flag must reach the same measurement inside the engine, not only in
        # the module-level call used above.
        engine_phrase_mismatches = 0
        for phrase in queries:
            _tokens, default_ids = default_engine._phrase(phrase)
            _tokens2, candidate_ids = candidate_engine._phrase(phrase)
            if tuple(default_ids) != tuple(candidate_ids):
                engine_phrase_mismatches += 1

        default_oracle = oracle_check(default_engine, corpus, generation)
        candidate_oracle = oracle_check(candidate_engine, corpus, candidate_generation)

        # Byte-span equality of the two engines, query by query.
        span_mismatches = 0
        for phrase in queries:
            left = {
                (match.document_id, match.revision_id): tuple(sorted(match.byte_spans))
                for match in default_engine.find_matches(phrase, Scope.active())
            }
            right = {
                (match.document_id, match.revision_id): tuple(sorted(match.byte_spans))
                for match in candidate_engine.find_matches(phrase, Scope.active())
            }
            if left != right:
                span_mismatches += 1

    result = {
        "corpus": {
            "corpus_file_sha256": manifest["corpus_file_sha256"],
            "revisions_sha256": manifest["revisions_sha256"],
            "revisions": len(corpus.revisions),
            "queries": len(queries),
            "tokens_total": sum(len(revision.tokens) for revision in corpus.revisions),
        },
        "revisions": {
            "checked": len(revision_rows),
            "mismatches": revision_mismatches,
            "rows": revision_rows,
        },
        "queries": {
            "checked": len(query_rows),
            "mismatches": query_mismatches,
            "rows": query_rows,
        },
        "engine_phrase_token_ids": {
            "checked": len(queries),
            "mismatches": engine_phrase_mismatches,
        },
        "find_matches_byte_spans": {
            "checked": len(queries),
            "mismatches": span_mismatches,
        },
        "oracle_default_tokenizer": default_oracle,
        "oracle_candidate_tokenizer": candidate_oracle,
        "build_ms_default": build_ms,
        "build_ms_candidate": candidate_build_ms,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    ok = (
        revision_mismatches == 0
        and query_mismatches == 0
        and engine_phrase_mismatches == 0
        and span_mismatches == 0
        and default_oracle["count_failures"] == 0
        and default_oracle["span_failures"] == 0
        and candidate_oracle["count_failures"] == 0
        and candidate_oracle["span_failures"] == 0
        and default_oracle["queries_checked"] == len(queries)
        and candidate_oracle["queries_checked"] == len(queries)
    )
    print(
        f"revisions {len(revision_rows)}/{len(revision_rows)} ids, "
        f"queries {len(query_rows)}/{len(query_rows)} ids, "
        f"engine phrase ids {len(queries) - engine_phrase_mismatches}/{len(queries)}, "
        f"oracle default {len(queries) - default_oracle['count_failures']}/{len(queries)} "
        f"spans {len(queries) - default_oracle['span_failures']}/{len(queries)}, "
        f"oracle candidate {len(queries) - candidate_oracle['count_failures']}/{len(queries)} "
        f"spans {len(queries) - candidate_oracle['span_failures']}/{len(queries)}",
        file=sys.stderr,
    )
    print("EQUAL" if ok else "MISMATCH", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
