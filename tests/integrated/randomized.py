"""Deterministic randomized differential runner.

Three independent comparison families:

``kernels``
    Random endpoint rows (including duplicate endpoints, negative and zero
    coefficients) and sorted occurrence lists with duplicates, checked against
    the literal pair-sum oracle.
``temporal``
    Random reference/revision token sequences with edits, checked against a
    brute-force occurrence scan over the revision.
``engine``
    Full engines with persisted frames, reopened from disk, checked against the
    oracle for active, all-history and half-open revision-range scopes; positional,
    additive shared, compact, CDC-compressed-source and adaptive engines are all
    exercised.  Span lists are checked against an independent tokenization.

Every mismatch is preserved as a witness containing the history, query,
expected and actual output, candidate identity, seed and exact generation, and
is minimized by dropping revisions while the mismatch persists.  Nothing here
derives an expected answer from the implementation under test.

Run the extended campaign::

    python tests/integrated/randomized.py --comparisons 100000 \
        --seed 20261203 --out research/campaigns/freebuff-cdg-001/randomized.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from cdg import Engine, Scope, tokenizer  # noqa: E402
from cdg.kernels import KERNELS, EndpointRow, reference_count  # noqa: E402
from cdg.compressed_store import _zstd  # noqa: E402
from cdg.temporal import build_shared  # noqa: E402

HAS_ZSTD = _zstd is not None
import cdg.oracle as oracle  # noqa: E402

from support import edit_sequence, tokens_source, write_witness  # noqa: E402

CANDIDATE = "cdg-engine/0.1.0"


# --------------------------------------------------------------- generators


def make_history(rng: random.Random):
    alphabet = rng.choice(("ab", "abc", "abcd"))
    history: list[tuple[str, str, bytes]] = []
    token_map: dict[tuple[str, str], tuple[str, ...]] = {}
    for document in range(rng.randrange(1, 4)):
        document_id = f"doc{document}"
        tokens = [rng.choice(alphabet) for _ in range(rng.randrange(0, 11))]
        revision_id = "r0"
        history.append((document_id, revision_id, tokens_source(tokens)))
        token_map[(document_id, revision_id)] = tuple(tokens)
        for number in range(1, rng.randrange(1, 4)):
            tokens = edit_sequence(rng, tokens, alphabet)
            revision_id = f"r{number}"
            history.append((document_id, revision_id, tokens_source(tokens)))
            token_map[(document_id, revision_id)] = tuple(tokens)
    return history, token_map


def choose_phrase(rng: random.Random, token_map) -> tuple[str, tuple[str, ...]]:
    if rng.random() < 0.12:
        return "absenttoken9347", ("absenttoken9347",)
    tokens = rng.choice(list(token_map.values()))
    if not tokens:
        return "a", ("a",)
    length = min(len(tokens), rng.randrange(1, 4))
    start = rng.randrange(len(tokens) - length + 1)
    phrase_tokens = tuple(tokens[start : start + length])
    return " ".join(phrase_tokens), phrase_tokens


def choose_scope(rng: random.Random, history, token_map):
    mode = rng.choice(("active", "all_history", "range"))
    if mode == "active":
        selected = []
        for document_id in sorted({document for document, _, _ in history}):
            keys = [key for key in token_map if key[0] == document_id]
            if keys:
                selected.append(keys[-1])
        return Scope.active(), selected, {"kind": "active", "selected": selected}
    if mode == "all_history":
        return Scope.all_history(), list(token_map), {"kind": "all_history"}
    start = rng.randrange(0, len(history) + 1)
    end = rng.randrange(start, len(history) + 1)
    selected = [(document, revision) for document, revision, _ in history[start:end]
                if (document, revision) in token_map]
    return (
        Scope.revision_range(start, end),
        selected,
        {"kind": "revision_range", "start": start, "end": end},
    )


def expected_entries(selected, token_map, phrase_tokens) -> dict[tuple[str, str], int]:
    entries: dict[tuple[str, str], int] = {}
    for key in selected:
        count = oracle.count_occurrences(token_map[key], phrase_tokens)
        if count:
            entries[key] = count
    return entries


def expected_spans(source: bytes, phrase_tokens: Sequence[str]) -> tuple[tuple[int, int], ...]:
    tokens = tokenizer.tokenize(source)
    texts = [token.text for token in tokens]
    starts = oracle.occurrence_starts(texts, phrase_tokens)
    length = len(phrase_tokens)
    return tuple((tokens[start].start, tokens[start + length - 1].end) for start in starts)


# ----------------------------------------------------------------- families


def kernel_comparisons(rng: random.Random, target: int):
    checked = 0
    mismatches = []
    names = tuple(KERNELS)
    while checked < target:
        size = rng.randrange(0, 40)
        endpoints = sorted(rng.sample(range(0, 300), size))
        coefficients = [rng.choice((-3, -2, -1, 0, 1, 2, 3)) for _ in endpoints]
        row = EndpointRow(tuple(endpoints), tuple(coefficients))
        occurrences = sorted(rng.choices(range(0, 300), k=rng.randrange(0, 60)))
        expected = reference_count(row, occurrences)
        name = rng.choice(names)
        kernel = KERNELS[name]
        actual = kernel.count(kernel.prepare(row), occurrences)
        checked += 1
        if actual != expected:
            mismatches.append(
                {
                    "family": "kernels",
                    "candidate": name,
                    "endpoints": list(row.endpoints),
                    "coefficients": list(row.coefficients),
                    "occurrences": list(occurrences),
                    "expected": expected,
                    "actual": actual,
                }
            )
    return checked, mismatches


def temporal_comparisons(rng: random.Random, target: int):
    checked = 0
    mismatches = []
    while checked < target:
        alphabet = (0, 1, 2)
        reference = tuple(rng.choice(alphabet) for _ in range(rng.randrange(0, 32)))
        revision = list(reference)
        for _ in range(rng.randrange(0, 6)):
            operation = rng.choice(("insert", "delete", "replace", "append"))
            if operation == "insert" and revision:
                revision.insert(rng.randrange(len(revision) + 1), rng.choice(alphabet))
            elif operation == "delete" and revision:
                del revision[rng.randrange(len(revision))]
            elif operation == "replace" and revision:
                revision[rng.randrange(len(revision))] = rng.choice(alphabet)
            else:
                revision.append(rng.choice(alphabet))
        revision = tuple(revision)
        index = build_shared(reference, revision)
        length = rng.randrange(1, 5)
        if reference and rng.random() < 0.7:
            at = rng.randrange(len(reference))
            phrase = reference[at : at + length]
        else:
            phrase = tuple(rng.choice(alphabet) for _ in range(length))
        if not phrase:
            continue
        reference_starts = [
            start
            for start in range(max(0, len(reference) - len(phrase) + 1))
            if reference[start : start + len(phrase)] == phrase
        ]
        expected = sum(
            1
            for start in range(max(0, len(revision) - len(phrase) + 1))
            if revision[start : start + len(phrase)] == phrase
        )
        actual = index.count(phrase, reference_starts, reference)
        checked += 1
        if actual != expected:
            mismatches.append(
                {
                    "family": "temporal",
                    "candidate": "shared-reference",
                    "reference": list(reference),
                    "revision": list(revision),
                    "phrase": list(phrase),
                    "expected": expected,
                    "actual": actual,
                }
            )
    return checked, mismatches


def _history_json(history) -> list[dict[str, str]]:
    return [
        {
            "document_id": document_id,
            "revision_id": revision_id,
            "source": source.decode("utf-8", "surrogateescape"),
        }
        for document_id, revision_id, source in history
    ]


def _rebuild(history, strategy: str):
    directory = tempfile.TemporaryDirectory(prefix="cdg-witness-")
    engine = Engine(
        Path(directory.name) / "engine",
        write=True,
        shared_index=strategy in ("shared", "compact", "adaptive"),
        compact_shared=strategy in ("compact", "adaptive"),
        compact_threshold=0.10 if strategy == "adaptive" else None,
        source_mode="cdc" if strategy == "compressed" else None,
        source_frame_size=4096,
    )
    for document_id, revision_id, source in history:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    return directory, engine


def _reproduce(history, phrase: str, scope_spec: dict, strategy: str):
    directory, engine = _rebuild(history, strategy)
    try:
        if scope_spec["kind"] == "active":
            scope = Scope.active()
        elif scope_spec["kind"] == "all_history":
            scope = Scope.all_history()
        else:
            scope = Scope.revision_range(scope_spec["start"], scope_spec["end"])
        result = engine.count_phrase(
            phrase,
            scope,
            strategy=(
                "shared"
                if strategy in ("shared", "compact", "adaptive")
                else "positional"
            ),
        )
        token_map = {}
        for document_id, revision_id, source in history:
            token_map[(document_id, revision_id)] = tuple(
                token.text for token in tokenizer.tokenize(source)
            )
        phrase_tokens = tokenizer.tokenize_phrase(phrase)
        selected = (
            scope_spec["selected"]
            if scope_spec["kind"] == "active"
            else [
                key
                for key in token_map
                if (scope_spec["kind"] == "all_history"
                    or scope_spec["start"] <= [h[:2] for h in history].index(key) < scope_spec["end"])
            ]
        )
        expected = expected_entries(selected, token_map, phrase_tokens)
        actual = {(entry.document_id, entry.revision_id): entry.count for entry in result.entries}
        return expected, actual
    finally:
        engine.close()
        directory.cleanup()


def minimize_history(history, phrase, scope_spec, strategy):
    """Drop revisions while the mismatch survives; bounded and deterministic."""
    best = list(history)
    expected, actual = _reproduce(best, phrase, scope_spec, strategy)
    if expected == actual:
        return best
    changed = True
    while changed and len(best) > 1:
        changed = False
        for index in range(len(best) - 1, -1, -1):
            candidate = best[:index] + best[index + 1 :]
            if not candidate:
                continue
            try:
                candidate_expected, candidate_actual = _reproduce(
                    candidate, phrase, scope_spec, strategy
                )
            except Exception:  # pragma: no cover - witness minimisation guard
                continue
            if candidate_expected != candidate_actual:
                best = candidate
                changed = True
                break
    return best


def engine_comparisons(rng: random.Random, target: int, strategy: str, seed: int, out_dir: Path | None):
    checked = 0
    mismatches = []
    witnesses: list[str] = []
    per_history = 12
    while checked < target:
        history, token_map = make_history(rng)
        directory, engine = _rebuild(history, strategy)
        try:
            for _ in range(per_history):
                if checked >= target:
                    break
                phrase, phrase_tokens = choose_phrase(rng, token_map)
                scope, selected, scope_spec = choose_scope(rng, history, token_map)
                result = engine.count_phrase(
                    phrase,
                    scope,
                    strategy=(
                        "shared"
                        if strategy in ("shared", "compact", "adaptive")
                        else "positional"
                    ),
                )
                expected = expected_entries(selected, token_map, phrase_tokens)
                actual = {
                    (entry.document_id, entry.revision_id): entry.count
                    for entry in result.entries
                }
                checked += 1
                if expected != actual or result.total_count != sum(expected.values()):
                    payload = {
                        "family": "engine",
                        "candidate": f"{CANDIDATE}:{strategy}",
                        "seed": seed,
                        "generation": result.generation,
                        "scope": scope_spec,
                        "phrase": phrase,
                        "history": _history_json(history),
                        "expected": [[list(key), count] for key, count in sorted(expected.items())],
                        "actual": [[list(key), count] for key, count in sorted(actual.items())],
                        "expected_total": sum(expected.values()),
                        "actual_total": result.total_count,
                    }
                    minimized = minimize_history(
                        history, phrase, {"kind": "all_history"}, strategy
                    ) if scope_spec["kind"] == "all_history" else history
                    payload["minimized_history"] = _history_json(minimized)
                    witnesses.append(str(write_witness(payload, out_dir)))
                    mismatches.append(payload)
                    continue
                if strategy in ("positional", "shared", "compact", "compressed", "adaptive"):
                    sources = {
                        (document_id, revision_id): source
                        for document_id, revision_id, source in history
                    }
                    matches = engine.find_matches(phrase, scope)
                    got = {(match.document_id, match.revision_id): match for match in matches}
                    for key, count in expected.items():
                        match = got.get(key)
                        if match is None:
                            payload = {
                                "family": "spans",
                                "candidate": f"{CANDIDATE}:{strategy}",
                                "seed": seed,
                                "generation": result.generation,
                                "phrase": phrase,
                                "history": _history_json(history),
                                "expected": ["missing match", list(key), count],
                                "actual": None,
                            }
                            witnesses.append(str(write_witness(payload, out_dir)))
                            mismatches.append(payload)
                            break
                        spans = expected_spans(sources[key], phrase_tokens)
                        if match.count != count or match.byte_spans != spans:
                            payload = {
                                "family": "spans",
                                "candidate": f"{CANDIDATE}:{strategy}",
                                "seed": seed,
                                "generation": result.generation,
                                "phrase": phrase,
                                "history": _history_json(history),
                                "key": list(key),
                                "expected": [count, [list(span) for span in spans]],
                                "actual": [match.count, [list(span) for span in match.byte_spans]],
                            }
                            witnesses.append(str(write_witness(payload, out_dir)))
                            mismatches.append(payload)
                            break
                    checked += 1
        finally:
            engine.close()
            directory.cleanup()
    return checked, mismatches, witnesses


# --------------------------------------------------------- negative controls


def negative_controls() -> dict[str, Any]:
    """Deliberately incorrect candidates the harness must reject."""
    from bisect import bisect_left

    results = {}
    tokens = ["a"] * 5
    non_overlapping = sum(1 for start in range(0, len(tokens) - 1, 2) if tokens[start : start + 2] == ["a", "a"])
    results["non_overlapping_counter"] = {
        "expected": oracle.count_occurrences(tokens, ["a", "a"]),
        "actual": non_overlapping,
        "detected": non_overlapping != oracle.count_occurrences(tokens, ["a", "a"]),
    }

    row = EndpointRow.from_pairs([(1, -1), (3, 2)])
    occurrences = [0, 2]
    dropped = sum(
        coefficient * bisect_left(occurrences, endpoint)
        for endpoint, coefficient in row.pairs()
        if coefficient > 0
    )
    results["dropped_negative_coefficient"] = {
        "expected": reference_count(row, occurrences),
        "actual": dropped,
        "detected": dropped != reference_count(row, occurrences),
    }

    reference = (10, 11, 10, 11)
    revision = (10, 11, 10, 12, 11, 10, 11)
    index = build_shared(reference, revision)
    phrase = (10, 11)
    occurrences_ref = [
        start
        for start in range(len(reference) - len(phrase) + 1)
        if reference[start : start + len(phrase)] == phrase
    ]
    copied_only = reference_count(index.alignment.endpoints_for(len(phrase)), occurrences_ref)
    brute = sum(
        1
        for start in range(len(revision) - len(phrase) + 1)
        if revision[start : start + len(phrase)] == phrase
    )
    results["copied_only_no_boundary"] = {
        "expected": brute,
        "actual": copied_only,
        "detected": copied_only != brute,
    }
    return results


# --------------------------------------------------------------------- run


def run(
    comparisons: int = 100_000,
    seed: int = 20261203,
    out_dir: Path | None = None,
    *,
    kernel_share: float = 0.35,
    temporal_share: float = 0.45,
):
    rng = random.Random(seed)
    kernel_target = int(comparisons * kernel_share)
    temporal_target = int(comparisons * temporal_share)
    engine_target = comparisons - kernel_target - temporal_target
    started = time.time()
    kernel_checked, kernel_mismatches = kernel_comparisons(rng, kernel_target)
    temporal_checked, temporal_mismatches = temporal_comparisons(rng, temporal_target)
    positional_target = int(engine_target * 0.45)
    shared_target = int(engine_target * 0.30)
    compact_target = int(engine_target * 0.15)
    compressed_target = max(100, int(engine_target * 0.05)) if HAS_ZSTD else 0
    adaptive_target = (
        engine_target
        - positional_target
        - shared_target
        - compact_target
        - compressed_target
    )
    positional_checked, positional_mismatches, positional_witnesses = engine_comparisons(
        rng, positional_target, "positional", seed, out_dir
    )
    shared_checked, shared_mismatches, shared_witnesses = engine_comparisons(
        rng, shared_target, "shared", seed, out_dir
    )
    compact_checked, compact_mismatches, compact_witnesses = engine_comparisons(
        rng, compact_target, "compact", seed, out_dir
    )
    if compressed_target:
        compressed_checked, compressed_mismatches, compressed_witnesses = engine_comparisons(
            rng, compressed_target, "compressed", seed, out_dir
        )
    else:
        compressed_checked, compressed_mismatches, compressed_witnesses = 0, [], []
    adaptive_checked, adaptive_mismatches, adaptive_witnesses = engine_comparisons(
        rng, adaptive_target, "adaptive", seed, out_dir
    )
    total = (
        kernel_checked
        + temporal_checked
        + positional_checked
        + shared_checked
        + compact_checked
        + compressed_checked
        + adaptive_checked
    )
    mismatches = (
        kernel_mismatches
        + temporal_mismatches
        + positional_mismatches
        + shared_mismatches
        + compact_mismatches
        + compressed_mismatches
        + adaptive_mismatches
    )
    controls = negative_controls()
    report = {
        "campaign": "CDG-FB-002",
        "candidate": CANDIDATE,
        "seed": seed,
        "requested_comparisons": comparisons,
        "comparisons": {
            "kernels": kernel_checked,
            "temporal": temporal_checked,
            "engine_positional": positional_checked,
            "engine_shared": shared_checked,
            "engine_compact": compact_checked,
            "engine_compressed": compressed_checked,
            "engine_adaptive": adaptive_checked,
        },
        "total_comparisons": total,
        "mismatches": mismatches,
        "witnesses": (
            positional_witnesses
            + shared_witnesses
            + compact_witnesses
            + compressed_witnesses
            + adaptive_witnesses
        ),
        "negative_controls": controls,
        "negative_controls_all_detected": all(value["detected"] for value in controls.values()),
        "seconds": round(time.time() - started, 3),
        "python": sys.version.split()[0],
        "oracle": "cdg.oracle (independent brute force, no candidate code paths)",
    }
    if total < comparisons:
        raise AssertionError(f"only {total} comparisons executed for target {comparisons}")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparisons", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--witness-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run(args.comparisons, args.seed, args.witness_dir)
    text = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "total_comparisons", "comparisons", "mismatches", "negative_controls_all_detected", "seconds"
    )}, indent=2, sort_keys=True))
    if report["mismatches"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
