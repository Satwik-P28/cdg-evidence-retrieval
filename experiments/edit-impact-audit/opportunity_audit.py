#!/usr/bin/env python3
"""Phase 0.2A: bounded exact edit-impact opportunity audit (diagnostic only).

This is an *audit instrument*, not a candidate implementation.  It answers one
question per revision transition: for a fixed cached query collection, what does
the signed edit-window formulation cost compared with the strongest executable
incumbent that returns the same exact counts?

Nothing here is integrated into :mod:`cdg`; no certificate, cache, evaluator or
production path is implemented.

Arms (``protocol.json`` has the frozen declaration)
--------------------------------------------------
``A`` independent brute-force recomputation of every phrase on the new revision.
``C`` the shipped shared-reference count, ``cdg.temporal.SharedIndex.count``,
      with reference occurrence lists obtained the way the engine obtains them.
``E`` ordinary edit-local exact incremental counting: verify the affected old
      and new windows per phrase, then add the signed difference to the retained
      previous count.
``F`` batch exact matching over the affected windows: build one exact
      window-multiplicity table per phrase length, then answer every phrase of
      that length by lookup.  This is the control that decides G1.
``H`` gold-informed ceiling: perfect cancellation with zero alignment,
      validation, grouping or storage cost; charges only windows whose signed
      multiplicity is non-zero.

Charge attribution is disjoint by construction: domain construction (once per
phrase length) is charged to both ``E`` and ``F``; table construction is charged
to ``F`` alone; reference occurrence retrieval is charged to ``C`` alone; the
brute-force scan is charged to ``A`` alone.  The same ``Alignment`` and the same
alignment time are charged to every arm, so alignment cancels in the comparison
instead of being silently omitted.

``B`` (positional) and ``C`` are additionally exercised through the shipped
:class:`cdg.Engine` as an executable cross-check.  ``D`` is internal to ``C``.
``G`` needs the external SQLite FTS5 extension and a corpus that are absent.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import random
import statistics
import tempfile
import time
from bisect import bisect_left
from collections import Counter
from pathlib import Path

from cdg.temporal import SharedIndex

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE / "protocol.json"

LENGTHS = (1, 2, 4, 8)
PHRASES_PER_LENGTH = 32
VOCAB = tuple(f"t{index:03d}" for index in range(80))
DOCUMENT_TOKENS = 2000
FAMILIES = ("S1_append_only", "S2_localised", "S3_shift", "S4_rewrite")
REPEATS = 3


# --------------------------------------------------------------- primitives


def brute_starts(tokens, phrase):
    """Every exact start, overlaps included.  Shares no code with cdg."""
    m = len(phrase)
    last = len(tokens) - m
    if last < 0:
        return []
    return [
        start
        for start in range(last + 1)
        if all(tokens[start + offset] == phrase[offset] for offset in range(m))
    ]


def brute_count(tokens, phrase):
    return len(brute_starts(tokens, phrase))


def affected_old(alignment, ref_len, m):
    """Reference starts whose length-m window is not fully inside one region.

    Complement, over ``[0, ref_len - m]``, of the interval ``[a, b - m]`` that
    each region of length at least ``m`` contributes.  A region shorter than
    ``m`` can contain no complete window, so it contributes no start.
    """
    last = ref_len - m
    if last < 0:
        return ()
    out = []
    cursor = 0
    for region in alignment.regions:
        if region.length < m:
            continue
        low = region.ref_start
        high = region.ref_end - m
        if low > cursor:
            out.extend(range(cursor, min(low, last + 1)))
        if high + 1 > cursor:
            cursor = high + 1
        if cursor > last:
            break
    if cursor <= last:
        out.extend(range(cursor, last + 1))
    return tuple(out)


def occurrences_from_positions(positions, phrase_ids):
    """Mirror of ``Engine._occurrences_from_positions`` for the audit only."""
    lists = []
    for token_id in phrase_ids:
        found = positions.get(token_id)
        if not found:
            return []
        lists.append(found)
    if len(lists) == 1:
        return list(lists[0])
    pivot = min(range(len(lists)), key=lambda index: len(lists[index]))
    pivot_list = lists[pivot]
    others = [(index - pivot, lists[index]) for index in range(len(lists)) if index != pivot]
    starts = []
    for position in pivot_list:
        for shift, other in others:
            target = position + shift
            at = bisect_left(other, target)
            if at == len(other) or other[at] != target:
                break
        else:
            starts.append(position - pivot)
    return starts


def changed_tokens(reference, revision):
    """Tokens inserted, deleted or replaced, from the alignment opcodes.

    A positional zip would call every token after a front insertion "changed",
    which overstates a shift edit by an order of magnitude.
    """
    total = 0
    matcher = difflib.SequenceMatcher(a=reference, b=revision, autojunk=False)
    for tag, i1, i2, _j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        total += max(i2 - i1, j2 - _j1)
    return total


def positional_index(tokens):
    positions = {}
    for position, token in enumerate(tokens):
        positions.setdefault(token, []).append(position)
    return positions


# ------------------------------------------------------------- cost models


def signed_difference(new, old):
    """True signed multiset difference, keeping zeros and negatives.

    ``Counter.__sub__`` is *not* this operation: it silently drops every
    non-positive result, so ``Counter({"a": 1}) - Counter({"a": 3})`` is empty
    rather than ``{"a": -2}``.  ``subtract`` keeps the sign, which is what the
    signed edit-window hypothesis requires and what the residual-multiplicity
    accounting depends on.
    """
    signed = Counter(new)
    signed.subtract(old)
    return signed


def cancellation_stats(new, old):
    """Exact cancellation accounting for one phrase length.

    ``residual`` is the total absolute signed multiplicity,
    ``sum_w |new_w - old_w|``.  It obeys the identity
    ``residual = affected_new + affected_old - 2 * cancelled`` exactly, where
    ``cancelled = sum_w min(new_w, old_w)`` counts paired windows.  The identity
    is asserted here rather than assumed.
    """
    signed = signed_difference(new, old)
    residual = sum(abs(value) for value in signed.values())
    cancelled = sum(min(new[key], old[key]) for key in new.keys() & old.keys())
    affected_new = sum(new.values())
    affected_old = sum(old.values())
    if residual != affected_new + affected_old - 2 * cancelled:
        raise AssertionError(
            "residual multiplicity violates residual = affected_new + affected_old - 2*cancelled"
        )
    return {
        "cancelled": cancelled,
        "residual": residual,
        "affected_new": affected_new,
        "affected_old": affected_old,
        "distinct": len(new) + len(old),
        "nonzero_signed": sum(1 for value in signed.values() if value),
    }


def no_cancellation_units(batch_units, query_count):
    """Matched hypothetical reference for the batch arm, with no cancellation.

    The two work models are not directly comparable, which is why ``F - H`` is
    only a *composite* modelled difference:

        W_F = 2 * sum_m m*A_m + Q      (each affected window paid for twice,
                                        once on the old side and once on the new)
        W_H = sum_m m*(A_m - 2*K_m) + Q

    Doubling the per-window mass once instead of paying it twice gives the
    matched reference ``(W_F + Q) / 2 = sum_m m*A_m + Q``, and

        W_H0 - W_H = 2 * sum_m m*K_m

    which is cancellation alone.  With no cancelled windows ``K_m = 0`` for
    every ``m`` and the two coincide exactly.
    """
    return (batch_units + query_count) / 2.0


def cancellation_specific_units(batch_units, gold_units, query_count):
    """Modelled work reduction attributable to cancellation alone."""
    return no_cancellation_units(batch_units, query_count) - gold_units


def modelled_edit_local_units(a_new, a_old, m, phrase_count):
    """Arm E: every affected window of both revisions is compared per phrase."""
    return (len(a_new) + len(a_old)) * m * phrase_count


def modelled_batch_units(a_new, a_old, m, phrase_count):
    """Arm F: hash each affected window once, then one lookup per phrase."""
    return (len(a_new) + len(a_old)) * 2 * m + phrase_count


def modelled_recompute_units(token_count, phrase):
    """Arm A: one token comparison per scanned start, ``m`` per window."""
    m = len(phrase)
    return max(0, token_count - m + 1) * m


# ------------------------------------------------------------- workloads


def base_document(rng):
    """Zipf-flavoured token stream so phrase counts are non-trivial."""
    weights = [1.0 / (rank + 1) for rank in range(len(VOCAB))]
    sample = rng.choices(range(len(VOCAB)), weights=weights, k=DOCUMENT_TOKENS)
    return [VOCAB[index] for index in sample]


def apply_edit(family, tokens, rng):
    tokens = list(tokens)
    if family == "S1_append_only":
        tokens.extend(rng.choices(VOCAB, k=rng.randrange(8, 17)))
    elif family == "S2_localised":
        for _ in range(rng.randrange(1, 4)):
            start = rng.randrange(len(tokens))
            length = rng.randrange(2, 7)
            tokens[start : start + length] = rng.choices(VOCAB, k=length)
    elif family == "S3_shift":
        at = min(40, len(tokens))
        tokens[at:at] = rng.choices(VOCAB, k=6)
    elif family == "S4_rewrite":
        low = int(len(tokens) * 0.2)
        high = int(len(tokens) * 0.8)
        tokens[low:high] = rng.choices(VOCAB, k=high - low)
    else:  # pragma: no cover - guarded by FAMILIES
        raise ValueError(f"unknown family {family!r}")
    return tokens


def select_phrases(tokens, rng):
    """Fixed before any edit is observed; includes absent and common phrases."""
    counts = Counter(tokens)
    chosen = [(token,) for token, _ in counts.most_common(PHRASES_PER_LENGTH // 2)]
    seen = set(chosen)
    present = set()
    for length in LENGTHS[1:]:
        if len(tokens) < length:
            continue
        for _ in range(PHRASES_PER_LENGTH // 2):
            start = rng.randrange(len(tokens) - length + 1)
            phrase = tuple(tokens[start : start + length])
            present.add(phrase)
            if phrase not in seen:
                seen.add(phrase)
                chosen.append(phrase)
    absent = 0
    while absent < 12:
        length = rng.choice(LENGTHS[1:])
        candidate = tuple(rng.choices(VOCAB, k=length))
        if candidate in seen or brute_count(tokens, candidate):
            continue
        seen.add(candidate)
        chosen.append(candidate)
        absent += 1
    for length in LENGTHS:
        while sum(1 for phrase in chosen if len(phrase) == length) < PHRASES_PER_LENGTH:
            candidate = tuple(rng.choices(VOCAB, k=length))
            if candidate in seen:
                continue
            seen.add(candidate)
            chosen.append(candidate)
    return tuple(chosen)


# ------------------------------------------------------------- measurement


def timed(function):
    start = time.perf_counter_ns()
    value = function()
    return value, (time.perf_counter_ns() - start) / 1000.0


def measure_transition(
    shared, ref_ids, rev_ids, ref_text, rev_text, phrases, phrase_ids, previous_counts, ref_positions
):
    """One transition: run each arm ``REPEATS`` times and keep the medians.

    ``ref_ids``/``rev_ids`` are the integer token streams the shared index was
    built over; ``ref_text``/``rev_text`` are the same streams as token strings,
    which is the representation the phrase arms compare against.  Keeping both
    prevents a silent id-versus-string mismatch from looking like a count error.
    """
    ref_tokens = tuple(ref_ids)
    ref_words = tuple(ref_text)
    rev_words = tuple(rev_text)
    by_length = {m: tuple(phrase for phrase in phrases if len(phrase) == m) for m in LENGTHS}

    def build_occurrences():
        return {phrase: occurrences_from_positions(ref_positions, phrase_ids[phrase]) for phrase in phrases}

    def build_domains():
        domains = {}
        for m, group in by_length.items():
            if not group:
                continue
            domains[m] = (shared.candidate_starts(m), affected_old(shared.alignment, len(ref_tokens), m))
        return domains

    def build_tables(domains):
        tables = {}
        for m, (a_new, a_old) in domains.items():
            tables[m] = (
                Counter(rev_words[start : start + m] for start in a_new),
                Counter(ref_words[start : start + m] for start in a_old),
            )
        return tables

    occurrences, occurrences_us = timed(build_occurrences)
    domains, domains_us = timed(build_domains)
    tables, tables_us = timed(lambda: build_tables(domains))
    per_length = {m: cancellation_stats(tables[m][0], tables[m][1]) for m in tables}

    def run_a():
        return {phrase: brute_count(rev_words, phrase) for phrase in phrases}

    def run_c():
        return {
            phrase: shared.count(phrase_ids[phrase], occurrences[phrase], ref_tokens)
            for phrase in phrases
        }

    def run_e():
        out = {}
        for phrase in phrases:
            m = len(phrase)
            a_new, a_old = domains[m]
            hits_new = sum(1 for start in a_new if rev_words[start : start + m] == phrase)
            hits_old = sum(1 for start in a_old if ref_words[start : start + m] == phrase)
            out[phrase] = previous_counts.get(phrase, 0) + hits_new - hits_old
        return out

    def run_f():
        return {
            phrase: previous_counts.get(phrase, 0)
            + tables[len(phrase)][0].get(phrase, 0)
            - tables[len(phrase)][1].get(phrase, 0)
            for phrase in phrases
        }

    def run_h():
        # Gold ceiling: only the residual (uncancelled) signed multiplicity is
        # materialised; alignment, validation, grouping, storage and the work
        # of *finding* which windows cancel are all free.  This is a
        # hypothetical work estimate, not a latency measurement.
        work = sum(per_length[m]["residual"] * m for m in per_length)
        return work + len(phrases)

    arms = (("A", run_a), ("C", run_c), ("E", run_e), ("F", run_f))
    samples = {name: [] for name, _ in arms}
    results = {}
    for _ in range(REPEATS):
        for name, function in arms:
            value, span = timed(function)
            results[name] = value
            samples[name].append(span)
    ceiling, ceiling_us = timed(run_h)

    spans = {name: statistics.median(values) for name, values in samples.items()}

    cancelled = sum(value["cancelled"] for value in per_length.values())
    uncancelled = sum(value["residual"] for value in per_length.values())
    distinct = sum(value["distinct"] for value in per_length.values())

    modelled = {
        "A": sum(modelled_recompute_units(len(rev_words), phrase) for phrase in phrases),
        "C": sum(max(1, len(occurrences[phrase])) for phrase in phrases),
        "E": sum(modelled_edit_local_units(*domains[m], m, len(by_length[m])) for m in domains),
        "F": sum(modelled_batch_units(*domains[m], m, len(by_length[m])) for m in domains),
        "H": ceiling,
    }

    charge = {
        "A": spans["A"],
        "C": spans["C"] + occurrences_us,
        "E": spans["E"] + domains_us,
        "F": spans["F"] + domains_us + tables_us,
    }

    # Zero cancellation must leave zero cancellation-specific modelled work.
    if cancelled == 0:
        assert cancellation_specific_units(modelled["F"], modelled["H"], len(phrases)) == 0, (
            "zero cancelled windows must imply zero cancellation-specific reduction"
        )

    return {
        "counts": results,
        "spans": spans,
        "charge": charge,
        "modelled": modelled,
        "domains": domains,
        "tables": tables,
        "cancelled": cancelled,
        "uncancelled": uncancelled,
        "distinct": distinct,
        "ceiling_units": ceiling,
        "ceiling_audit_us": ceiling_us,
        "affected_old": sum(len(value[1]) for value in domains.values()),
        "affected_new": sum(len(value[0]) for value in domains.values()),
    }


def run_family(family, transitions, seed):
    rng = random.Random(seed)
    tokens = base_document(rng)
    phrases = select_phrases(tokens, rng)
    vocabulary = {token: index for index, token in enumerate(sorted(set(tokens)))}
    previous_counts = {phrase: brute_count(tokens, phrase) for phrase in phrases}
    rows = []

    for step in range(transitions):
        new_tokens = apply_edit(family, tokens, rng)
        ref_ids = [vocabulary[token] for token in tokens]
        rev_vocabulary = dict(vocabulary)
        for token in new_tokens:
            if token not in rev_vocabulary:
                rev_vocabulary[token] = len(rev_vocabulary)
        rev_ids = [rev_vocabulary[token] for token in new_tokens]
        phrase_ids = {phrase: tuple(rev_vocabulary[token] for token in phrase) for phrase in phrases}

        shared, alignment_us = timed(lambda: SharedIndex.build(ref_ids, rev_ids))
        ref_positions = positional_index(ref_ids)

        outcome = measure_transition(
            shared, ref_ids, rev_ids, tokens, new_tokens, phrases, phrase_ids, previous_counts, ref_positions
        )

        f_units = outcome["modelled"]["F"]
        h_units = outcome["modelled"]["H"]
        # The gold ceiling is hypothetical: it is not timed.  It is rescaled onto
        # the measured batch arm's microsecond scale by the declared per-window
        # unit ratio, which is an extrapolation and is labelled as one.  It omits
        # alignment, finding which windows cancel, and all storage.
        h_estimate = outcome["charge"]["F"] * (h_units / f_units) if f_units else 0.0

        oracle_new = {phrase: brute_count(new_tokens, phrase) for phrase in phrases}
        oracle_old = {phrase: brute_count(tokens, phrase) for phrase in phrases}
        assert oracle_old == previous_counts, (family, step, "retained count drift")
        for arm in ("A", "C", "E", "F"):
            for phrase in phrases:
                assert outcome["counts"][arm][phrase] == oracle_new[phrase], (family, step, arm, phrase)

        changed = sum(1 for phrase in phrases if oracle_new[phrase] != oracle_old[phrase])
        moved = 0
        for phrase in phrases:
            old_starts = brute_starts(tokens, phrase)
            new_starts = brute_starts(new_tokens, phrase)
            if len(old_starts) == len(new_starts) and old_starts != new_starts:
                moved += 1

        assert outcome["uncancelled"] == (
            outcome["affected_old"] + outcome["affected_new"] - 2 * outcome["cancelled"]
        ), (family, step, "residual multiplicity invariant")

        row = {
            "corpus_id": family,
            "family_kind": "synthetic",
            "document_id": "doc",
            "step": step,
            "old_revision_id": f"r{step}",
            "new_revision_id": f"r{step + 1}",
            "old_source_sha256": hashlib.sha256(" ".join(tokens).encode()).hexdigest(),
            "new_source_sha256": hashlib.sha256(" ".join(new_tokens).encode()).hexdigest(),
            "old_token_count": len(tokens),
            "new_token_count": len(new_tokens),
            "equal_region_count": len(shared.alignment.regions),
            "changed_token_count": changed_tokens(tokens, new_tokens),
            "alignment_us": alignment_us,
            "affected_old_starts": outcome["affected_old"],
            "affected_new_starts": outcome["affected_new"],
            "distinct_affected_windows": outcome["distinct"],
            "cancelled_window_pairs": outcome["cancelled"],
            "residual_window_multiplicity": outcome["uncancelled"],
            "query_count": len(phrases),
            "queries_with_changed_counts": changed,
            "queries_with_unchanged_counts": len(phrases) - changed,
            "queries_with_changed_occurrence_positions": moved,
            "baseline_a_query_us": outcome["charge"]["A"],
            "baseline_c_query_us": outcome["charge"]["C"],
            "candidate_e_query_us": outcome["charge"]["E"],
            "candidate_f_query_us": outcome["charge"]["F"],
            "baseline_a_us": outcome["charge"]["A"] + alignment_us,
            "baseline_c_us": outcome["charge"]["C"] + alignment_us,
            "candidate_e_us": outcome["charge"]["E"] + alignment_us,
            "candidate_f_us": outcome["charge"]["F"] + alignment_us,
            "oracle_h_us_est": h_estimate,
            "baseline_a_units": outcome["modelled"]["A"],
            "baseline_c_units": outcome["modelled"]["C"],
            "candidate_e_units": outcome["modelled"]["E"],
            "candidate_f_units": outcome["modelled"]["F"],
            "oracle_h_units": outcome["modelled"]["H"],
            "no_cancellation_units": no_cancellation_units(outcome["modelled"]["F"], len(phrases)),
            "cancellation_specific_units": cancellation_specific_units(
                outcome["modelled"]["F"], outcome["modelled"]["H"], len(phrases)
            ),
            "metadata_bytes": outcome["distinct"] * 24,
            "decoded_bytes": len(rev_ids) * 8,
        }
        rows.append(row)
        tokens = new_tokens
        previous_counts = oracle_new
    return rows


# --------------------------------------------------------- engine cross-check


def engine_cross_check(family, sample_steps=6, seed=2026, generations=60):
    """Run the shipped engine on the same histories as an executable control."""
    from cdg import Engine
    from cdg.model import Scope

    rng = random.Random(seed)
    tokens = base_document(rng)
    chosen = select_phrases(tokens, rng)
    phrases = tuple(
        [phrase for phrase in chosen if len(phrase) == 1][:4]
        + [phrase for phrase in chosen if len(phrase) == 2][:4]
        + [phrase for phrase in chosen if len(phrase) == 4][:4]
        + [phrase for phrase in chosen if len(phrase) == 8][:4]
    )
    checkpoints = {round(step * (generations - 1) / (sample_steps - 1)) for step in range(sample_steps)}
    mismatches = 0
    checks = 0
    shared_us = []
    positional_us = []
    with tempfile.TemporaryDirectory() as tmp:
        engine = Engine(Path(tmp) / "engine", write=True, shared_index=True)
        for step in range(generations):
            engine.add_revision("doc", f"r{step}", " ".join(tokens).encode())
            engine.commit_generation()
            if step in checkpoints:
                generation = engine.current_generation
                for phrase in phrases:
                    want = brute_count(tokens, phrase)
                    for strategy, bucket in (("shared", shared_us), ("positional", positional_us)):
                        result, span = timed(
                            lambda phrase=phrase, strategy=strategy, generation=generation: engine.count_phrase(
                                " ".join(phrase), Scope.active(generation), strategy=strategy
                            )
                        )
                        bucket.append(span)
                        checks += 1
                        if result.total_count != want:
                            mismatches += 1
            tokens = apply_edit(family, tokens, rng)
        engine.close()
    return {
        "engine_checks": checks,
        "engine_mismatches": mismatches,
        "engine_shared_median_us": statistics.median(shared_us) if shared_us else None,
        "engine_positional_median_us": statistics.median(positional_us) if positional_us else None,
    }


# ------------------------------------------------------------------- driver


def protocol_digest():
    return hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()


def summarise(rows, family):
    subset = [row for row in rows if row["corpus_id"] == family]
    incumbent = [min(row["baseline_a_us"], row["baseline_c_us"]) for row in subset]
    summary = {
        "transitions": len(subset),
        "mean_alignment_us": statistics.mean(row["alignment_us"] for row in subset),
        "mean_incumbent_us": statistics.mean(incumbent),
        "mean_baseline_a_us": statistics.mean(row["baseline_a_us"] for row in subset),
        "mean_baseline_c_us": statistics.mean(row["baseline_c_us"] for row in subset),
        "mean_candidate_e_us": statistics.mean(row["candidate_e_us"] for row in subset),
        "mean_candidate_f_us": statistics.mean(row["candidate_f_us"] for row in subset),
        "mean_oracle_h_us": statistics.mean(row["oracle_h_us_est"] for row in subset),
        "mean_query_incumbent_us": statistics.mean(
            min(row["baseline_a_query_us"], row["baseline_c_query_us"]) for row in subset
        ),
        "mean_query_candidate_e_us": statistics.mean(row["candidate_e_query_us"] for row in subset),
        "mean_query_candidate_f_us": statistics.mean(row["candidate_f_query_us"] for row in subset),
        "median_f_over_incumbent": statistics.median(
            row["candidate_f_us"] / max(1e-9, total) for row, total in zip(subset, incumbent)
        ),
        "median_e_over_incumbent": statistics.median(
            row["candidate_e_us"] / max(1e-9, total) for row, total in zip(subset, incumbent)
        ),
        "median_h_over_incumbent": statistics.median(
            row["oracle_h_us_est"] / max(1e-9, total) for row, total in zip(subset, incumbent)
        ),
        "median_query_f_over_incumbent": statistics.median(
            row["candidate_f_query_us"]
            / max(1e-9, min(row["baseline_a_query_us"], row["baseline_c_query_us"]))
            for row in subset
        ),
        "median_query_e_over_incumbent": statistics.median(
            row["candidate_e_query_us"]
            / max(1e-9, min(row["baseline_a_query_us"], row["baseline_c_query_us"]))
            for row in subset
        ),
        "mean_changed_token_count": statistics.mean(row["changed_token_count"] for row in subset),
        "mean_equal_region_count": statistics.mean(row["equal_region_count"] for row in subset),
        "residual_window_multiplicity": statistics.mean(
            row["residual_window_multiplicity"] for row in subset
        ),
        "cancelled_window_pairs": statistics.mean(row["cancelled_window_pairs"] for row in subset),
        "cancelled_share_of_affected": statistics.mean(
            row["cancelled_window_pairs"]
            / max(1e-9, 0.5 * (row["affected_new_starts"] + row["affected_old_starts"]))
            for row in subset
        ),
        "mean_affected_new_starts": statistics.mean(row["affected_new_starts"] for row in subset),
        "mean_affected_old_starts": statistics.mean(row["affected_old_starts"] for row in subset),
        "queries_with_changed_counts": sum(row["queries_with_changed_counts"] for row in subset),
        "queries_with_unchanged_counts": sum(row["queries_with_unchanged_counts"] for row in subset),
        "phrases_with_unchanged_counts_but_moved_positions": sum(
            row["queries_with_changed_occurrence_positions"] for row in subset
        ),
        "query_transitions": len(subset) * 128,
        "mean_build_share_of_incumbent": statistics.mean(
            row["alignment_us"] / max(1e-9, min(row["baseline_a_us"], row["baseline_c_us"]))
            for row in subset
        ),
    }
    for key, column in (
        ("headroom_e_pct", "mean_candidate_e_us"),
        ("headroom_f_pct", "mean_candidate_f_us"),
        ("headroom_h_pct", "mean_oracle_h_us"),
    ):
        summary[key] = 100.0 * (1.0 - summary[column] / summary["mean_incumbent_us"])
    summary["mean_no_cancellation_units"] = statistics.mean(
        row["no_cancellation_units"] for row in subset
    )
    summary["mean_cancellation_specific_units"] = statistics.mean(
        row["cancellation_specific_units"] for row in subset
    )
    # The cancellation-specific opportunity is a *modelled* quantity on the same
    # hypothetical conversion as H: it is not measured latency and not a bound.
    summary["cancellation_specific_pct_of_query_incumbent"] = (
        100.0
        * statistics.mean(
            row["candidate_f_query_us"]
            * row["cancellation_specific_units"]
            / max(1e-9, row["candidate_f_units"])
            for row in subset
        )
        / summary["mean_query_incumbent_us"]
    )
    # ``F - H`` mixes a factor-of-two accounting difference with cancellation.
    # It is retained for continuity and labelled a composite modelled difference.
    summary["composite_modelled_difference_pct"] = (
        100.0
        * (summary["mean_query_candidate_f_us"] - summary["mean_oracle_h_us"])
        / summary["mean_query_incumbent_us"]
    )
    # The gold ceiling is a query-stage work estimate, so the like-for-like
    # comparison is against the query-stage incumbent, not the full cost.
    summary["headroom_h_query_pct"] = 100.0 * (
        1.0 - summary["mean_oracle_h_us"] / summary["mean_query_incumbent_us"]
    )
    return summary


def read_rows(directory):
    with (Path(directory) / "measurements.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def coerce(row):
    """CSV round-trip types: ints stay ints, floats stay floats.

    Native numeric values keep their own type.  ``int(value)`` must not be
    tried first on a float: it truncates rather than failing, which silently
    destroyed fractional gold-ceiling estimates.
    """
    out = {}
    for key, value in row.items():
        if key is None:
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = value
            continue
        try:
            out[key] = int(value)
        except (TypeError, ValueError):
            try:
                out[key] = float(value)
            except (TypeError, ValueError):
                out[key] = value
    return out


def merge(directories, out_dir, seed, transitions):
    """Merge per-family partial runs into one artifact set, recomputing summaries."""
    rows = []
    engine = {}
    disposition = None
    for directory in directories:
        rows.extend(coerce(row) for row in read_rows(directory))
        partial = json.loads((Path(directory) / "results.json").read_text())
        engine.update(partial.get("engine_controls", {}))
        disposition = partial.get("authentic_workload_disposition", disposition)
        if partial.get("protocol_sha256") != protocol_digest():
            raise SystemExit(f"protocol digest mismatch in {directory}")
    order = {name: index for index, name in enumerate(FAMILIES)}
    rows.sort(key=lambda row: (order.get(row["corpus_id"], 99), row["step"]))

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "measurements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    protocol = json.loads(PROTOCOL.read_text())
    families = sorted({row["corpus_id"] for row in rows}, key=lambda name: order.get(name, 99))
    result = {
        "audit": "phase-0.2a-edit-impact",
        "schema": 1,
        "protocol_sha256": protocol_digest(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "base_commit": protocol["base_commit"],
        "base_tree": protocol["base_tree"],
        "seed": seed,
        "transitions_per_family": transitions,
        "repeats": REPEATS,
        "families": {family: summarise(rows, family) for family in families},
        "engine_controls": engine,
        "authentic_families": [],
        "authentic_workload_disposition": disposition,
        "controls_not_executable": {
            "D_prepared_endpoint": "internal to strategy='shared'; charged inside arm C",
            "G_fragment_multiplicity": "needs the external SQLite FTS5 extension and the AP/Clark verse corpora",
            "B_native_fts5_history": "needs the same extension and corpus",
        },
        "labelling": "every row is synthetic; no synthetic row supports a realistic-workload claim",
        "merged_from": [str(Path(directory)) for directory in directories],
    }
    (out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"protocol_sha256": result["protocol_sha256"], "families": result["families"]}, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=HERE)
    parser.add_argument("--transitions", type=int, default=60)
    parser.add_argument("--families", default=",".join(FAMILIES))
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--skip-engine", action="store_true")
    parser.add_argument("--merge", nargs="+", type=Path, default=None, help="merge partial run directories")
    args = parser.parse_args()

    if args.merge:
        merge(args.merge, args.out_dir, args.seed, args.transitions)
        return

    families = [name.strip() for name in args.families.split(",") if name.strip()]
    unknown = [name for name in families if name not in FAMILIES]
    if unknown:
        raise SystemExit(f"unknown family {unknown}")
    if args.transitions > 200:
        raise SystemExit("declared screening limit is 200 transitions per family")

    rows = []
    engine = {}
    for family in families:
        family_rows = run_family(family, args.transitions, args.seed)
        rows.extend(family_rows)
        print(f"[audit] {family}: {len(family_rows)} transitions", flush=True)
        if not args.skip_engine:
            engine[family] = engine_cross_check(family, seed=args.seed, generations=args.transitions)
            print(f"[audit] {family}: engine checks {engine[family]['engine_checks']}", flush=True)

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    with (out / "measurements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    protocol = json.loads(PROTOCOL.read_text())
    result = {
        "audit": "phase-0.2a-edit-impact",
        "schema": 1,
        "protocol_sha256": protocol_digest(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "base_commit": protocol["base_commit"],
        "base_tree": protocol["base_tree"],
        "seed": args.seed,
        "transitions_per_family": args.transitions,
        "repeats": REPEATS,
        "families": {family: summarise(rows, family) for family in families},
        "engine_controls": engine,
        "authentic_families": [],
        "authentic_workload_disposition": (
            "BLOCKED: no authentic chronological corpus (CPython, BIPs, AP/Clark, processed "
            "Versions) is present in this environment; R129/R130 hold results JSON only and "
            "experiments/round-120/versioned_evidence.py is absent"
        ),
        "controls_not_executable": {
            "D_prepared_endpoint": "internal to strategy='shared'; charged inside arm C",
            "G_fragment_multiplicity": "needs the external SQLite FTS5 extension and the AP/Clark verse corpora",
            "B_native_fts5_history": "needs the same extension and corpus",
        },
        "labelling": "every row is synthetic; no synthetic row supports a realistic-workload claim",
    }
    (out / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"protocol_sha256": result["protocol_sha256"], "families": result["families"]}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
