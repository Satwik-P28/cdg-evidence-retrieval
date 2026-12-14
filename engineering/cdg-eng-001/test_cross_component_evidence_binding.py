"""Cross-component evidence binding: generation identity, source bytes, receipts.

This suite addresses exactly one unresolved cross-component invariant, taken from
CDG-ENG-001 Stage 0:

    A receipt issued at generation g, for a phrase query at that pinned
    generation, keeps naming the same revisions and the same source bytes after
    later generations commit a replacement and a deletion; reopening the archive
    read-only still verifies it; and every byte span it certifies slices the
    reconstructed original source bytes so that the slice re-tokenizes to the
    query phrase.

The expected values below come from literal fixtures and from ``cdg.oracle``
(a second tokenizer plus brute-force counting).  Nothing is derived from the
candidate index under test.

Run with::

    python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v

The third test covers a gap that CDG-REP-001 repaired (OD-1): a manifest edit
that rebinds a committed revision's source digest.  The open-time check hashes
every named source, and the token-identity check runs on the first read of the
revision, so the rebound revision is refused before any span is served.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cdg import Engine, Scope  # noqa: E402
from cdg import oracle  # noqa: E402
from cdg.errors import CorruptionError  # noqa: E402

# Deterministic fixture: three tokens, two documents, one phrase that occurs in
# both revisions.  Counts are asserted as literals below.
A1 = b"red green blue green"
B1 = b"green green"
A2 = b"blue red"  # replacement revision for "alpha"
B2_DELETE = "b2"  # tombstone revision id for "beta"
PHRASE = "green"
GREEN = ("green",)

EXPECTED_GEN1 = {("alpha", "a1"): 2, ("beta", "b1"): 2}
EXPECTED_SPANS = {("alpha", "a1"): ((4, 9), (15, 20)), ("beta", "b1"): ((0, 5), (6, 11))}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class EvidenceBindingCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="cdg-eng-001-")
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name) / "engine"

    # ---------------------------------------------------------------- helpers

    def _build_generation_one(self) -> str:
        """Create generation 1 and issue one active-scope receipt for ``green``."""
        engine = Engine(self.root, write=True)
        engine.add_revision("alpha", "a1", A1)
        engine.add_revision("beta", "b1", B1)
        self.assertEqual(engine.commit_generation(), 1)
        result = engine.count_phrase(PHRASE, Scope.active(), receipt=True)
        self.assertEqual(result.generation, 1)
        self.assertEqual(result.total_count, 4)
        self.assertEqual(
            {(entry.document_id, entry.revision_id): entry.count for entry in result.entries},
            EXPECTED_GEN1,
        )
        receipt_id = result.receipt_id
        engine.close()
        return receipt_id

    def _mutate_and_reopen(self, receipt_id: str) -> Engine:
        """Commit a replacement and a deletion, then reopen the archive read-only."""
        writer = Engine(self.root, write=True)
        writer.add_revision("alpha", "a2", A2)
        writer.add_deletion("beta", B2_DELETE)
        self.assertEqual(writer.commit_generation(), 2)
        writer.close()
        reader = Engine(self.root, write=False)
        self.addCleanup(reader.close)
        self.assertEqual(reader.current_generation, 2)
        return reader

    def _manifest(self) -> dict:
        return json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))

    def _write_manifest(self, manifest: dict) -> None:
        (self.root / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _rebind_alpha_a1_to_a2_source(self) -> None:
        """Generation-binding inconsistency: a committed revision names another
        committed revision's source bytes, with every digest left self-consistent."""
        manifest = self._manifest()
        for record in manifest["documents"]["alpha"]["revisions"]:
            if record["revision_id"] == "a1":
                record["source_sha256"] = sha256_hex(A2)
        self._write_manifest(manifest)

    # ------------------------------------------------------------------ test 1

    def test_receipt_binding_survives_replacement_deletion_and_reopen(self):
        receipt_id = self._build_generation_one()
        reader = self._mutate_and_reopen(receipt_id)

        # 1. The receipt still verifies against its own pinned generation.
        report = reader.verify_receipt(receipt_id)
        self.assertTrue(report["verified"])
        self.assertEqual(report["generation"], 1)
        self.assertEqual(report["occurrences"], 4)

        # 2. Evidence bytes are the exact original bytes, not the replacement.
        evidence = reader.read_evidence(receipt_id)
        self.assertEqual(evidence[("alpha", "a1")], A1)
        self.assertEqual(evidence[("beta", "b1")], B1)
        self.assertNotEqual(evidence[("alpha", "a1")], A2)

        # 3. Each certified span slices the reconstructed source bytes and the
        #    slice re-tokenizes to the phrase (independent oracle).
        matches = reader.find_matches(PHRASE, Scope.active(generation=1))
        self.assertEqual(
            {(match.document_id, match.revision_id): match.byte_spans for match in matches},
            EXPECTED_SPANS,
        )
        for match in matches:
            source = reader.source_bytes(match.source_sha256)
            for start, end in match.byte_spans:
                self.assertTrue(0 <= start < end <= len(source))
                self.assertEqual(oracle.tokenize_reference(source[start:end]), GREEN)

        # 4. The counts equal the independent oracle's counts on the original bytes.
        self.assertEqual(
            {(match.document_id, match.revision_id): match.count for match in matches},
            {
                ("alpha", "a1"): oracle.count_source_occurrences(A1, PHRASE),
                ("beta", "b1"): oracle.count_source_occurrences(B1, PHRASE),
            },
        )

        # 5. Generation 2 selects the replacement and drops the deleted document.
        self.assertEqual(reader.count_phrase(PHRASE, Scope.active()).total_count, 0)

    # ------------------------------------------------------------------ test 2

    def test_controlled_payload_corruption_is_rejected_after_reopen(self):
        receipt_id = self._build_generation_one()
        reader = self._mutate_and_reopen(receipt_id)
        reader.close()

        digest = sha256_hex(A1)
        pack = self.root / "sources.pack"
        raw = bytearray(pack.read_bytes())
        index = Engine(self.root, write=False)
        offset, _length = index._sources._index[digest]
        index.close()
        raw[offset] ^= 0x01
        pack.write_bytes(bytes(raw))

        # The raw source store verifies a referenced payload while loading, so
        # rejection happens at open; the receipt path is the fallback and must
        # reject too if the open ever stops checking.  Either stage is correct.
        with self.assertRaises(CorruptionError):
            tampered = Engine(self.root, write=False)
            self.addCleanup(tampered.close)
            tampered.verify_receipt(receipt_id)
            tampered.read_evidence(receipt_id)

    # ------------------------------------------------------------------ test 3

    def test_rebinding_a_revision_source_is_rejected_before_any_span_is_served(self):
        """Repaired gap (CDG-ENG-001 OD-1, CDG-REP-001).

        A manifest-level rebinding of a committed revision's ``source_sha256`` to
        another committed source used to be accepted at open, and an ordinary
        query then returned spans that no longer sliced the bytes
        ``source_bytes`` returns.  The open-time check now hashes every source a
        live revision names; the token-identity comparison runs on the first
        read of the revision.  This test pins the exit condition: the rebound
        revision is refused before it can serve a span.
        """
        receipt_id = self._build_generation_one()
        reader = self._mutate_and_reopen(receipt_id)
        reader.close()

        self._rebind_alpha_a1_to_a2_source()

        rebound = Engine(self.root, write=False)
        self.addCleanup(rebound.close)
        with self.assertRaises(CorruptionError):
            rebound.find_matches(PHRASE, Scope.active(generation=1))
        # The receipt path must refuse the same record, and it must refuse it as
        # CorruptionError: verify_receipt recomputes every entry's count through
        # _count_revision, which runs the binding check, so the rebound record is
        # rejected before the recorded source digest is compared.  This pins the
        # exception type the record states, and catches a change that would let a
        # receipt verify against a rebound source.
        with self.assertRaises(CorruptionError):
            rebound.verify_receipt(receipt_id)


if __name__ == "__main__":
    unittest.main()
