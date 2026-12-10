"""CDG-ENG-002 — strengthened receipt-preservation evidence (review round 2).

This file is separate from `test_pinned_receipt_vocabulary.py` on purpose. The
original file and its pre-repair and post-repair outputs stay unchanged, so that
before-and-after evidence remains valid. This file adds the preservation checks
that review round 2 asked for:

- case 6 keeps the complete raw receipt-log bytes and the legacy receipt object,
  then checks both after a later commit and a reopen;
- a nonempty valid receipt-log prefix is established before another receipt is
  issued, and issuance must preserve those existing bytes.

The production correction is not touched by this file.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from cdg import Engine, Scope
from cdg.errors import StaleEvidenceError
from cdg.receipts import build_receipt

GEN1_REVISIONS = (
    ("doc", "r1", b"alpha beta alpha"),
    ("notes", "n1", b"gamma delta"),
)
GEN2_REVISIONS = (("doc", "r2", b"zulu yak alpha"),)

PHRASE = "alpha"
VOCABULARY_ERROR = "receipt vocabulary digest disagrees with its generation"


class EngineCase:
    """Temporary engine root with deterministic cleanup."""

    def __init__(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="cdg-eng-002-pres-"))
        self.root = self.directory / "engine"

    def cleanup(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)


def build_grown(case: EngineCase) -> Engine:
    engine = Engine(case.root, write=True)
    for document_id, revision_id, source in GEN1_REVISIONS:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    for document_id, revision_id, source in GEN2_REVISIONS:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    return engine


class ReceiptPreservationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = EngineCase()
        self.engine = build_grown(self.case)
        self.historical = self.engine.current_generation - 1
        self.log_path = self.case.root / "receipts.log"

    def tearDown(self) -> None:
        try:
            self.engine.close()
        except Exception:  # pragma: no cover - already closed
            pass
        self.case.cleanup()

    def issue(self, generation: int):
        result = self.engine.count_phrase(
            PHRASE, Scope.active(generation), receipt=True
        )
        self.assertIsNotNone(result.receipt_id)
        return result, self.engine._receipt_log.get(result.receipt_id)

    def assert_vocabulary_error(self, receipt_id: str) -> None:
        with self.assertRaises(StaleEvidenceError) as caught:
            self.engine.verify_receipt(receipt_id)
        self.assertIn(VOCABULARY_ERROR, str(caught.exception))

    # ------------------------------------------------------------ case 6

    def test_case_6_strengthened_legacy_defect_preservation(self) -> None:
        # A valid receipt exists first, so the log has a real prefix.
        valid_result, _ = self.issue(self.historical)
        self.assertTrue(self.engine.verify_receipt(valid_result.receipt_id)["verified"])

        # Reproduce the body the pre-repair release wrote for a historical
        # generation: the engine's current vocabulary digest.
        stored = self.engine._receipt_log.get(valid_result.receipt_id)
        body = deepcopy(stored["body"])
        body["vocab_sha256"] = self.engine._vocab_sha256
        body["issued_ns"] = body["issued_ns"] + 1
        self.assertNotEqual(
            body["vocab_sha256"],
            self.engine._generations[self.historical]["vocab_sha256"],
        )
        legacy = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(legacy)
        legacy_id = legacy["receipt_id"]

        # Complete raw log bytes and the legacy object, before the later commit.
        log_before = self.log_path.read_bytes()
        legacy_before = deepcopy(legacy)
        self.assertIn(legacy_id.encode("utf-8"), log_before)

        self.assert_vocabulary_error(legacy_id)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_all_receipts()

        # A later commit and a reopen must not touch the log at all.
        self.engine.add_revision("notes", "n2", b"echo foxtrot")
        self.engine.commit_generation()
        self.engine.close()
        self.engine = Engine(self.case.root, write=False)

        self.assertEqual(self.log_path.read_bytes(), log_before)

        reopened = self.engine._receipt_log.get(legacy_id)
        self.assertEqual(reopened["receipt_id"], legacy_before["receipt_id"])
        self.assertEqual(reopened["prev"], legacy_before["prev"])
        self.assertEqual(reopened["body"], legacy_before["body"])
        self.assertEqual(reopened, legacy_before)

        self.assert_vocabulary_error(legacy_id)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_all_receipts()

    # ------------------------------------------- nonempty prefix preservation

    def test_existing_receipt_bytes_survive_new_issuance(self) -> None:
        first, _ = self.issue(self.historical)
        second, _ = self.issue(self.engine.current_generation)
        self.assertTrue(self.engine.verify_receipt(first.receipt_id)["verified"])
        self.assertTrue(self.engine.verify_receipt(second.receipt_id)["verified"])

        log_before = self.log_path.read_bytes()
        self.assertGreater(len(log_before.splitlines()), 0)

        third, _ = self.issue(self.historical)
        log_after = self.log_path.read_bytes()

        self.assertTrue(log_after.startswith(log_before))
        self.assertEqual(
            len(log_after.splitlines()), len(log_before.splitlines()) + 1
        )
        for result in (first, second, third):
            self.assertTrue(self.engine.verify_receipt(result.receipt_id)["verified"])
        self.assertEqual(self.engine.verify_all_receipts(), 3)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
