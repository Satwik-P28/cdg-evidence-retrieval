"""Negative control: an expected-failure case is not a passing reproduction."""

import unittest


class ExpectedFailure(unittest.TestCase):
    def test_executes_and_passes(self):
        self.assertEqual(1 + 1, 2)

    @unittest.expectedFailure
    def test_known_broken(self):
        self.assertEqual(1 + 1, 3)
