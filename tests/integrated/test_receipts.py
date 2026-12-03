"""Receipt issuance, recomputation, tampering and stale-evidence rejection."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path

from support import EngineCase

from cdg import Engine, Scope
from cdg.errors import (
    CorruptionError,
    ReceiptVerificationError,
    SchemaError,
    StaleEvidenceError,
    UnsupportedOperation,
)
from cdg.receipts import build_receipt, canonical_bytes

REVISIONS = [
    ("doc", "r1", b"a a a a a"),
    ("doc", "r2", b"a a b a a a"),
    ("notes", "n1", b"c d c d"),
]


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-receipt-")
        self.root = self.case.root
        self.engine = Engine(self.root, write=True)
        for document_id, revision_id, source in REVISIONS:
            self.engine.add_revision(document_id, revision_id, source)
        self.engine.commit_generation()

    def tearDown(self):
        try:
            self.engine.close()
        finally:
            self.case.cleanup()

    def issue(self, phrase="a a", scope=None):
        return self.engine.count_phrase(
            phrase, scope or Scope.active(), receipt=True
        )

    def test_issue_verify_and_read_evidence(self):
        result = self.issue()
        self.assertIsNotNone(result.receipt_id)
        report = self.engine.verify_receipt(result.receipt_id)
        self.assertTrue(report["verified"])
        self.assertEqual(report["occurrences"], result.total_count)
        evidence = self.engine.read_evidence(result.receipt_id)
        self.assertEqual(evidence[("doc", "r2")], b"a a b a a a")
        self.assertEqual(self.engine.verify_all_receipts(), 1)

    def test_receipt_chain_and_survival_across_generations(self):
        first = self.issue()
        self.engine.add_revision("doc", "r3", b"a a a")
        self.engine.commit_generation()
        second = self.issue()
        self.assertNotEqual(first.receipt_id, second.receipt_id)
        self.assertEqual(self.engine.verify_all_receipts(), 2)
        # The older receipt still recomputes against its own pinned generation.
        self.assertTrue(self.engine.verify_receipt(first.receipt_id)["verified"])

    def test_unknown_receipt_is_rejected(self):
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt("0" * 64)

    def test_modified_receipt_object_is_rejected(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        stored["body"]["total_count"] = 999
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(stored)

    def test_forged_but_well_formed_receipt_is_rejected(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["generation_digest"] = "f" * 64
        forged = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(forged)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_forged_count_is_rejected(self):
        self.issue()
        stored = deepcopy(self.engine._receipt_log.get(self.engine._receipt_log.last_id))
        body = deepcopy(stored["body"])
        body["results"][0]["count"] = 100
        body["total_count"] = sum(entry["count"] for entry in body["results"])
        forged = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(forged)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_forged_span_digest_is_rejected(self):
        self.issue()
        stored = deepcopy(self.engine._receipt_log.get(self.engine._receipt_log.last_id))
        body = deepcopy(stored["body"])
        body["results"][0]["byte_spans_sha256"] = "a" * 64
        forged = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(forged)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_tampered_log_is_rejected_on_reopen(self):
        self.issue()
        self.engine.close()
        log = self.root / "receipts.log"
        lines = log.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        record["body"]["total_count"] += 1
        lines[0] = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(ReceiptVerificationError):
            Engine(self.root, write=False)

    def test_corrupt_source_blob_is_detected(self):
        result = self.issue()
        digest = self.engine.revision("doc", "r2").source_sha256
        pack = self.root / "sources.pack"
        raw = bytearray(pack.read_bytes())
        offset, _length = self.engine._sources._index[digest]
        raw[offset] ^= 0x01
        pack.write_bytes(bytes(raw))
        with self.assertRaises(CorruptionError):
            self.engine.verify_receipt(result.receipt_id)

    def test_corrupt_frame_is_detected(self):
        result = self.issue()
        self.engine.close()
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        frame_sha = manifest["documents"]["doc"]["revisions"][1]["frame_sha256"]
        frame = self.root / "frames" / frame_sha[:2] / f"{frame_sha}.bin"
        frame.write_bytes(frame.read_bytes()[:-3])
        reopened = Engine(self.root, write=False)
        with self.assertRaises(CorruptionError):
            reopened.verify_receipt(result.receipt_id)
        reopened.close()

    def _forge(self, body):
        forged = build_receipt(body, self.engine._receipt_log.last_id)
        self.engine._receipt_log.append(forged)
        return forged

    def test_receipt_omitting_a_selected_revision_is_rejected(self):
        result = self.issue("a", Scope.all_history())
        self.assertEqual(len(result.entries), 2)
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["results"] = body["results"][:1]
        body["total_count"] = sum(entry["count"] for entry in body["results"])
        forged = self._forge(body)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])
        with self.assertRaises(ReceiptVerificationError):
            self.engine.read_evidence(forged["receipt_id"])
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_all_receipts()

    def test_receipt_with_duplicate_result_is_rejected(self):
        result = self.issue("a", Scope.all_history())
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["results"] = [body["results"][0], body["results"][0]]
        body["total_count"] = sum(entry["count"] for entry in body["results"])
        with self.assertRaises(ReceiptVerificationError):
            self._forge(body)

    def test_receipt_naming_a_revision_outside_its_scope_is_rejected(self):
        result = self.issue("a", Scope.all_history())
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        # r1 is superseded under active at generation 1; only r2 is live.
        body["scope"] = {"kind": "active", "generation": body["generation"]}
        forged = self._forge(body)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_receipt_cannot_claim_active_after_its_revision_is_superseded(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        self.engine.add_revision("doc", "r3", b"a a a")
        self.engine.commit_generation()
        body = deepcopy(stored["body"])
        generation = self.engine._generations[2]
        body["generation"] = 2
        body["generation_digest"] = generation["digest"]
        body["vocab_sha256"] = generation["vocab_sha256"]
        body["scope"] = {"kind": "active", "generation": 2}
        forged = self._forge(body)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_range_receipt_verifies_after_later_generations(self):
        result = self.issue("a", Scope.revision_range(0, 99))
        pinned = self.engine._select(Scope.revision_range(0, 99), 1)
        self.engine.add_revision("doc", "r3", b"a a a")
        self.engine.commit_generation()
        self.assertTrue(self.engine.verify_receipt(result.receipt_id)["verified"])
        later = self.engine._select(Scope.revision_range(0, 99), 2)
        self.assertEqual({record["revision_id"] for record in pinned}, {"r1", "r2", "n1"})
        self.assertIn("r3", {record["revision_id"] for record in later})

    def test_receipt_for_range_scope(self):
        result = self.engine.count_phrase("a a", Scope.revision_range(0, 2), receipt=True)
        self.assertEqual(sorted((entry.revision_id, entry.count) for entry in result.entries),
                         [("r1", 4), ("r2", 3)])
        report = self.engine.verify_receipt(result.receipt_id)
        self.assertEqual(report["occurrences"], 7)

    def test_manifest_tamper_is_detected_on_open(self):
        self.issue()
        self.engine.close()
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        manifest["generations"][1]["digest"] = "0" * 64
        (self.root / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")), encoding="utf-8"
        )
        with self.assertRaises(CorruptionError):
            Engine(self.root, write=False)

    def test_read_only_cannot_issue(self):
        self.engine.close()
        reader = Engine(self.root, write=False)
        with self.assertRaises(UnsupportedOperation):
            reader.count_phrase("a a", Scope.active(), receipt=True)
        reader.close()
        self.engine = Engine(self.root, write=False)

    def test_reordered_entries_remain_valid(self):
        result = self.issue("a", Scope.all_history())
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["results"] = list(reversed(body["results"]))
        body["total_count"] = sum(entry["count"] for entry in body["results"])
        reordered = self._forge(body)
        self.assertTrue(self.engine.verify_receipt(reordered["receipt_id"])["verified"])

    def test_tokenizer_fingerprint_mismatch_is_rejected(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["tokenizer"] = "not-this-tokenizer"
        forged = self._forge(body)
        with self.assertRaises(SchemaError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_wrong_generation_vocabulary_identity_is_rejected(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["vocab_sha256"] = "e" * 64
        forged = self._forge(body)
        with self.assertRaises(StaleEvidenceError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_invalid_generation_reference_is_rejected(self):
        result = self.issue()
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["generation"] = 999
        body["scope"] = {"kind": "active", "generation": 999}
        forged = self._forge(body)
        with self.assertRaises((ReceiptVerificationError, StaleEvidenceError)):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_incorrect_range_scope_boundary_is_rejected(self):
        result = self.issue("a", Scope.revision_range(0, 2))
        stored = deepcopy(self.engine._receipt_log.get(result.receipt_id))
        body = deepcopy(stored["body"])
        body["scope"]["end_seq"] = 1
        forged = self._forge(body)
        with self.assertRaises(ReceiptVerificationError):
            self.engine.verify_receipt(forged["receipt_id"])

    def test_receipt_bytes_are_canonical(self):
        result = self.issue()
        stored = self.engine._receipt_log.get(result.receipt_id)
        line = canonical_bytes(stored)
        self.assertEqual(line, canonical_bytes(json.loads(line)))


if __name__ == "__main__":
    unittest.main()
