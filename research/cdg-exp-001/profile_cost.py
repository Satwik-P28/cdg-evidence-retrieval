#!/usr/bin/env python3
"""Decompose the cost of the CDG-EXP-001 query path.

What is measured
----------------
The timed public call is exactly the one the CDG-FB-003 equivalent-baseline arm
uses (``benchmarks/integrated/equiv_arms.CDGEquivArm.count``)::

    engine.count_phrase(phrase, Scope.active())

on a positional (non-shared) store built with ``source_mode="cdc"``, with the
query cache and the shared index off.  The decomposition wraps that path in
place: the engine's own private methods are called in the same order, and each
call is timed with ``time.perf_counter_ns()``.  The reconstructed total is
checked against the unmodified ``count_phrase`` on the same workload, so the
instrumentation overhead is visible instead of hidden.

Segments
--------
``setup.phrase``        ``Engine._phrase``: phrase tokenization + vocabulary ids
``setup.scope``         ``Engine._select``: active-set selection and sort
``setup.result``        ``CountEntry``/``CountResult`` construction and the sum
``frame.fetch``         ``Engine._frame`` cache hit (dict lookup)
``decompress``          ``Engine._frame`` cache miss: file read + ``decode_frame``
``traverse``            posting-list lookup + per-token presence check + pivot
``count``               candidate-pivot scan with ``bisect_left`` (intersection)
``spans``               ``Engine._span_tuples`` byte-span reconstruction
``verify``              receipt issue and ``verify_receipt`` (only when requested)

Bytes
-----
``frame_byte_split`` walks the documented ``cdg-index/1`` layout and reports the
header, postings and span sections plus the trailing digest.  Sum equals the
blob length, so the split is exact by construction.

Usage
-----
    python3 research/cdg-exp-001/profile_cost.py            # full run
    python3 research/cdg-exp-001/profile_cost.py --blocks 5 --repeat 2
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import statistics
import sys
import tempfile
import time
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

import cdg.oracle as oracle  # noqa: E402
from cdg import Engine, Scope, tokenizer  # noqa: E402
from cdg.model import CountEntry, CountResult  # noqa: E402
from cdg.postings import MAGIC, decode_frame, read_uvarint  # noqa: E402
from corpus import Corpus, Revision, _active_keys  # noqa: E402

DATA = HERE / "data"
SEED = 20261203
NOW = time.perf_counter_ns


# ------------------------------------------------------------------ corpus


def load_corpus(data_dir: Path = DATA) -> tuple[Corpus, dict]:
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    raw = gzip.decompress((data_dir / manifest["corpus_file"]).read_bytes())
    if hashlib.sha256(raw).hexdigest() != manifest["revisions_sha256"]:
        raise RuntimeError("committed corpus digest does not match its manifest")
    revisions = []
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        source = row["source"].encode("utf-8")
        if hashlib.sha256(source).hexdigest() != row["sha256"]:
            raise RuntimeError(f"revision digest mismatch: {row['document_id']}/{row['revision_id']}")
        revisions.append(
            Revision(
                document_id=row["document_id"],
                revision_id=row["revision_id"],
                source=source,
                tokens=tokenizer.token_texts(source),
            )
        )
    corpus = Corpus(
        name="exp001_repo_docs",
        revisions=tuple(revisions),
        active=_active_keys(revisions),
        queries=tuple(manifest["queries"]),
        provenance={"kind": "committed", "pin": manifest["pin"]},
    )
    if len(corpus.active) != len(manifest["active"]):
        raise RuntimeError("active set differs from the committed manifest")
    return corpus, manifest


# ------------------------------------------------------------------ frame bytes


def frame_byte_split(blob: bytes) -> dict[str, int]:
    """Return exact byte counts per section of one ``cdg-index/1`` frame."""
    if not blob.startswith(MAGIC):
        raise ValueError("frame magic mismatch")
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(blob, offset)
    n_distinct, offset = read_uvarint(blob, offset)
    block_size, offset = read_uvarint(blob, offset)
    header = offset
    postings_start = offset
    for _ in range(n_distinct):
        _delta, offset = read_uvarint(blob, offset)
        n, offset = read_uvarint(blob, offset)
        if block_size:
            for block_start in range(0, n, block_size):
                _first, offset = read_uvarint(blob, offset)
                for _ in range(min(block_size, n - block_start) - 1):
                    _gap, offset = read_uvarint(blob, offset)
        else:
            for _ in range(n):
                _gap, offset = read_uvarint(blob, offset)
    postings = offset - postings_start
    spans_start = offset
    n_spans, offset = read_uvarint(blob, offset)
    for _ in range(n_spans):
        _start, offset = read_uvarint(blob, offset)
        _length, offset = read_uvarint(blob, offset)
    spans = offset - spans_start
    digest = len(blob) - offset
    if digest != 32:
        raise AssertionError(f"unexpected trailing byte count {digest}")
    if header + postings + spans + digest != len(blob):
        raise AssertionError("frame byte split does not close")
    return {
        "header": header,
        "postings": postings,
        "spans": spans,
        "digest": digest,
        "total": len(blob),
    }


# ------------------------------------------------------------------ split path


def split_traverse(frame, token_ids):
    """Traversal half of ``Engine._occurrences_from_positions`` (index lookup)."""
    lists = []
    for token_id in token_ids:
        positions = frame.positions.get(token_id)
        if not positions:
            return None
        lists.append(positions)
    if len(lists) == 1:
        return {"lists": lists, "pivot": None}
    pivot = min(range(len(lists)), key=lambda index: len(lists[index]))
    others = [(index - pivot, lists[index]) for index in range(len(lists)) if index != pivot]
    return {"lists": lists, "pivot": pivot, "others": others}


def split_count(state):
    """Counting half of ``Engine._occurrences_from_positions`` (intersection)."""
    if state is None:
        return []
    if state["pivot"] is None:
        return list(state["lists"][0])
    pivot = state["pivot"]
    starts = []
    others = state["others"]
    for position in state["lists"][pivot]:
        for shift, other in others:
            target = position + shift
            found = bisect_left(other, target)
            if found == len(other) or other[found] != target:
                break
        else:
            starts.append(position - pivot)
    return starts


# ------------------------------------------------------------------ helpers


def percentiles(values: list[int], points=(50, 95, 99)) -> dict[str, float]:
    ordered = sorted(values)
    out = {}
    for point in points:
        index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
        out[f"p{point}"] = ordered[index]
    return out


def block_stats(timings: list[int], block_totals: list[int], per_block: list[list[int]]) -> dict:
    block_p50 = [percentiles(block)["p50"] / 1000 for block in per_block]
    return {
        "queries": len(timings),
        "blocks": len(block_totals),
        "p50_us": percentiles(timings)["p50"] / 1000,
        "p95_us": percentiles(timings)["p95"] / 1000,
        "p99_us": percentiles(timings)["p99"] / 1000,
        "mean_us": statistics.fmean(timings) / 1000,
        "block_total_ms": [value / 1e6 for value in block_totals],
        "block_p50_us": block_p50,
        "block_p50_spread": (max(block_p50) / min(block_p50) if min(block_p50) else None),
        "block_total_spread": (
            max(block_totals) / min(block_totals) if min(block_totals) else None
        ),
    }


def query_orders(queries: list[str], blocks: int, seed: int) -> list[list[str]]:
    rng = random.Random(seed)
    orders = []
    for _ in range(blocks):
        order = list(queries)
        rng.shuffle(order)
        orders.append(order)
    return orders


def apply_segment(accumulator: dict[str, list[int]], name: str, started: int, per_query: dict) -> None:
    elapsed = NOW() - started
    accumulator[name].append(elapsed)
    per_query[name] = per_query.get(name, 0) + elapsed


# ------------------------------------------------------------------ measurements


def measure_public(engine, queries, orders, generation) -> dict:
    """The unmodified public path: ``count_phrase`` on the active scope."""
    timings: list[int] = []
    block_totals: list[int] = []
    per_block: list[list[int]] = []
    for order in orders:
        total = 0
        block: list[int] = []
        for phrase in order:
            started = NOW()
            engine.count_phrase(phrase, Scope.active())
            elapsed = NOW() - started
            timings.append(elapsed)
            block.append(elapsed)
            total += elapsed
        block_totals.append(total)
        per_block.append(block)
    return {"stats": block_stats(timings, block_totals, per_block), "raw_ns": timings}


def measure_segmented(engine, corpus, queries, orders, generation) -> dict:
    """The same path, replayed through the engine's own methods with segment timers."""
    scope = Scope.active()
    segments: dict[str, list[int]] = {
        "setup.phrase": [],
        "setup.scope": [],
        "frame.fetch": [],
        "traverse": [],
        "count": [],
        "setup.result": [],
    }
    timings: list[int] = []
    block_totals: list[int] = []
    per_block: list[list[int]] = []
    per_query: list[dict[str, int]] = []
    for order in orders:
        block_total = 0
        block: list[int] = []
        for phrase in order:
            query_start = NOW()
            this_query: dict[str, int] = {}
            started = NOW()
            tokens, token_ids = engine._phrase(phrase)
            apply_segment(segments, "setup.phrase", started, this_query)
            started = NOW()
            selected = engine._select(scope, generation)
            apply_segment(segments, "setup.scope", started, this_query)
            entries = []
            if not any(token_id < 0 for token_id in token_ids):
                for record in selected:
                    started = NOW()
                    frame = engine._frame(record)
                    apply_segment(segments, "frame.fetch", started, this_query)
                    started = NOW()
                    state = split_traverse(frame, token_ids)
                    apply_segment(segments, "traverse", started, this_query)
                    started = NOW()
                    starts = split_count(state)
                    apply_segment(segments, "count", started, this_query)
                    if starts:
                        entries.append(
                            CountEntry(
                                document_id=record["document_id"],
                                revision_id=record["revision_id"],
                                count=len(starts),
                            )
                        )
            started = NOW()
            total = sum(entry.count for entry in entries)
            result = CountResult(
                phrase=phrase,
                scope=scope.resolved(generation),
                generation=generation,
                total_count=total,
                entries=tuple(entries),
                receipt_id=None,
            )
            _ = result
            apply_segment(segments, "setup.result", started, this_query)
            per_query.append(this_query)
            elapsed = NOW() - query_start
            timings.append(elapsed)
            block.append(elapsed)
            block_total += elapsed
        block_totals.append(block_total)
        per_block.append(block)
    return {
        "stats": block_stats(timings, block_totals, per_block),
        "segments_ns": {name: values for name, values in segments.items()},
        "per_query_ns": per_query,
    }


def measure_decompression(engine, queries, orders, generation) -> dict:
    """Frame fetch with the frame cache cleared before every query.

    ``cold_fetch`` is the engine's own ``_frame`` on an empty cache (read plus
    decode plus digest check); ``read_bytes`` and ``decode`` split that same work
    into its two steps so decompression can be reported alone.
    """
    cache_hits: list[int] = []
    cache_miss: list[int] = []
    read_bytes_ns: list[int] = []
    decode_ns: list[int] = []
    decoded_bytes = 0
    scope = Scope.active()
    for order in orders:
        for phrase in order:
            _tokens, token_ids = engine._phrase(phrase)
            selected = engine._select(scope, generation)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in selected:
                digest = record["frame_sha256"]
                blob_path = engine.root / "frames" / digest[:2] / f"{digest}.bin"
                engine._frame_cache.clear()
                started = NOW()
                engine._frame(record)
                cache_miss.append(NOW() - started)
                started = NOW()
                raw = blob_path.read_bytes()
                read_bytes_ns.append(NOW() - started)
                started = NOW()
                decode_frame(raw, expected_sha256=digest, vocab_size=len(engine._vocab_list))
                decode_ns.append(NOW() - started)
                decoded_bytes += len(raw)
                started = NOW()
                engine._frame(record)
                cache_hits.append(NOW() - started)
    return {
        "cache_hit_ns": cache_hits,
        "cold_fetch_ns": cache_miss,
        "read_bytes_ns": read_bytes_ns,
        "decode_ns": decode_ns,
        "frame_bytes_decoded": decoded_bytes,
    }


def measure_decode_sanity(engine, repeats: int = 5) -> dict:
    """Independent decode timing on the largest frame, with no engine caching."""
    largest = max(engine._records.values(), key=lambda record: record["n_tokens"])
    digest = largest["frame_sha256"]
    path = engine.root / "frames" / digest[:2] / f"{digest}.bin"
    blob = path.read_bytes()
    decode_ns = []
    hash_ns = []
    for _ in range(repeats):
        started = NOW()
        hashlib.sha256(blob)
        hash_ns.append(NOW() - started)
        started = NOW()
        decode_frame(blob, expected_sha256=digest, vocab_size=len(engine._vocab_list))
        decode_ns.append(NOW() - started)
    return {
        "frame_bytes": len(blob),
        "frame_tokens": largest["n_tokens"],
        "decode_ns": decode_ns,
        "sha256_ns": hash_ns,
    }


def measure_spans(engine, queries, orders, generation) -> dict:
    """``find_matches``: the count work plus byte-span reconstruction."""
    total: list[int] = []
    span_only: list[int] = []
    scope = Scope.active()
    for order in orders:
        for phrase in order:
            started = NOW()
            matches = engine.find_matches(phrase, scope)
            total.append(NOW() - started)
            tokens = tokenizer.tokenize_phrase(phrase)
            if not all(token_id >= 0 for token_id in (engine._vocab_index.get(token, -1) for token in tokens)):
                continue
            token_ids = tuple(engine._vocab_index[token] for token in tokens)
            for record in engine._select(scope, generation):
                frame = engine._frame(record)
                starts = tuple(engine._occurrences_from_positions(frame, token_ids))
                started = NOW()
                engine._span_tuples(frame, starts, len(tokens))
                span_only.append(NOW() - started)
            _ = matches
    return {"total_ns": total, "span_only_ns": span_only}


def alternate_tokens(text: str) -> tuple[str, ...]:
    """Competing tokenizer: translate non-word characters to a space, then split.

    Run detection is a C-level ``str.translate`` plus ``str.split`` instead of a
    Python per-character loop.  The identity rule is unchanged (NFKC then
    casefold per run), so the tokens can be compared exactly.
    """
    import unicodedata

    table = {
        ord(char): (char if tokenizer.is_word_char(char) else " ")
        for char in set(text)
    }
    return tuple(
        unicodedata.normalize("NFKC", run).casefold()
        for run in text.translate(table).split()
    )


def measure_phrase_parts(engine, corpus, queries, orders) -> dict:
    """Split ``Engine._phrase`` and time a token-identical competitor.

    ``alternate_tokens`` is verified token-for-token against ``cdg.tokenizer`` on
    every corpus revision and every query before its clock is used; a mismatch
    aborts the run instead of producing a number for the wrong tokens.
    """
    mismatches = 0
    for revision in corpus.revisions:
        if alternate_tokens(revision.source.decode("utf-8")) != revision.tokens:
            mismatches += 1
    for phrase in queries:
        if alternate_tokens(phrase) != tokenizer.tokenize_phrase(phrase):
            mismatches += 1
    if mismatches:
        raise SystemExit(
            f"alternate tokenizer is not token-identical ({mismatches} mismatches); "
            "its timing would not be comparable"
        )

    tokenize_ns: list[int] = []
    vocab_ns: list[int] = []
    alt_ns: list[int] = []
    alt_vocab_ns: list[int] = []
    index = engine._vocab_index
    for order in orders:
        for phrase in order:
            started = NOW()
            tokens = tokenizer.tokenize_phrase(phrase)
            tokenize_ns.append(NOW() - started)
            started = NOW()
            tuple(index.get(token, -1) for token in tokens)
            vocab_ns.append(NOW() - started)
            started = NOW()
            alt = alternate_tokens(phrase)
            alt_ns.append(NOW() - started)
            started = NOW()
            tuple(index.get(token, -1) for token in alt)
            alt_vocab_ns.append(NOW() - started)
    return {
        "mismatches": mismatches,
        "tokenize_ns": tokenize_ns,
        "vocab_ns": vocab_ns,
        "alternate_ns": alt_ns,
        "alternate_vocab_ns": alt_vocab_ns,
    }


def measure_verification(engine, queries, generation, limit: int = 40) -> dict:
    """Receipt issue plus ``verify_receipt``: what verification costs when asked for."""
    issue: list[int] = []
    verify: list[int] = []
    for phrase in queries[:limit]:
        started = NOW()
        result = engine.count_phrase(phrase, Scope.active(), receipt=True)
        issue.append(NOW() - started)
        started = NOW()
        engine.verify_receipt(result.receipt_id)
        verify.append(NOW() - started)
    return {"issue_ns": issue, "verify_ns": verify}


# ------------------------------------------------------------------ main


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=HERE / "results" / "profile.json")
    args = parser.parse_args(argv)

    corpus, manifest = load_corpus()
    queries = list(corpus.queries)
    active = corpus.active_revisions
    print(
        f"corpus: {len(corpus.revisions)} revisions, {len(corpus.active)} active documents, "
        f"{sum(len(r.tokens) for r in corpus.revisions)} tokens, {len(queries)} queries",
        file=sys.stderr,
    )

    runs = []
    with tempfile.TemporaryDirectory(prefix="cdg-exp001-") as temporary:
        root = Path(temporary)
        started = time.perf_counter_ns()
        engine = Engine(root, write=True, source_mode="cdc", source_frame_size=4096)
        for revision in corpus.revisions:
            engine.add_revision(revision.document_id, revision.revision_id, revision.source)
        generation = engine.commit_generation()
        build_ms = (time.perf_counter_ns() - started) / 1e6
        storage_build = engine.storage_stats()

        # Workload shape: phrase length and the pivot posting list the count scan
        # walks, so the time shares can be read against real cardinalities.
        phrase_lengths: dict[int, int] = {}
        pivot_sizes: list[int] = []
        for phrase in queries:
            phrase_tokens = tokenizer.tokenize_phrase(phrase)
            phrase_lengths[len(phrase_tokens)] = phrase_lengths.get(len(phrase_tokens), 0) + 1
            if not all(token in engine._vocab_index for token in phrase_tokens):
                continue
            token_ids = tuple(engine._vocab_index[token] for token in phrase_tokens)
            for record in engine._select(Scope.active(), generation):
                frame = engine._frame(record)
                lists = [frame.positions.get(token_id, ()) for token_id in token_ids]
                if any(not values for values in lists):
                    continue
                pivot_sizes.append(min(len(values) for values in lists))
        workload = {
            "phrase_length_histogram": {str(key): phrase_lengths[key] for key in sorted(phrase_lengths)},
            "pivot_positions_scanned": sum(pivot_sizes),
            "pivot_positions_per_query": (sum(pivot_sizes) / len(queries)) if queries else 0.0,
            "pivot_mean": statistics.fmean(pivot_sizes) if pivot_sizes else 0.0,
            "pivot_max": max(pivot_sizes) if pivot_sizes else 0,
        }

        # Exactness precondition: the same oracle check the CDG-FB-003 harness runs
        # before it reads a clock.
        active_keys = set(corpus.active)
        active_tokens = {revision.key: revision.tokens for revision in active}
        active_source = {revision.key: revision.source for revision in active}
        checked = 0
        failures = []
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
                failures.append({"query": phrase, "kind": "count"})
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
                failures.append({"query": phrase, "kind": "spans"})
            checked += 1
        if failures:
            raise SystemExit(f"exactness check failed: {failures[:3]}")
        print(f"exactness: {checked} queries, 0 failures", file=sys.stderr)

        # The split implementation must reproduce the engine's own starts exactly.
        for phrase in queries:
            phrase_tokens = tokenizer.tokenize_phrase(phrase)
            if not all(token in engine._vocab_index for token in phrase_tokens):
                continue
            token_ids = tuple(engine._vocab_index[token] for token in phrase_tokens)
            for record in engine._select(Scope.active(), generation):
                frame = engine._frame(record)
                reference = engine._occurrences_from_positions(frame, token_ids)
                if split_count(split_traverse(frame, token_ids)) != reference:
                    raise SystemExit(f"split path disagrees with the engine: {phrase}")

        decode_sanity = measure_decode_sanity(engine)
        for repeat in range(args.repeat):
            orders = query_orders(queries, args.blocks, args.seed + repeat)
            public = measure_public(engine, queries, orders, generation)
            segmented = measure_segmented(engine, corpus, queries, orders, generation)
            decompression = measure_decompression(engine, queries, orders[:2], generation)
            spans = measure_spans(engine, queries, orders, generation)
            phrase_parts = measure_phrase_parts(engine, corpus, queries, orders)
            verification = measure_verification(engine, queries, generation)
            runs.append(
                {
                    "repeat": repeat,
                    "public": public,
                    "segmented": segmented,
                    "decompression": decompression,
                    "spans": spans,
                    "phrase_parts": phrase_parts,
                    "decode_sanity": decode_sanity,
                    "verification": verification,
                }
            )
            print(
                f"repeat {repeat}: public p50 {public['stats']['p50_us']:.3f} us, "
                f"segmented p50 {segmented['stats']['p50_us']:.3f} us",
                file=sys.stderr,
            )

        storage = engine.storage_stats()
        started = NOW()
        reopened = Engine(root, write=False)
        open_ms = (NOW() - started) / 1e6
        reopened.close()
        frame_splits = {}
        frame_cache = {}
        for record in engine._records.values():
            digest = record["frame_sha256"]
            if digest is None or digest in frame_splits:
                continue
            blob = (engine.root / "frames" / digest[:2] / f"{digest}.bin").read_bytes()
            split = frame_byte_split(blob)
            frame_splits[digest] = split
            frame_cache[digest] = blob
        engine.close()

    # ------------------------------------------------ assemble the report
    def summed(segments: dict[str, list[int]]) -> dict[str, float]:
        return {name: sum(values) / 1000 for name, values in segments.items()}

    report_runs = []
    for run in runs:
        segments_us = summed(run["segmented"]["segments_ns"])
        total_us = sum(segments_us.values())
        public_p50 = run["public"]["stats"]["p50_us"]
        fractions: dict[str, list[float]] = {name: [] for name in segments_us}
        for query in run["segmented"]["per_query_ns"]:
            query_total = sum(query.values())
            for name, value in query.items():
                fractions[name].append(value / query_total if query_total else 0.0)
        run_segments = {
            name: {
                "total_us": value,
                "mean_us_per_query": value / run["segmented"]["stats"]["queries"],
                "share_of_segmented_total": value / total_us if total_us else 0.0,
                "share_of_public_p50": value / run["segmented"]["stats"]["queries"] / public_p50,
                "median_per_query_share": statistics.median(fractions[name]),
            }
            for name, value in segments_us.items()
        }
        cold_decode_us = statistics.fmean(run["decompression"]["decode_ns"]) / 1000
        cold_read_us = statistics.fmean(run["decompression"]["read_bytes_ns"]) / 1000
        cold_fetch_us = statistics.fmean(run["decompression"]["cold_fetch_ns"]) / 1000
        warm_fetch_us = statistics.fmean(run["decompression"]["cache_hit_ns"]) / 1000
        span_us = statistics.fmean(run["spans"]["span_only_ns"]) / 1000 if run["spans"]["span_only_ns"] else 0.0
        report_runs.append(
            {
                "repeat": run["repeat"],
                "public": run["public"]["stats"],
                "segmented": run["segmented"]["stats"],
                "instrumentation_overhead_us": (
                    run["segmented"]["stats"]["p50_us"] - public_p50
                ),
                "segments": run_segments,
                "segmented_total_per_query_us": total_us / run["segmented"]["stats"]["queries"],
                "decompression": {
                    "cache_hit_us": warm_fetch_us,
                    "cold_fetch_us": cold_fetch_us,
                    "cold_read_us": cold_read_us,
                    "cold_decode_us": cold_decode_us,
                    "frames_decoded": len(run["decompression"]["decode_ns"]),
                    "frame_bytes_decoded": run["decompression"]["frame_bytes_decoded"],
                    "avg_blob_bytes": (
                        run["decompression"]["frame_bytes_decoded"]
                        / max(1, len(run["decompression"]["decode_ns"]))
                    ),
                },
                "find_matches": {
                    "p50_us": percentiles(run["spans"]["total_ns"])["p50"] / 1000,
                    "queries": len(run["spans"]["total_ns"]),
                    "span_only_us_per_match_call": span_us,
                },
                "phrase_parts": {
                    "mismatches": run["phrase_parts"]["mismatches"],
                    "tokenize_mean_us": statistics.fmean(run["phrase_parts"]["tokenize_ns"]) / 1000,
                    "tokenize_p50_us": percentiles(run["phrase_parts"]["tokenize_ns"])["p50"] / 1000,
                    "vocab_mean_us": statistics.fmean(run["phrase_parts"]["vocab_ns"]) / 1000,
                    "alternate_mean_us": statistics.fmean(run["phrase_parts"]["alternate_ns"]) / 1000,
                    "alternate_p50_us": percentiles(run["phrase_parts"]["alternate_ns"])["p50"] / 1000,
                    "alternate_vocab_mean_us": statistics.fmean(run["phrase_parts"]["alternate_vocab_ns"]) / 1000,
                    "queries": len(run["phrase_parts"]["tokenize_ns"]),
                },
                "verification": {
                    "issue_p50_us": percentiles(run["verification"]["issue_ns"])["p50"] / 1000,
                    "verify_p50_us": percentiles(run["verification"]["verify_ns"])["p50"] / 1000,
                    "queries": len(run["verification"]["issue_ns"]),
                },
                "decode_sanity": {
                    "frame_bytes": run["decode_sanity"]["frame_bytes"],
                    "frame_tokens": run["decode_sanity"]["frame_tokens"],
                    "decode_mean_us": statistics.fmean(run["decode_sanity"]["decode_ns"]) / 1000,
                    "decode_min_us": min(run["decode_sanity"]["decode_ns"]) / 1000,
                    "sha256_mean_us": statistics.fmean(run["decode_sanity"]["sha256_ns"]) / 1000,
                },
            }
        )

    # Headroom: what fraction of the public p50 disappears if a part goes to zero.
    names = list(report_runs[0]["segments"])
    # Median across repeats: one scheduling stall in one repeat must not move a share.
    mean_share = {
        name: statistics.median(run["segments"][name]["share_of_public_p50"] for run in report_runs)
        for name in names
    }
    mean_us = {
        name: statistics.median(run["segments"][name]["mean_us_per_query"] for run in report_runs)
        for name in names
    }
    public_p50 = statistics.fmean(run["public"]["p50_us"] for run in report_runs)
    headroom = [
        {
            "part": name,
            "mean_us_per_query": mean_us[name],
            "ceiling_us": mean_us[name],
            "ceiling_share_of_public_p50": mean_share[name],
        }
        for name in sorted(names, key=lambda item: -mean_share[item])
    ]
    headroom.append(
        {
            "part": "span reconstruction (find_matches only, not on the count path)",
            "mean_us_per_query": statistics.fmean(
                run["find_matches"]["span_only_us_per_match_call"] for run in report_runs
            ),
            "ceiling_us": 0.0,
            "ceiling_share_of_public_p50": 0.0,
            "note": "absent from count_phrase; measured only inside find_matches",
        }
    )
    headroom.append(
        {
            "part": "verification (receipt issue + verify_receipt, only when requested)",
            "mean_us_per_query": 0.0,
            "ceiling_us": 0.0,
            "ceiling_share_of_public_p50": 0.0,
            "note": "absent from count_phrase without receipt=True",
        }
    )
    headroom.append(
        {
            "part": "decompression (frame cache warm in every timed block)",
            "mean_us_per_query": statistics.fmean(
                run["decompression"]["cache_hit_us"] for run in report_runs
            )
            / max(1, len(active)),
            "ceiling_us": 0.0,
            "ceiling_share_of_public_p50": 0.0,
            "note": "zero in the measured run; cold decode cost is reported separately",
        }
    )
    headroom.sort(key=lambda item: -item["ceiling_share_of_public_p50"])

    frame_bytes = {
        key: sum(split[key] for split in frame_splits.values())
        for key in ("header", "postings", "spans", "digest", "total")
    }
    report = {
        "experiment": "CDG-EXP-001",
        "commit": "000b276847fecc9d7f82fe0c10f170e776eee028",
        "corpus": {
            "name": corpus.name,
            "manifest": str((DATA / "manifest.json").relative_to(ROOT)),
            "pin": manifest["pin"],
            "revisions": len(corpus.revisions),
            "documents": len({revision.document_id for revision in corpus.revisions}),
            "active": len(corpus.active),
            "tokens_total": sum(len(revision.tokens) for revision in corpus.revisions),
            "tokens_active": sum(len(revision.tokens) for revision in active),
            "queries": len(queries),
            "build_ms": build_ms,
            "reopen_ms": open_ms,
        },
        "method": {
            "timed_call": "engine.count_phrase(phrase, Scope.active())",
            "timer": "time.perf_counter_ns",
            "blocks": args.blocks,
            "repeats": args.repeat,
            "seed": args.seed,
            "processes": 1,
            "exactness": {"queries": checked, "failures": len(failures)},
        },
        "runs": report_runs,
        "public_p50_us_mean": public_p50,
        "headroom": headroom,
        "workload": workload,
        "storage": {
            "durable_bytes": storage_build.durable_bytes,
            "serialized_index_bytes": storage_build.serialized_index_bytes,
            "components": dict(storage_build.components),
            "durable_bytes_after_receipts": storage.durable_bytes,
            "receipt_log_bytes_after_receipts": storage.components["receipts_log"],
            "frame_bytes": frame_bytes,
            "frame_bytes_share": {
                key: (value / frame_bytes["total"] if frame_bytes["total"] else 0.0)
                for key, value in frame_bytes.items()
            },
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["runs"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
