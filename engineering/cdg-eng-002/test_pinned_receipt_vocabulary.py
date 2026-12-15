"""CDG-ENG-002 — pinned-generation receipt vocabulary.

Case R is the correctness regression. It must fail against the pre-repair
implementation and pass against the corrected one, without changing the test.
Cases 1-6 are the accepted acceptance list from review round 5 and
`engineering/cdg-eng-001/proposed-assignments.md`.

Case R is deliberately written as a positive assertion: a historical receipt,
issued after the vocabulary grew, must verify. It never expects
`StaleEvidenceError`, because an expectation of failure cannot also be the
acceptance condition for the fix. The legacy-defect fixture in case 6 is the
only place where an invalid receipt is kept failing.

Generation numbering: the engine creates an empty generation 0 when it is
opened for writing, so the first content commit is generation 1 and the second
is generation 2. The test derives both indices from the engine instead of
hard-coding them.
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

# Generation 1 holds a known query match and a small vocabulary.
GEN1_REVISIONS = (
    ("doc", "r1", b"alpha beta alpha"),
    ("notes", "n1", b"gamma delta"),
)
# Generation 2 introduces tokens the vocabulary has not seen before.
GEN2_REVISIONS = (("doc", "r2", b"zulu yak alpha"),)

PHRASE = "alpha"


class EngineCase:
    """Temporary engine root with deterministic cleanup."""

    def __init__(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="cdg-eng-002-"))
        self.root = self.directory / "engine"

    def cleanup(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)


def build_grown(case: EngineCase) -> Engine:
    """Two content commits; the second one adds unseen vocabulary."""
    engine = Engine(case.root, write=True)
    for document_id, revision_id, source in GEN1_REVISIONS:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    for document_id, revision_id, source in GEN2_REVISIONS:
        engine.add_revision(document_id, revision_id, source)
    engine.commit_generation()
    return engine


class PinnedReceiptVocabularyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = EngineCase()
        self.engine = build_grown(self.case)
        self.current = self.engine.current_generation
        self.historical = self.current - 1

    def tearDown(self) -> None:
        try:
            self.engine.close()
        except Exception:  # pragma: no cover - already closed
            pass
        self.case.cleanup()

    # ------------------------------------------------------------- helpers

    def generation_vocab(self, generation: int) -> str:
        return self.engine._generations[generation]["vocab_sha256"]

    def issue(self, generation: int):
        result = self.engine.count_phrase(
            PHRASE, Scope.active(generation), receipt=True
        )
        self.assertIsNotNone(result.receipt_id)
        return result, self.engine._receipt_log.get(result.receipt_id)

    def assert_body_digest(self, receipt, generation: int) -> None:
        self.assertEqual(
            receipt["body"]["vocab_sha256"],
            self.generation_vocab(generation),
            "the receipt must carry the selected generation's vocabulary digest",
        )

    def log_lines(self, receipt_id: str) -> list[str]:
        log = self.case.root / "receipts.log"
        return [
            line
            for line in log.read_text(encoding="utf-8").splitlines()
            if receipt_id in line
        ]

    # ------------------------------------------------- case R (regression)

    def test_case_r_historical_receipt_issued_after_vocabulary_growth_verifies(
        self,
    ) -> None:
        # Steps 2 and 3: the second generation exists and its vocabulary differs.
        self.assertNotEqual(
            self.generation_vocab(self.historical), self.generation_vocab(self.current)
        )
        self.assertNotEqual(
            self.engine._vocab_sha256, self.generation_vocab(self.historical)
        )

        # Neither generation's commitment may change because of issuance.
        digests_before = [record["digest"] for record in self.engine._generations]
        vocab_before = [record["vocab_sha256"] for record in self.engine._generations]
        log_path = self.case.root / "receipts.log"
        log_before = log_path.read_bytes() if log_path.exists() else b""

        # Step 4: issue a NEW receipt that explicitly targets the historical
        # generation, after the vocabulary has grown.
        result, receipt = self.issue(self.historical)
        self.assertEqual(receipt["body"]["generation"], self.historical)
        self.assert_body_digest(receipt, self.historical)

        self.assertEqual(
            [record["digest"] for record in self.engine._generations], digests_before
        )
        self.assertEqual(
            [record["vocab_sha256"] for record in self.engine._generations],
            vocab_before,
        )
        log_after = log_path.read_bytes()
        self.assertTrue(log_after.startswith(log_before))
        self.assertEqual(
            len(log_after.splitlines()), len(log_before.splitlines()) + 1
        )

        # Step 5: verify it immediately. This is the assertion that fails
        # before the repair and passes after it.
        report = self.engine.verify_receipt(result.receipt_id)
        self.assertTrue(report["verified"])
        self.assertEqual(report["generation"], self.historical)
        self.assertEqual(report["occurrences"], result.total_count)

    # --------------------------------------------------- accepted cases 1-6

    def test_case_1_current_generation_issuance_verifies(self) -> None:
        result, receipt = self.issue(self.current)
        self.assert_body_digest(receipt, self.current)
        report = self.engine.verify_receipt(result.receipt_id)
        self.assertTrue(report["verified"])
        self.assertEqual(report["generation"], self.current)

    def test_case_2_historical_issuance_verifies_immediately_and_after_reopen(
        self,
    ) -> None:
        result, receipt = self.issue(self.historical)
        self.assert_body_digest(receipt, self.historical)
        self.assertTrue(self.engine.verify_receipt(result.receipt_id)["verified"])

        self.engine.close()
        self.engine = Engine(self.case.root, write=False)
        self.assertTrue(self.engine.verify_receipt(result.receipt_id)["verified"])
        evidence = self.engine.read_evidence(result.receipt_id)
        self.assertEqual(evidence[("doc", "r1")], b"alpha beta alpha")

    def test_case_3_pending_vocabulary_changes_verify(self) -> None:
        # Uncommitted revision: its tokens are in memory but not in a generation.
        self.engine.add_revision("doc", "r3", b"oscar papa alpha")
        self.assertNotEqual(
            self.engine._vocab_sha256, self.generation_vocab(self.current)
        )

        current_result, current_receipt = self.issue(self.current)
        self.assert_body_digest(current_receipt, self.current)
        self.assertTrue(
            self.engine.verify_receipt(current_result.receipt_id)["verified"]
        )

        historical_result, historical_receipt = self.issue(self.historical)
        self.assert_body_digest(historical_receipt, self.historical)
        self.assertTrue(
            self.engine.verify_receipt(historical_result.receipt_id)["verified"]
        )

    def test_case_4_each_issued_receipt_verifies_immediately(self) -> None:
        issued = [
            self.issue(self.historical)[0],
            self.issue(self.current)[0],
            self.engine.count_phrase(
                PHRASE, Scope.all_history(self.historical), receipt=True
            ),
        ]
        for result in issued:
            self.assertTrue(self.engine.verify_receipt(result.receipt_id)["verified"])

    def test_case_5_verify_all_receipts_over_clean_log(self) -> None:
        self.issue(self.historical)
        self.issue(self.current)
        self.issue(self.historical)
        self.assertEqual(self.engine.verify_all_receipts(), 3)

    def test_case_6_legacy_defect_receipt_is_preserved_and_still_fails(self) -> None:
        result, stored = self.issue(self.historical)

        # The pre-repair implementation wrote the engine's current vocabulary
        # digest into the body. Reproduce that body shape as a separate record.
        # `issued_ns` is moved on by one nanosecond only so the fixture is its
        # own record and not a duplicate id; every field that verification reads
        # is otherwise exactly what the pre-repair release wrote.
        body = deepcopy(stored["body"])
        body["vocab_sha256"] = self.engine._vocab_sha256
        body["issued_ns"] = body["issued_ns"] + 1
        self.assertNotEqual(
            body["vocab_sha256"], self.generation_vocab(self.historical)
        )
        legacy = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(legacy)
        legacy_id = legacy["receipt_id"]
        self.assertNotEqual(legacy_id, result.receipt_id)

        before = self.log_lines(legacy_id)
        self.assertEqual(len(before), 1)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_receipt(legacy_id)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_all_receipts()

        # A later commit must not rewrite, renumber or drop the fixture.
        self.engine.add_revision("notes", "n2", b"echo foxtrot")
        self.engine.commit_generation()
        self.engine.close()
        self.engine = Engine(self.case.root, write=False)

        after = self.log_lines(legacy_id)
        self.assertEqual(before, after)
        self.assertEqual(legacy_id, legacy["receipt_id"])
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_receipt(legacy_id)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
