"""Controlled accounting fixture for the native figure's partial status.

It stands in for ``tests/integrated`` on a host that lacks the external corpus:
every case that can execute here passes and exactly one case is skipped for a
declared, data-dependent reason.  No corpus, extension or compiler is involved;
the only thing under test is how the accounting becomes a figure status.

A suite is discovered with ``pattern="test_*.py"`` inside this directory, so the
module name in the reported test ids is ``test_partial_native``.
"""

import unittest


class PartialNativeFixture(unittest.TestCase):
    def test_alpha(self):
        self.assertEqual(1 + 1, 2)

    def test_beta(self):
        self.assertIn("cdg", "cdg evidence retrieval")

    @unittest.skip("fixture: external corpus absent")
    def test_gamma_requires_external_corpus(self):
        self.fail("the omitted case must never execute")
