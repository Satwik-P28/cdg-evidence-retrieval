"""Correctness tests for CDG-RQ-003.

The mandatory sweep is exhaustive: every binary sequence of length 0 through 7
(255), every ordered pair (65,025), every binary phrase of length 1 through 4
(30), which is 1,950,750 comparisons against the independent brute-force oracle
in ``oracle.py``.  Any mismatch is reported with a reproducible witness.

Two supplementary sweeps reuse the same pairs: one with an empty alignment (the
algorithm must degrade to a full signed window dictionary) and one with L = 8
(the maximum length larger than every query length).

Targeted tests cover the cases named in the protocol.
"""

from __future__ import annotations

import itertools
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import oracle  # noqa: E402
import sbc as sbc_module  # noqa: E402
import baselines  # noqa: E402


def binary_sequences(max_length: int = 7):
    sequences = []
    for length in range(max_length + 1):
        for tokens in itertools.product((0, 1), repeat=length):
            sequences.append(tokens)
    return sequences


def binary_phrases(max_length: int = 4):
    phrases = []
    for length in range(1, max_length + 1):
        for tokens in itertools.product((0, 1), repeat=length):
            phrases.append(tokens)
    return phrases


def mismatch_report(old, new, regions, L, phrase, got, want):
    return (
        f"old={list(old)} new={list(new)} L={L} phrase={list(phrase)} "
        f"got={got} want={want} regions={[(r.ref_start, r.ref_end, r.rev_start) for r in regions]}"
    )


class ExhaustiveSweep(unittest.TestCase):
    """The mandatory 1,950,750-comparison sweep."""

    def test_exhaustive_len0to7_pairs_phrases1to4(self):
        L = 4
        phrases = binary_phrases(4)
        self.assertEqual(len(phrases), 30)
        sequences = binary_sequences(7)
        self.assertEqual(len(sequences), 255)
        comparisons = 0
        mismatches = 0
        for old in sequences:
            for new in sequences:
                regions = sbc_module.alignment_difflib(old, new)
                structure = sbc_module.SBC(old, new, regions, L)
                for phrase in phrases:
                    got = structure.query(phrase)
                    want = oracle.count_difference(old, new, phrase)
                    comparisons += 1
                    if got != want:
                        mismatches += 1
                        if mismatches <= 5:
                            self.fail(
                                mismatch_report(old, new, regions, L, phrase, got, want)
                            )
        self.assertEqual(mismatches, 0)
        self.assertEqual(comparisons, 1950750)

    def test_exhaustive_null_alignment(self):
        """No cancellation at all: must reduce to a full signed window dictionary."""
        L = 4
        phrases = binary_phrases(4)
        sequences = binary_sequences(7)
        comparisons = 0
        for old in sequences:
            for new in sequences:
                structure = sbc_module.SBC(old, new, (), L)
                # No alignment cancellation is possible, but equal whole blocks
                # on the two sides can still cancel (Lemma 4); only the answers
                # are asserted, never the cancellation count.
                for phrase in phrases:
                    got = structure.query(phrase)
                    want = oracle.count_difference(old, new, phrase)
                    comparisons += 1
                    if got != want:
                        self.fail(mismatch_report(old, new, (), L, phrase, got, want))
        self.assertEqual(comparisons, 1950750)

    def test_exhaustive_L8(self):
        """L larger than every query length, with real alignments."""
        L = 8
        phrases = binary_phrases(4)
        sequences = binary_sequences(7)
        comparisons = 0
        for old in sequences:
            for new in sequences:
                regions = sbc_module.alignment_difflib(old, new)
                structure = sbc_module.SBC(old, new, regions, L)
                for phrase in phrases:
                    got = structure.query(phrase)
                    want = oracle.count_difference(old, new, phrase)
                    comparisons += 1
                    if got != want:
                        self.fail(
                            mismatch_report(old, new, regions, L, phrase, got, want)
                        )
        self.assertEqual(comparisons, 1950750)


class TargetedCases(unittest.TestCase):
    """Boundary and edit-shape cases named in the protocol."""

    L = 4

    def check(self, old, new, L=None, regions=None):
        L = self.L if L is None else L
        if regions is None:
            regions = sbc_module.alignment_difflib(old, new)
        structure = sbc_module.SBC(old, new, regions, L)
        decoded = sbc_module.SBC.from_bytes(structure.encode())
        for length in range(1, L + 1):
            for phrase in self.phrases(old, new, length):
                want = oracle.count_difference(old, new, phrase)
                self.assertEqual(
                    structure.query(phrase),
                    want,
                    mismatch_report(old, new, regions, L, phrase, structure.query(phrase), want),
                )
                self.assertEqual(decoded.query(phrase), want, "serialisation round trip")
        return structure

    @staticmethod
    def phrases(old, new, length):
        seen = set()
        out = []
        for sequence in (old, new):
            for start in range(max(0, len(sequence) - length + 1)):
                phrase = tuple(sequence[start : start + length])
                if phrase not in seen:
                    seen.add(phrase)
                    out.append(phrase)
        return out

    def test_empty_and_identical(self):
        self.check((), ())
        self.check((), (1, 0, 1))
        self.check((1, 0, 1), ())
        self.check((0, 1, 0, 1, 0), (0, 1, 0, 1, 0))
        self.check((0, 1, 0, 1, 0), (0, 1, 0, 1, 0), L=8)

    def test_repeated_tokens(self):
        self.check((0, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0), L=4)
        self.check((0, 0, 0, 0, 0), (0, 0, 0, 0, 0, 0, 0, 0), L=4)
        self.check((0,) * 12, (0,) * 11, L=5)

    def test_adjacent_edits(self):
        self.check((0, 1, 0, 1, 0, 1, 0, 1), (0, 0, 1, 1, 0, 1, 0, 1), L=4)
        self.check((1, 1, 1, 1, 1, 0), (1, 1, 0, 1, 1, 0), L=4)

    def test_overlapping_edit_neighbourhoods(self):
        old = (0, 1, 0, 0, 1, 1, 0, 1, 0, 0, 1, 0)
        new = (1, 0, 0, 1, 0, 1, 1, 0, 0, 1, 0, 1)
        self.check(old, new, L=6)

    def test_full_replacement(self):
        self.check((0, 0, 0, 0), (1, 1, 1, 1, 1), L=4)
        self.check((0, 1, 0, 1), (1, 0, 1, 0, 1, 0), L=4)

    def test_moved_content(self):
        old = (0, 1, 1, 0, 1, 0, 0, 1, 1, 0)
        new = (0, 1, 0, 0, 1, 1, 1, 0, 0, 1)
        self.check(old, new, L=4)
        old = (1, 0, 1, 0, 0, 0, 1, 0)
        new = (1, 0, 0, 0, 1, 0, 1, 0)
        self.check(old, new, L=3)

    def test_overlapping_occurrences(self):
        self.check((0,) * 9, (0,) * 8, L=4)
        self.check((1, 1, 1, 0, 1, 1, 1, 1), (1, 1, 0, 1, 1, 1, 1), L=4)

    def test_zero_count_phrases(self):
        structure = self.check((0, 0, 0, 1), (0, 0, 1, 1), L=4)
        self.assertEqual(structure.query((1, 1, 1, 1)), 0)
        self.assertEqual(structure.query((0, 1, 1, 0)), 0)

    def test_phrase_longer_than_sequences(self):
        structure = self.check((0, 1), (0, 1, 0), L=4)
        long_phrase = (0, 1, 0, 1)
        self.assertEqual(structure.query(long_phrase), 0)
        self.assertEqual(structure.query((0, 1, 0)), 1)

    def test_endpoint_edits(self):
        self.check((1, 0, 1, 0, 1), (0, 0, 1, 0, 1), L=4)  # edit at position 0
        self.check((0, 1, 0, 1, 0), (0, 1, 0, 1, 1), L=4)  # edit at last token
        self.check((0, 0, 1, 0, 1, 0), (0, 0, 1, 0, 1, 0, 1), L=4)  # append

    def test_truncated_contexts(self):
        # Document shorter than L on both sides.
        self.check((0, 1), (1, 0), L=8)
        self.check((0, 0, 1), (0, 1), L=8)
        structure = sbc_module.SBC((0, 1), (0, 1, 0), (), 8)
        self.assertEqual(structure.query((0,)), 1)

    def test_phrase_longer_than_L_rejected(self):
        structure = sbc_module.SBC((0, 1, 0), (0, 1, 0), (), 2)
        with self.assertRaises(ValueError):
            structure.query((0, 1, 0))

    def test_non_maximal_alignment_is_sound(self):
        old = (0, 1, 0, 1, 0, 1)
        new = (0, 1, 1, 1, 0, 1)
        # A deliberately weak alignment: only one short equal region is given.
        regions = (sbc_module.Region(0, 2, 0),)
        structure = sbc_module.SBC(old, new, regions, 3)
        for length in (1, 2, 3):
            for phrase in self.phrases(old, new, length):
                self.assertEqual(
                    structure.query(phrase),
                    oracle.count_difference(old, new, phrase),
                )

    def test_composition_identity(self):
        first = (0, 1, 0, 1, 0)
        second = (0, 1, 0, 0, 1, 0)
        third = (1, 0, 1, 0, 0, 1, 0)
        L = 3
        ab = sbc_module.SBC(first, second, sbc_module.alignment_difflib(first, second), L)
        bc = sbc_module.SBC(second, third, sbc_module.alignment_difflib(second, third), L)
        ac = sbc_module.SBC(first, third, sbc_module.alignment_difflib(first, third), L)
        for length in (1, 2, 3):
            for phrase in self.phrases(first, third, length):
                self.assertEqual(ac.query(phrase), ab.query(phrase) + bc.query(phrase))

    def test_size_bound(self):
        old = (0, 1, 0, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 0)
        new = (1, 0, 0, 1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1)
        for L in (1, 2, 3, 4, 6, 8):
            structure = sbc_module.SBC(old, new, sbc_module.alignment_difflib(old, new), L)
            self.assertLessEqual(
                structure.stored_symbols,
                3 * structure.affected_starts + 4 * (L - 1),
                f"size bound violated at L={L}",
            )


class OracleImplementationsAgree(unittest.TestCase):
    """The brute-force oracle and the C-level oracle must agree."""

    def test_fast_oracle_matches_bruteforce(self):
        import random

        rng = random.Random(20261209)
        for _ in range(400):
            length = rng.randint(0, 40)
            old = tuple(rng.randrange(4) for _ in range(length))
            new = tuple(rng.randrange(4) for _ in range(rng.randint(0, 40)))
            for _ in range(6):
                m = rng.randint(1, 5)
                side = old if rng.random() < 0.5 else new
                if len(side) < m:
                    continue
                start = rng.randrange(0, len(side) - m + 1)
                phrase = side[start : start + m]
                self.assertEqual(
                    oracle.count_difference(old, new, phrase),
                    oracle.count_difference_fast(old, new, phrase),
                    f"old={old} new={new} phrase={phrase}",
                )


class BaselineArmsAgree(unittest.TestCase):
    """Every arm must implement the same contract on a small corpus."""

    def test_all_arms_match_oracle(self):
        L = 4
        cases = [
            ((0, 1, 0, 1, 0, 1, 0), (0, 1, 1, 1, 0, 1, 0)),
            ((0, 0, 0, 0), (0, 0, 0)),
            ((1,), (0, 1, 0)),
            ((), (0, 1, 1)),
            ((0, 1, 0, 1), (1, 0, 1, 0)),
        ]
        for old, new in cases:
            regions = sbc_module.alignment_difflib(old, new)
            arms = {
                name: baselines.build_arm(name, old, new, regions, L)
                for name in ("A", "B", "C", "D", "E", "E2", "F")
            }
            for length in range(1, L + 1):
                for phrase in TargetedCases.phrases(old, new, length):
                    want = oracle.count_difference(old, new, phrase)
                    for name, arm in arms.items():
                        self.assertEqual(
                            arm.query(phrase),
                            want,
                            f"arm {name} old={old} new={new} phrase={phrase}",
                        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
