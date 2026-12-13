#!/usr/bin/env python3
"""CDG-EXP-002, step 1: prove the candidate tokenizer is token-identical.

Nothing is timed here.  The script fails (non-zero exit) if any of these is not
exactly zero mismatches:

* token **text** and token **id** sequences of all corpus revisions
  (documents, 30 revisions, through the store's own vocabulary index);
* token **text** and token **id** sequences of all queries (61 phrases);
* the harness replacement for ``Engine._phrase`` against the engine's own
  ``_phrase``, for both tokenizers, all 61 queries;
* the oracle check on counts and byte spans, run twice: once on a plain engine,
  once on an engine whose phrase step the harness has swapped to the candidate;
* ``find_matches`` byte spans, plain engine against the swapped engine;
* ``cdg/engine.py`` byte-identical to the base commit, so the default path is
  unchanged by this experiment.

The corpus is the committed CDG-EXP-001 corpus, copied byte-identically, and is
checked against its own manifest digests before it is used.

Usage:
    python research/cdg-exp-002/equality.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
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
from harness import install  # noqa: E402
from load_corpus import load_corpus  # noqa: E402

DATA = HERE / "data"
OUT = HERE / "results" / "equality.json"
BASE_COMMIT = "000b276847fecc9d7f82fe0c10f170e776eee028"


def open_engine(root: Path, corpus, install_tokenizer=None) -> tuple[Engine, int, float]:
    started = time.perf_counter_ns()
    engine = Engine(root, write=True, source_mode="cdc", source_frame_size=4096)
    for revision in corpus.revisions:
        engine.add_revision(revision.document_id, revision.revision_id, revision.source)
    generation = engine.commit_generation()
    build_ms = (time.perf_counter_ns() - started) / 1e6
    if install_tokenizer is not None:
        install(engine, install_tokenizer)
    return engine, generation, build_ms


def oracle_check(engine: Engine, corpus) -> dict:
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


def engine_source_check() -> dict:
    """The engine file must be the base commit's file, byte for byte."""

    base = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{BASE_COMMIT}:cdg/engine.py"],
        check=True,
        capture_output=True,
    ).stdout
    current = (ROOT / "cdg" / "engine.py").read_bytes()
    return {
        "base_commit": BASE_COMMIT,
        "base_sha256": hashlib.sha256(base).hexdigest(),
        "current_sha256": hashlib.sha256(current).hexdigest(),
        "identical": base == current,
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
        plain, generation, build_ms = open_engine(root, corpus)
        candidate, candidate_generation, candidate_build_ms = open_engine(
            root / "candidate", corpus, tokenizer_fast.tokenize_phrase
        )
        if generation != candidate_generation:
            raise SystemExit("two stores disagree on the generation id")
        if plain._vocab_list != candidate._vocab_list:
            raise SystemExit("the two stores built different vocabularies")

        index = plain._vocab_index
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

        # The harness replacement must reproduce the engine's own ``_phrase``
        # exactly, for both tokenizers, before it is used to time anything.
        replica_mismatches = {"default": 0, "candidate": 0}
        reference = Engine(root, write=False, source_mode="cdc")
        for name, function in (
            ("default", tokenizer.tokenize_phrase),
            ("candidate", tokenizer_fast.tokenize_phrase),
        ):
            probe = install(Engine(root, write=False, source_mode="cdc"), function)
            for phrase in queries:
                if probe._phrase(phrase) != reference._phrase(phrase):
                    replica_mismatches[name] += 1
            probe.close()
        reference.close()

        plain_oracle = oracle_check(plain, corpus)
        candidate_oracle = oracle_check(candidate, corpus)

        span_mismatches = 0
        for phrase in queries:
            left = {
                (match.document_id, match.revision_id): tuple(sorted(match.byte_spans))
                for match in plain.find_matches(phrase, Scope.active())
            }
            right = {
                (match.document_id, match.revision_id): tuple(sorted(match.byte_spans))
                for match in candidate.find_matches(phrase, Scope.active())
            }
            if left != right:
                span_mismatches += 1

    engine_source = engine_source_check()

    result = {
        "corpus": {
            "corpus_file_sha256": manifest["corpus_file_sha256"],
            "revisions_sha256": manifest["revisions_sha256"],
            "revisions": len(corpus.revisions),
            "queries": len(queries),
            "tokens_total": sum(len(revision.tokens) for revision in corpus.revisions),
        },
        "engine_source": engine_source,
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
        "harness_phrase_replica": {
            "checked": len(queries),
            "mismatches": replica_mismatches,
        },
        "find_matches_byte_spans": {
            "checked": len(queries),
            "mismatches": span_mismatches,
        },
        "oracle_plain_engine": plain_oracle,
        "oracle_candidate_via_harness": candidate_oracle,
        "build_ms_plain": build_ms,
        "build_ms_candidate": candidate_build_ms,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    ok = (
        revision_mismatches == 0
        and query_mismatches == 0
        and replica_mismatches["default"] == 0
        and replica_mismatches["candidate"] == 0
        and span_mismatches == 0
        and plain_oracle["count_failures"] == 0
        and plain_oracle["span_failures"] == 0
        and candidate_oracle["count_failures"] == 0
        and candidate_oracle["span_failures"] == 0
        and plain_oracle["queries_checked"] == len(queries)
        and candidate_oracle["queries_checked"] == len(queries)
        and engine_source["identical"]
    )
    print(
        f"revisions {len(revision_rows)}/{len(revision_rows)} ids, "
        f"queries {len(query_rows)}/{len(query_rows)} ids, "
        f"harness replica default {len(queries) - replica_mismatches['default']}/{len(queries)} "
        f"candidate {len(queries) - replica_mismatches['candidate']}/{len(queries)}, "
        f"oracle plain {len(queries) - plain_oracle['count_failures']}/{len(queries)} "
        f"spans {len(queries) - plain_oracle['span_failures']}/{len(queries)}, "
        f"oracle candidate {len(queries) - candidate_oracle['count_failures']}/{len(queries)} "
        f"spans {len(queries) - candidate_oracle['span_failures']}/{len(queries)}, "
        f"engine.py identical to base {engine_source['identical']}",
        file=sys.stderr,
    )
    print("EQUAL" if ok else "MISMATCH", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
