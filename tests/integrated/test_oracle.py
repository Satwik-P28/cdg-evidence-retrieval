"""Oracle contract tests: definitional counts, overlaps, empty inputs."""

from __future__ import annotations

import random
import unittest

import cdg.oracle as oracle
from cdg.errors import InvalidQuery

from support import oracle_count, random_tokens, tokens_source


class OracleTests(unittest.TestCase):
    def test_overlapping_occurrences_are_counted(self):
        tokens = ["a"] * 5
        self.assertEqual(oracle.count_occurrences(tokens, ["a", "a"]), 4)
        self.assertEqual(oracle.count_occurrences(tokens, ["a"]), 5)
        self.assertEqual(oracle.count_occurrences(tokens, ["a"] * 5), 1)
        self.assertEqual(oracle.count_occurrences(tokens, ["a"] * 6), 0)

    def test_starts_are_ascending_and_complete(self):
        tokens = ["a", "b", "a", "b", "a", "b"]
        self.assertEqual(oracle.occurrence_starts(tokens, ["a", "b"]), [0, 2, 4])
        self.assertEqual(oracle.occurrence_starts(tokens, ["b", "a"]), [1, 3])

    def test_empty_document(self):
        self.assertEqual(oracle.count_occurrences([], ["a"]), 0)
        self.assertEqual(oracle.occurrence_starts([], ["a"]), [])

    def test_empty_phrase_is_rejected(self):
        with self.assertRaises(InvalidQuery):
            oracle.count_occurrences(["a"], [])
        with self.assertRaises(InvalidQuery):
            oracle.occurrence_starts(["a"], [])

    def test_source_level_oracle_counts_multibyte(self):
        source = "Café 東京 café 東京".encode("utf-8")
        self.assertEqual(oracle.count_source_occurrences(source, "café 東京"), 2)
        self.assertEqual(oracle.count_source_occurrences(source, "CAFÉ"), 2)
        self.assertEqual(oracle.tokenize_reference(source), ("café", "東京", "café", "東京"))
        self.assertEqual(oracle.count_source_occurrences(tokens_source(["a"] * 5), "a a"), 4)

    def test_bruteforce_matches_naive_reference_on_random_input(self):
        rng = random.Random(11)
        for _ in range(500):
            tokens = random_tokens(rng, "ab", 8)
            length = rng.randrange(1, 4)
            phrase = [rng.choice("ab") for _ in range(length)]
            expected = sum(
                1
                for start in range(len(tokens) - length + 1)
                if tokens[start : start + length] == phrase
            )
            self.assertEqual(oracle_count(tokens, phrase), expected)

    def test_oracle_does_not_import_candidate_layers(self):
        source = (oracle.__file__ or "")
        self.assertTrue(source.endswith("oracle.py"))
        with open(source, encoding="utf-8") as handle:
            text = handle.read()
        for forbidden in ("from .postings", "from .temporal", "from .engine", "from .kernels", "bisect"):
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
