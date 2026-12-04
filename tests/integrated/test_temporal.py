"""Shared-reference temporal structure: exact decomposition and controls."""

from __future__ import annotations

import itertools
import random
import unittest

from cdg.errors import CorruptionError, SchemaError
from cdg.kernels import KERNELS, reference_count
from cdg.temporal import Alignment, EqualRegion, SharedIndex, build_shared


def brute(sequence, phrase) -> int:
    m = len(phrase)
    return sum(
        1
        for start in range(max(0, len(sequence) - m + 1))
        if tuple(sequence[start : start + m]) == tuple(phrase)
    )


def starts(sequence, phrase) -> list[int]:
    m = len(phrase)
    return [
        start
        for start in range(max(0, len(sequence) - m + 1))
        if tuple(sequence[start : start + m]) == tuple(phrase)
    ]


def phrases(alphabet, max_length):
    for length in range(1, max_length + 1):
        yield from itertools.product(alphabet, repeat=length)


def sequences(alphabet, max_length):
    for length in range(0, max_length + 1):
        yield from itertools.product(alphabet, repeat=length)


class SharedIndexTests(unittest.TestCase):
    def test_exhaustive_small_pairs(self):
        comparisons = 0
        for reference in sequences((0, 1), 5):
            ref = tuple(reference)
            for revision in sequences((0, 1), 5):
                rev = tuple(revision)
                index = build_shared(ref, rev)
                for phrase in phrases((0, 1), 3):
                    got = index.count(phrase, starts(ref, phrase), ref)
                    want = brute(rev, phrase)
                    self.assertEqual(got, want, (ref, rev, phrase))
                    comparisons += 1
        self.assertGreater(comparisons, 20_000)

    def test_random_longer_histories(self):
        rng = random.Random(292)
        for _ in range(300):
            alphabet = (0, 1, 2)
            ref = tuple(rng.choice(alphabet) for _ in range(rng.randrange(0, 30)))
            rev = list(ref)
            for _ in range(rng.randrange(0, 5)):
                operation = rng.choice(("insert", "delete", "replace", "append"))
                if operation == "insert" and rev:
                    rev.insert(rng.randrange(len(rev) + 1), rng.choice(alphabet))
                elif operation == "delete" and rev:
                    del rev[rng.randrange(len(rev))]
                elif operation == "replace" and rev:
                    rev[rng.randrange(len(rev))] = rng.choice(alphabet)
                else:
                    rev.append(rng.choice(alphabet))
            rev = tuple(rev)
            index = build_shared(ref, rev)
            for length in (1, 2, 3, 4, 8):
                for _ in range(4):
                    if ref:
                        at = rng.randrange(len(ref))
                        phrase = ref[at : at + length]
                    else:
                        phrase = tuple(rng.choice(alphabet) for _ in range(length))
                    if not phrase:
                        continue
                    got = index.count(phrase, starts(ref, phrase), ref)
                    self.assertEqual(got, brute(rev, phrase), (ref, rev, phrase))

    def test_identical_revision_is_all_copied(self):
        ref = (1, 2, 3, 2, 1, 2, 3)
        index = build_shared(ref, ref)
        self.assertEqual(index.local_positions, ())
        for phrase in ((1,), (2, 3), (2, 1, 2)):
            self.assertEqual(index.count(phrase, starts(ref, phrase), ref), brute(ref, phrase))

    def test_empty_reference_and_empty_revision(self):
        empty = build_shared((), ())
        self.assertEqual(empty.count((1,), [], ()), 0)
        index = build_shared((), (7, 8, 7, 8))
        self.assertEqual(index.local_positions, (0, 1, 2, 3))
        self.assertEqual(index.count((7, 8), [], ()), 2)
        reverse = build_shared((1, 2, 3), ())
        self.assertEqual(reverse.count((1,), starts((1, 2, 3), (1,)), (1, 2, 3)), 0)

    def test_phrase_crossing_an_edit_boundary(self):
        # Insertion in the middle: the phrase 'a b' crosses the junction and must
        # be counted by boundary handling, not by the copied row.
        ref = (10, 11, 10, 11, 10, 11)
        rev = (10, 11, 10, 12, 11, 10, 11)
        index = build_shared(ref, rev)
        self.assertGreater(len(index.alignment.regions), 0)
        for phrase in ((10, 11), (11, 10), (10, 12, 11), (12, 11)):
            self.assertEqual(index.count(phrase, starts(ref, phrase), ref), brute(rev, phrase))

    def test_new_and_removed_phrases(self):
        ref = (1, 2, 3, 4, 5)
        rev = (1, 2, 9, 8, 5)
        index = build_shared(ref, rev)
        self.assertEqual(index.count((9, 8), starts(ref, (9, 8)), ref), 1)
        self.assertEqual(index.count((3, 4), starts(ref, (3, 4)), ref), 0)
        self.assertEqual(index.count((4, 5), starts(ref, (4, 5)), ref), 0)

    def test_long_repeated_substrings(self):
        ref = (1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 1)
        rev = (1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 1, 1)
        index = build_shared(ref, rev)
        for length in (1, 2, 3, 4, 5):
            phrase = (1,) * length
            self.assertEqual(index.count(phrase, starts(ref, phrase), ref), brute(rev, phrase))

    def test_copied_row_matches_independent_pair_sum(self):
        rng = random.Random(99)
        for _ in range(100):
            ref = tuple(rng.randrange(3) for _ in range(rng.randrange(0, 20)))
            rev = tuple(rng.randrange(3) for _ in range(rng.randrange(0, 20)))
            index = build_shared(ref, rev)
            for length in (1, 2, 3):
                row = index.alignment.endpoints_for(length)
                occurrences = sorted(rng.choices(range(-2, 22), k=rng.randrange(0, 20)))
                self.assertEqual(
                    reference_count(row, occurrences),
                    sum(
                        coefficient
                        for occurrence in occurrences
                        for endpoint, coefficient in row.pairs()
                        if occurrence < endpoint
                    ),
                )

    def test_alignment_regions_are_token_identical(self):
        rng = random.Random(101)
        for _ in range(200):
            ref = tuple(rng.randrange(2) for _ in range(rng.randrange(0, 24)))
            rev = tuple(rng.randrange(2) for _ in range(rng.randrange(0, 24)))
            index = build_shared(ref, rev)
            for region in index.alignment.regions:
                self.assertEqual(
                    ref[region.ref_start : region.ref_end],
                    rev[region.rev_start : region.rev_end],
                )

    def test_every_kernel_agrees_on_the_row(self):
        ref = (1, 2, 1, 2, 1, 2)
        rev = (1, 2, 9, 1, 2, 1, 2)
        index = build_shared(ref, rev)
        phrase = (1, 2)
        occurrences = starts(ref, phrase)
        expected = brute(rev, phrase)
        for name in KERNELS:
            self.assertEqual(index.count(phrase, occurrences, ref, kernel_name=name), expected, name)

    def test_codec_roundtrip_and_corruption(self):
        index = build_shared((1, 2, 3, 4), (1, 2, 9, 3, 4))
        blob = index.encode()
        decoded = SharedIndex.decode(blob, vocab_size=10)
        self.assertEqual(decoded, index)
        with self.assertRaises(CorruptionError):
            SharedIndex.decode(blob[:-1] + bytes([blob[-1] ^ 1]))
        with self.assertRaises(SchemaError):
            SharedIndex.decode(b"NOTSHARE" + blob[8:])

    def test_invalid_local_complement_is_rejected(self):
        alignment = Alignment((EqualRegion(0, 2, 0),))
        with self.assertRaises(ValueError):
            SharedIndex(4, alignment, (0, 2), (1, 1))
        with self.assertRaises(ValueError):
            SharedIndex(4, alignment, (2,), (1,))

    def test_unsorted_regions_are_rejected(self):
        with self.assertRaises(ValueError):
            Alignment((EqualRegion(2, 4, 0), EqualRegion(0, 2, 2)))


class NoBoundaryControl:
    """Counts only copied-region contributions; must be rejected by the oracle."""

    def count(self, index: SharedIndex, phrase, ref, rev) -> int:
        row = index.alignment.endpoints_for(len(phrase))
        return reference_count(row, starts(ref, phrase))


class NegativeControlTests(unittest.TestCase):
    def test_missing_boundary_handling_is_detected(self):
        cases = [
            ((10, 11, 10, 11), (10, 11, 10, 12, 11, 10, 11), (10, 11)),
            ((1, 2, 3), (1, 2, 3, 4), (3, 4)),
            ((1, 2, 1), (1, 2, 1, 1), (1, 1)),
        ]
        detected = 0
        for ref, rev, phrase in cases:
            index = build_shared(ref, rev)
            want = brute(rev, phrase)
            got = NoBoundaryControl().count(index, phrase, ref, rev)
            if got != want:
                detected += 1
        self.assertEqual(detected, len(cases))


if __name__ == "__main__":
    unittest.main()
