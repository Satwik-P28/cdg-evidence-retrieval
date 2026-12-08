"""Negative control: a suite whose cases are all skipped must never pass.

The reproduction runner treats this as failure, not as a passing suite with an
empty body.  See ``tests/test_reproduce_runner.py``.
"""

import unittest


class AllSkipped(unittest.TestCase):
    def test_alpha(self):
        self.skipTest("fixture: deliberately skipped")

    def test_beta(self):
        self.skipTest("fixture: deliberately skipped")

    def test_gamma(self):
        self.skipTest("fixture: deliberately skipped")
