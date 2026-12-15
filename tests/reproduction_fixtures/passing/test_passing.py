"""Positive control: a small suite that really executes its cases."""

import unittest


class Passing(unittest.TestCase):
    def test_one(self):
        self.assertEqual(sum(range(5)), 10)

    def test_two(self):
        self.assertEqual(sorted([3, 1, 2]), [1, 2, 3])
