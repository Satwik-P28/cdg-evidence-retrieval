"""Anchor-posting candidate generation against exhaustive shared counting.

The anchor method is only allowed to be a faster *candidate generator*; the
complete phrase is still verified token by token, and fully copied windows are
counted by the endpoint row.  These tests include the adversarial case where
every token is equally frequent, so anchor selection offers no advantage.
"""

from __future__ import annotations

import random
import unittest

from cdg.temporal import SharedIndex, count_bruteforce_revision


def occurrences(sequence, phrase):
    m = len(phrase)
    return [
        start
        for start in range(max(0, len(sequence) - m + 1))
        if all(sequence[start + offset] == phrase[offset] for offset in range(m))
    ]


class AnchorSharedTests(unittest.TestCase):
    def test_anchor_count_matches_exhaustive_and_oracle(self):
        rng = random.Random(20261203)
        checked = 0
        for _ in range(400):
            reference = [rng.randrange(5) for _ in range(rng.randrange(0, 40))]
            revision = list(reference)
            for _ in range(rng.randrange(0, 5)):
                if revision and rng.random() < 0.5:
                    revision[rng.randrange(len(revision))] = rng.randrange(5)
                else:
                    at = rng.randrange(len(revision) + 1)
                    revision.insert(at, rng.randrange(5))
            if rng.random() < 0.3 and revision:
                del revision[rng.randrange(len(revision))]
            shared = SharedIndex.build(reference, revision)
            local = shared.local_postings()
            for _ in range(8):
                length = rng.randrange(1, 6)
                if length > len(revision) or not revision:
                    continue
                start = rng.randrange(len(revision) - length + 1)
                phrase = tuple(revision[start : start + length])
                reference_occurrences = occurrences(reference, phrase)
                exhaustive = shared.count(phrase, reference_occurrences, reference)
                expected = count_bruteforce_revision([str(x) for x in revision], [str(x) for x in phrase])
                self.assertEqual(exhaustive, expected)
                for anchor in range(length):
                    token = phrase[anchor]
                    anchor_occurrences = occurrences(reference, (token,))
                    got = shared.count_anchor(
                        phrase,
                        reference_occurrences,
                        reference,
                        anchor,
                        anchor_occurrences,
                        local,
                    )
                    self.assertEqual(got, expected, (phrase, anchor, reference, revision))
                checked += 1
        self.assertGreater(checked, 1000)

    def test_every_token_frequent_is_still_exact(self):
        revision = [7] * 200
        reference = [7] * 180
        shared = SharedIndex.build(reference, revision)
        local = shared.local_postings()
        for length in (1, 2, 3, 8):
            phrase = (7,) * length
            reference_occurrences = occurrences(reference, phrase)
            anchor_occurrences = occurrences(reference, (7,))
            expected = 200 - length + 1
            self.assertEqual(shared.count(phrase, reference_occurrences, reference), expected)
            self.assertEqual(
                shared.count_anchor(
                    phrase,
                    reference_occurrences,
                    reference,
                    length - 1,
                    anchor_occurrences,
                    local,
                ),
                expected,
            )

    def test_anchor_candidates_are_disjoint_from_copied_windows(self):
        reference = list(range(30))
        revision = list(range(10)) + [99] + list(range(10, 30))
        shared = SharedIndex.build(reference, revision)
        phrase = tuple(revision[8:13])
        start = 8
        self.assertFalse(shared.fully_copied(start, len(phrase)))
        # The copied prefix [0,10) and suffix [11,31) each contain fully copied
        # windows; the crossing window is the only non-copied exact occurrence.
        copied = [s for s in range(len(revision) - len(phrase) + 1) if shared.fully_copied(s, len(phrase))]
        self.assertTrue(copied)
        self.assertNotIn(start, copied)


if __name__ == "__main__":
    unittest.main()
