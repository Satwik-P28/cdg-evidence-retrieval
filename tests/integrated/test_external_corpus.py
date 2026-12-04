"""External corpus loader contract (skipped when the clone is absent)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

import corpus as corpus_module  # noqa: E402

from cdg import tokenizer  # noqa: E402


class ExternalCorpusTests(unittest.TestCase):
    def test_bips_clone_has_distinct_histories_and_exact_token_identity(self):
        try:
            corpus = corpus_module.load("bips")
        except RuntimeError as exc:
            self.skipTest(f"bips clone unavailable: {exc}")
        self.assertEqual(len({revision.document_id for revision in corpus.revisions}), 4)
        self.assertEqual(len(corpus.active), 4)
        self.assertGreaterEqual(len(corpus.revisions), 8)
        for revision in corpus.revisions:
            self.assertEqual(
                tokenizer.tokenize_phrase(" ".join(revision.tokens)), revision.tokens
            )


if __name__ == "__main__":
    unittest.main()
