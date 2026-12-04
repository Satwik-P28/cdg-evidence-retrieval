"""Engine contract: scopes, generations, persistence, limits, concurrency."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from support import EngineCase, span_bytes_exact, tokens_source

from cdg import Engine, Limits, Scope
from cdg.errors import (
    DuplicateRevision,
    InvalidIdentifier,
    InvalidQuery,
    ResourceLimitError,
    StorageError,
    UnknownGeneration,
    UnsupportedOperation,
)

REVISIONS = [
    ("doc", "r1", b"a a a a a"),
    ("doc", "r2", b"a a b a a a"),
    ("notes", "n1", b"c d c d"),
]


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-engine-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def build(self, revisions=REVISIONS, **kwargs) -> Engine:
        engine = Engine(self.root, write=True, **kwargs)
        for document_id, revision_id, source in revisions:
            engine.add_revision(document_id, revision_id, source)
        engine.commit_generation()
        return engine

    def test_counts_survive_reopen(self):
        engine = self.build()
        before = engine.count_phrase("a a", Scope.active())
        engine.close()
        reopened = Engine(self.root, write=False)
        after = reopened.count_phrase("a a", Scope.active())
        self.assertEqual(before.total_count, 3)
        self.assertEqual(after.total_count, before.total_count)
        self.assertEqual(after.generation, before.generation)
        reopened.close()

    def test_active_and_all_history_are_distinct(self):
        engine = self.build()
        active = engine.count_phrase("a a", Scope.active())
        history = engine.count_phrase("a a", Scope.all_history())
        self.assertEqual(active.total_count, 3)  # r2: a a (1) ... a a a (2) => 3
        self.assertEqual(history.total_count, active.total_count + 4)  # r1 contributes 4
        self.assertEqual({entry.revision_id for entry in active.entries}, {"r2"})
        self.assertEqual({entry.revision_id for entry in history.entries}, {"r1", "r2"})
        engine.close()

    def test_revision_range_is_half_open(self):
        engine = self.build()
        self.assertEqual(engine.count_phrase("a a", Scope.revision_range(0, 1)).entries[0].revision_id, "r1")
        self.assertEqual(engine.count_phrase("a a", Scope.revision_range(1, 2)).entries[0].revision_id, "r2")
        self.assertEqual(engine.count_phrase("a a", Scope.revision_range(2, 3)).total_count, 0)
        self.assertEqual(engine.count_phrase("a a", Scope.revision_range(1, 1)).total_count, 0)
        self.assertEqual(engine.count_phrase("a a", Scope.revision_range(0, 3)).total_count, 7)
        engine.close()

    def test_pending_revisions_are_invisible(self):
        engine = self.build()
        engine.add_revision("doc", "r3", b"z z z")
        self.assertEqual(engine.count_phrase("z z", Scope.active()).total_count, 0)
        self.assertEqual(engine.count_phrase("z z", Scope.all_history()).total_count, 0)
        self.assertEqual(engine.count_phrase("z z", Scope.revision_range(0, 99)).total_count, 0)
        engine.commit_generation()
        self.assertEqual(engine.count_phrase("z z", Scope.active()).total_count, 2)
        engine.close()

    def test_deletion_and_recreation(self):
        engine = self.build()
        engine.add_deletion("doc", "d1")
        engine.commit_generation()
        self.assertEqual(engine.count_phrase("a a", Scope.active()).total_count, 0)
        self.assertEqual(engine.count_phrase("a a", Scope.all_history()).total_count, 7)
        self.assertEqual(engine.reference_revision("doc"), "r1")
        engine.add_revision("doc", "r4", b"a a a")
        engine.commit_generation()
        self.assertEqual(engine.count_phrase("a a", Scope.active()).total_count, 2)
        self.assertEqual(engine.count_phrase("a a", Scope.all_history()).total_count, 7 + 2)
        engine.close()

    def test_generation_view_is_pinned(self):
        engine = self.build()
        first = engine.open_generation(engine.current_generation)
        before = first.count_phrase("a a", "active").total_count
        first_digest = first.digest
        engine.add_revision("doc", "r3", b"a a a a")
        engine.commit_generation()
        after_pinned = first.count_phrase("a a", "active").total_count
        after_latest = engine.count_phrase("a a", Scope.active()).total_count
        self.assertEqual(before, after_pinned)
        self.assertEqual(after_latest, 3)
        self.assertEqual(first.digest, first_digest)
        self.assertEqual(len(first.revisions()), 3)
        self.assertEqual(len(engine.open_generation(engine.current_generation).revisions()), 4)
        engine.close()

    def test_idempotent_add_and_conflict(self):
        engine = self.build()
        first = engine.revision("doc", "r1")
        again = engine.add_revision("doc", "r1", b"a a a a a")
        self.assertEqual(first.seq, again.seq)
        with self.assertRaises(DuplicateRevision):
            engine.add_revision("doc", "r1", b"different")
        engine.close()

    def test_invalid_inputs_are_rejected(self):
        engine = self.build()
        with self.assertRaises(InvalidIdentifier):
            engine.add_revision("", "r", b"x")
        with self.assertRaises(InvalidIdentifier):
            engine.add_revision("d", "r\x00", b"x")
        with self.assertRaises(InvalidQuery):
            engine.count_phrase("!!!", Scope.active())
        with self.assertRaises(TypeError):
            engine.count_phrase(3, Scope.active())
        with self.assertRaises(UnknownGeneration):
            engine.open_generation(99)
        with self.assertRaises(ValueError):
            Scope.revision_range(2, 1)
        with self.assertRaises(ValueError):
            Scope("active", start_seq=1)
        engine.close()

    def test_resource_limits(self):
        engine = Engine(self.root, write=True, limits=Limits(max_source_bytes=8, max_phrase_tokens=2))
        with self.assertRaises(ResourceLimitError):
            engine.add_revision("doc", "r1", b"x" * 9)
        engine.add_revision("doc", "r1", b"a a a")
        engine.commit_generation()
        with self.assertRaises(ResourceLimitError):
            engine.count_phrase("a a a", Scope.active())
        engine.close()

    def test_read_only_engine_rejects_writes(self):
        self.build().close()
        reader = Engine(self.root, write=False)
        with self.assertRaises(UnsupportedOperation):
            reader.add_revision("doc", "r9", b"x")
        with self.assertRaises(UnsupportedOperation):
            reader.commit_generation()
        with self.assertRaises(UnsupportedOperation):
            reader.count_phrase("a a", Scope.active(), receipt=True)
        reader.close()

    def test_single_writer_lock(self):
        engine = self.build()
        with self.assertRaises(StorageError):
            Engine(self.root, write=True)
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.count_phrase("a a", Scope.active()).total_count, 3)
        reader.close()
        engine.close()
        reopened = Engine(self.root, write=True)
        reopened.close()

    def test_ranked_retrieval_is_explicitly_unsupported(self):
        engine = self.build()
        with self.assertRaises(UnsupportedOperation):
            engine.ranked_search("a")
        engine.close()

    def test_deterministic_construction(self):
        first = self.build()
        first_manifest = json.loads((self.root / "manifest.json").read_text())
        first.close()
        second_root = self.case.directory / "second"
        second = Engine(second_root, write=True)
        for document_id, revision_id, source in REVISIONS:
            second.add_revision(document_id, revision_id, source)
        second.commit_generation()
        second_manifest = json.loads((second_root / "manifest.json").read_text())
        second.close()
        self.assertEqual(first_manifest["vocab"], second_manifest["vocab"])
        for document_id in first_manifest["documents"]:
            first_records = first_manifest["documents"][document_id]["revisions"]
            second_records = second_manifest["documents"][document_id]["revisions"]
            self.assertEqual(
                [record["frame_sha256"] for record in first_records],
                [record["frame_sha256"] for record in second_records],
            )
        self.assertEqual(
            [generation["digest"] for generation in first_manifest["generations"]],
            [generation["digest"] for generation in second_manifest["generations"]],
        )

    def test_absent_phrase_token_counts_zero(self):
        engine = self.build()
        self.assertEqual(engine.count_phrase("absenttoken9347", Scope.active()).total_count, 0)
        self.assertEqual(engine.find_matches("absenttoken9347", Scope.active()), ())
        engine.close()

    def test_matches_have_exact_utf8_spans(self):
        source = "Café 東京 café 東京".encode("utf-8")
        engine = Engine(self.root, write=True)
        engine.add_revision("u", "u1", source)
        engine.commit_generation()
        matches = engine.find_matches("café 東京", Scope.active())
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].count, 2)
        self.assertTrue(span_bytes_exact(source, "café 東京", matches[0].byte_spans))
        self.assertEqual(matches[0].byte_spans, ((0, 12), (13, 25)))
        engine.close()

    def test_overlapping_matches(self):
        engine = self.build([("doc", "r1", b"a a a a a")])
        matches = engine.find_matches("a a", Scope.active())
        self.assertEqual(matches[0].count, 4)
        self.assertEqual(matches[0].byte_spans, ((0, 3), (2, 5), (4, 7), (6, 9)))
        engine.close()

    def test_shared_strategy_matches_positional(self):
        revisions = [
            ("doc", "r1", b"a b a b a b a b"),
            ("doc", "r2", b"a b a b a b a b a b"),
            ("doc", "r3", b"a b c b a b a b"),
            ("other", "o1", b"b a b a b a"),
        ]
        engine = self.build(revisions, shared_index=True)
        for phrase in ("a b", "b a", "a b a", "b a b", "c b", "a b c", "missing"):
            for scope in (Scope.active(), Scope.all_history(), Scope.revision_range(0, 2)):
                positional = engine.count_phrase(phrase, scope, strategy="positional")
                shared = engine.count_phrase(phrase, scope, strategy="shared")
                self.assertEqual(positional.total_count, shared.total_count, (phrase, scope))
                self.assertEqual(positional.entries, shared.entries, (phrase, scope))
        engine.close()

    def test_shared_strategy_requires_shared_store(self):
        engine = self.build()
        with self.assertRaises(UnsupportedOperation):
            engine.count_phrase("a a", Scope.active(), strategy="shared")
        engine.close()

    def test_source_dedup(self):
        engine = self.build([
            ("a", "r1", b"same bytes"),
            ("b", "r1", b"same bytes"),
            ("c", "r1", b"other bytes"),
        ])
        self.assertEqual(engine._sources.blob_count, 2)
        self.assertEqual(engine._sources.payload_bytes, len(b"same bytes") + len(b"other bytes"))
        engine.close()

    def test_storage_stats_components(self):
        engine = self.build()
        stats = engine.storage_stats()
        for name in (
            "manifest",
            "vocabulary",
            "sources_pack",
            "frames",
            "shared",
            "receipts_log",
            "orphan_frames",
        ):
            self.assertIn(name, stats.components)
        self.assertGreaterEqual(stats.durable_bytes, stats.serialized_index_bytes)
        self.assertEqual(stats.revisions, 3)
        self.assertEqual(stats.generations, 2)
        self.assertGreater(stats.distinct_tokens, 0)
        self.assertEqual(stats.components["orphan_frames"], 0)
        engine.close()

    def test_empty_engine(self):
        engine = Engine(self.root, write=True)
        self.assertEqual(engine.count_phrase("a", Scope.active()).total_count, 0)
        self.assertEqual(engine.generations(), (0,))
        self.assertEqual(engine.commit_generation(), 0)
        engine.close()


if __name__ == "__main__":
    unittest.main()
