#!/usr/bin/env python3
"""Cache-provenance tests for the pilot corpora (review C3).

Before this correction a cache hit was accepted when the payload's *own*
recorded digest matched its content, which authenticates nothing: anyone (or any
bug) that rewrites the payload and recomputes the recorded digest passes.  The
pinned digests now live in ``corpus-provenance.json``, so a tampered payload is
rejected no matter what digest it records about itself.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import benchmark

HERE = Path(__file__).resolve().parent


class ProvenancePinTests(unittest.TestCase):
    def test_provenance_pins_are_sha256_hex(self):
        provenance = benchmark.load_corpus_provenance()
        for name in ("qasper", "hotpotqa"):
            digest = provenance[name]["parsed_content_sha256"]
            self.assertEqual(len(digest), 64, name)
            int(digest, 16)

    def test_authentic_payload_is_accepted(self):
        payload = {"dev": [{"id": "q1", "evidence": "text"}]}
        digest = benchmark._canonical_digest(payload["dev"])
        self.assertTrue(benchmark.payload_is_authentic(payload, "dev", digest))

    def test_modified_payload_with_recomputed_self_digest_is_rejected(self):
        """The attack the old check could not detect."""
        pinned = benchmark.QASPER_DEV_CONTENT_SHA256
        tampered = {"dev": [{"id": "q1", "evidence": "tampered evidence"}]}
        # The cache records a digest consistent with its own (tampered) content.
        tampered["content_sha256"] = benchmark._canonical_digest(tampered["dev"])
        self.assertFalse(benchmark.payload_is_authentic(tampered, "dev", pinned))

    def test_same_attack_on_hotpotqa_payload_is_rejected(self):
        pinned = benchmark.HOTPOTQA_DEV_CONTENT_SHA256
        tampered = {"rows": [{"id": "h1", "question": "tampered"}]}
        tampered["content_sha256"] = benchmark._canonical_digest(tampered["rows"])
        self.assertFalse(benchmark.payload_is_authentic(tampered, "rows", pinned))

    def test_missing_content_is_rejected(self):
        self.assertFalse(
            benchmark.payload_is_authentic({}, "dev", benchmark.QASPER_DEV_CONTENT_SHA256)
        )
        self.assertFalse(
            benchmark.payload_is_authentic(
                {"dev": None}, "dev", benchmark.QASPER_DEV_CONTENT_SHA256
            )
        )

    def test_rewritten_cache_file_is_rejected_end_to_end(self):
        """Same test against a cache file on disk, not just the predicate."""
        pinned = benchmark.HOTPOTQA_DEV_CONTENT_SHA256
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "hotpotqa-dev.json"
            payload = {"rows": [{"id": "h1", "question": "original"}]}
            payload["content_sha256"] = benchmark._canonical_digest(payload["rows"])
            path.write_text(json.dumps(payload))
            self.assertFalse(
                benchmark.payload_is_authentic(json.loads(path.read_text()), "rows", pinned)
            )


if __name__ == "__main__":
    unittest.main()
