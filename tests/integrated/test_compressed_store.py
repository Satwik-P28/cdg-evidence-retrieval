"""Compressed, query-capable source storage modes.

These tests exercise real Zstandard frames and are skipped when the optional
``zstandard`` package is absent.  The campaign runner uses the pinned virtual
environment where it is installed.
"""

from __future__ import annotations

import hashlib
import json
import random
import unittest
from pathlib import Path

from support import EngineCase

import cdg.oracle as oracle
from cdg import Engine, Scope
from cdg.compressed_store import INDEX_MAGIC, INDEX_RECORD, content_defined_chunks, _zstd
from cdg.postings import read_uvarint, uvarint_bytes
from cdg.errors import CorruptionError, SchemaError

ZSTD = _zstd is not None


@unittest.skipUnless(ZSTD, "zstandard optional dependency is not installed")
class CompressedStoreTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-compress-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def build(self, root: Path, mode: str, frame_size: int = 512):
        engine = Engine(
            root,
            write=True,
            source_mode=mode,
            source_frame_size=frame_size,
        )
        revisions = [
            ("doc", "r1", "alpha beta gamma alpha beta".encode("utf-8")),
            ("doc", "r2", "préface αβγ alpha beta gamma alpha βeta".encode("utf-8")),
            ("doc", "r3", b"alpha beta gamma " * 100),
        ]
        for document_id, revision_id, source in revisions:
            engine.add_revision(document_id, revision_id, source)
        engine.commit_generation()
        return engine, revisions

    def test_every_mode_reconstructs_exact_bytes_and_spans(self):
        rng = random.Random(20261203)
        for mode in ("whole", "fixed", "cdc"):
            with self.subTest(mode=mode):
                engine, revisions = self.build(self.root / mode, mode)
                for _document, _revision, source in revisions:
                    digest = hashlib.sha256(source).hexdigest()
                    self.assertEqual(engine.source_bytes(digest), source)
                    for _ in range(20):
                        start = rng.randrange(len(source) + 1)
                        end = rng.randrange(start, len(source) + 1)
                        self.assertEqual(engine.source_span(digest, start, end), source[start:end])
                for document_id, revision_id, source in revisions:
                    tokens = oracle.tokenize_reference(source)
                    phrase = " ".join(tokens[:2]) if len(tokens) >= 2 else "x"
                    expected = oracle.count_source_occurrences(source, phrase)
                    result = engine.count_phrase(phrase, Scope.revision_range(0, 99))
                    matched = next(
                        (entry.count for entry in result.entries if entry.revision_id == revision_id),
                        0,
                    )
                    self.assertEqual(matched, expected)
                engine.close()

    def test_historical_generation_and_reopen(self):
        engine, revisions = self.build(self.root / "fixed", "fixed")
        first = engine.revision("doc", "r1").source_sha256
        engine.add_revision("doc", "r4", b"a fresh revision")
        engine.commit_generation()
        engine.close()
        reader = Engine(self.root / "fixed", write=False)
        self.assertEqual(reader.current_generation, 2)
        self.assertEqual(reader.source_bytes(first), revisions[0][2])
        self.assertEqual(reader.count_phrase("alpha beta", Scope.active(generation=1)).total_count, 100)
        self.assertEqual(reader.count_phrase("fresh", Scope.active(generation=1)).total_count, 0)
        self.assertEqual(reader.count_phrase("fresh", Scope.active()).total_count, 1)
        reader.close()

    def test_fixed_frames_read_only_the_covering_frames(self):
        source = b"abcdefghij" * 4096
        engine = Engine(self.root / "bounded", write=True, source_mode="fixed", source_frame_size=512)
        engine.add_revision("doc", "r1", source)
        engine.commit_generation()
        digest = engine.revision("doc", "r1").source_sha256
        engine.reset_source_read_stats()
        span = engine.source_span(digest, 1000, 1010)
        stats = engine.source_read_stats()
        self.assertEqual(span, source[1000:1010])
        self.assertLessEqual(stats["last_frames_read"], 2)
        self.assertLess(stats["last_bytes_read"], len(source) // 2)
        self.assertLessEqual(stats["last_bytes_decompressed"], 1024)
        engine.close()

    def test_whole_mode_reads_the_whole_source_for_a_span(self):
        source = b"abcdefghij" * 4096
        engine = Engine(self.root / "whole-span", write=True, source_mode="whole")
        engine.add_revision("doc", "r1", source)
        engine.commit_generation()
        digest = engine.revision("doc", "r1").source_sha256
        engine.reset_source_read_stats()
        self.assertEqual(engine.source_span(digest, 10, 20), source[10:20])
        self.assertEqual(engine.source_read_stats()["last_bytes_decompressed"], len(source))
        engine.close()

    def test_cdc_is_content_defined_and_deduplicates_shifted_revisions(self):
        base = (b"the quick brown fox jumps over the lazy dog " * 2000)
        shifted = b"a new prefix " + base
        self.assertEqual(b"".join(content_defined_chunks(base, 4096)), base)
        self.assertEqual(b"".join(content_defined_chunks(shifted, 4096)), shifted)
        engine = Engine(self.root / "cdc-dedup", write=True, source_mode="cdc", source_frame_size=4096)
        engine.add_revision("doc", "r1", base)
        engine.add_revision("doc", "r2", shifted)
        engine.commit_generation()
        stats = engine.storage_stats()
        # Most of the shifted revision is byte-identical content; Cdc frames
        # should be shared rather than duplicated.
        self.assertLess(stats.components["source_frames"], 2 * len(base) // 2)
        self.assertLess(stats.components["source_frames"], len(base) + len(shifted))
        engine.close()

    def test_fixed_frames_deduplicate_identical_suffixes(self):
        first = b"abcd" * 4096
        second = first + b"tail"
        engine = Engine(self.root / "fixed-dedup", write=True, source_mode="fixed", source_frame_size=1024)
        engine.add_revision("doc", "r1", first)
        engine.add_revision("doc", "r2", second)
        engine.commit_generation()
        stats = engine.storage_stats()
        self.assertLess(stats.components["source_frames"], len(first) + len(second))
        engine.close()

    def test_legacy_mapping_migrates_atomically_and_is_idempotent(self):
        engine, _revisions = self.build(self.root / "legacy", "fixed")
        engine.close()
        manifest_path = self.root / "legacy" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        for document in manifest["documents"].values():
            for record in document["revisions"]:
                record.pop("source_map_sha256", None)
        manifest_path.write_text(json.dumps(manifest, sort_keys=True) + "\n")
        # Legacy stores remain readable: the mapping is checksummed on disk.
        reader = Engine(self.root / "legacy", write=False)
        self.assertEqual(reader.count_phrase("alpha beta", Scope.active()).total_count, 100)
        reader.close()
        writer = Engine(self.root / "legacy", write=True)
        report = writer.migrate_legacy_source_mappings()
        self.assertEqual(report["migrated"], 3)
        self.assertEqual(writer.migrate_legacy_source_mappings()["migrated"], 0)
        writer.close()
        migrated = json.loads(manifest_path.read_text())
        self.assertTrue(
            all(
                "source_map_sha256" in record
                for document in migrated["documents"].values()
                for record in document["revisions"]
            )
        )
        reader = Engine(self.root / "legacy", write=False)
        self.assertEqual(reader.count_phrase("alpha beta", Scope.active()).total_count, 100)
        reader.close()

    def test_interrupted_legacy_migration_leaves_previous_manifest(self):
        engine, _revisions = self.build(self.root / "legacy-torn", "fixed")
        engine.close()
        manifest_path = self.root / "legacy-torn" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        for document in manifest["documents"].values():
            for record in document["revisions"]:
                record.pop("source_map_sha256", None)
        manifest_path.write_text(json.dumps(manifest, sort_keys=True) + "\n")
        original = manifest_path.read_bytes()
        writer = Engine(self.root / "legacy-torn", write=True)
        from unittest import mock
        with mock.patch.object(writer, "_write_manifest", side_effect=OSError("simulated interruption")):
            with self.assertRaises(OSError):
                writer.migrate_legacy_source_mappings()
        writer.close()
        self.assertEqual(manifest_path.read_bytes(), original)
        reader = Engine(self.root / "legacy-torn", write=False)
        self.assertEqual(reader.count_phrase("alpha beta", Scope.active()).total_count, 100)
        reader.close()

    def test_migrated_mapping_rejects_a_later_swap(self):
        engine, revisions = self.build(self.root / "legacy-swap", "fixed")
        engine.close()
        manifest_path = self.root / "legacy-swap" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        for document in manifest["documents"].values():
            for record in document["revisions"]:
                record.pop("source_map_sha256", None)
        manifest_path.write_text(json.dumps(manifest, sort_keys=True) + "\n")
        writer = Engine(self.root / "legacy-swap", write=True)
        self.assertEqual(writer.migrate_legacy_source_mappings()["migrated"], 3)
        writer.close()
        # Swap two committed frame mappings while preserving the index checksum.
        engine = Engine(self.root / "legacy-swap", write=False)
        first = hashlib.sha256(revisions[0][2]).hexdigest()
        second = hashlib.sha256(revisions[1][2]).hexdigest()
        first_frames = engine._sources._sources[first]["frames"]
        second_frames = engine._sources._sources[second]["frames"]
        engine.close()
        index = self.root / "legacy-swap" / "source_index.bin"
        data = index.read_bytes()
        offset = len(INDEX_MAGIC)
        records = []
        while offset < len(data):
            assert data[offset] == INDEX_RECORD
            offset += 1
            length, offset = read_uvarint(data, offset)
            payload = data[offset : offset + length]
            offset += length + 32
            records.append(json.loads(payload))
        for record in records:
            if record["source"] == first:
                record["frames"] = list(second_frames)
        blob = bytearray(INDEX_MAGIC)
        for record in records:
            encoded = json.dumps(
                record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")
            blob.append(INDEX_RECORD)
            blob += uvarint_bytes(len(encoded))
            blob += encoded
            blob += hashlib.sha256(encoded).digest()
        index.write_bytes(bytes(blob))
        with self.assertRaises(CorruptionError):
            Engine(self.root / "legacy-swap", write=False)

    def test_tampered_compressed_frame_is_rejected(self):
        engine, _ = self.build(self.root / "tamper", "fixed")
        digest = engine.revision("doc", "r3").source_sha256
        frame_digest = next(iter(engine._sources._sources[digest]["frames"]))[0]
        offset = engine._sources._frames[frame_digest][0]
        pack = engine._sources.pack_path
        raw = bytearray(pack.read_bytes())
        raw[offset] ^= 0x01
        pack.write_bytes(bytes(raw))
        with self.assertRaises(CorruptionError):
            engine.source_bytes(digest)
        engine.close()

    def test_swapped_source_mapping_is_rejected_on_open(self):
        engine, revisions = self.build(self.root / "swap", "fixed")
        first = hashlib.sha256(revisions[0][2]).hexdigest()
        second = hashlib.sha256(revisions[1][2]).hexdigest()
        first_frames = engine._sources._sources[first]["frames"]
        second_frames = engine._sources._sources[second]["frames"]
        self.assertNotEqual(first_frames, second_frames)
        engine.close()
        index = self.root / "swap" / "source_index.bin"
        data = index.read_bytes()
        offset = len(INDEX_MAGIC)
        records = []
        while offset < len(data):
            assert data[offset] == INDEX_RECORD
            offset += 1
            length, offset = read_uvarint(data, offset)
            payload = data[offset : offset + length]
            offset += length + 32
            records.append(json.loads(payload))
        for record in records:
            if record["source"] == first:
                record["frames"] = list(second_frames)
        blob = bytearray(INDEX_MAGIC)
        for record in records:
            encoded = json.dumps(
                record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")
            blob.append(INDEX_RECORD)
            blob += uvarint_bytes(len(encoded))
            blob += encoded
            blob += hashlib.sha256(encoded).digest()
        index.write_bytes(bytes(blob))
        with self.assertRaises(CorruptionError):
            Engine(self.root / "swap", write=False)

    def test_unreferenced_torn_frame_at_eof_is_ignored_then_repaired(self):
        engine, revisions = self.build(self.root / "torn-tail", "fixed")
        engine.close()
        pack = self.root / "torn-tail" / "source_frames.pack"
        valid = pack.read_bytes()
        payload = b"torn"
        # Complete declared length and tag, but neither compressed nor raw
        # digest matches.  No committed mapping references this frame.
        with open(pack, "ab") as handle:
            handle.write(b"\x01" + b"\x00" * 64 + bytes([len(payload), len(payload)]) + payload)
        reader = Engine(self.root / "torn-tail", write=False)
        digest = hashlib.sha256(revisions[0][2]).hexdigest()
        self.assertEqual(reader.source_bytes(digest), revisions[0][2])
        reader.close()
        writer = Engine(self.root / "torn-tail", write=True)
        self.assertEqual(pack.stat().st_size, len(valid))
        writer.close()

    def test_committed_torn_final_frame_is_rejected_on_open(self):
        engine, revisions = self.build(self.root / "torn-committed", "fixed")
        engine.close()
        pack = self.root / "torn-committed" / "source_frames.pack"
        raw = bytearray(pack.read_bytes())
        raw[-1] ^= 0x01
        pack.write_bytes(bytes(raw))
        with self.assertRaises(CorruptionError):
            Engine(self.root / "torn-committed", write=False)
        with self.assertRaises(CorruptionError):
            Engine(self.root / "torn-committed", write=True)

    def test_tampered_index_checksum_is_rejected_on_open(self):
        engine, _ = self.build(self.root / "index-tamper", "fixed")
        engine.close()
        index = self.root / "index-tamper" / "source_index.bin"
        raw = bytearray(index.read_bytes())
        raw[-1] ^= 0x01
        index.write_bytes(bytes(raw))
        with self.assertRaises(CorruptionError):
            Engine(self.root / "index-tamper", write=False)

    def test_trailing_frame_pack_bytes_are_ignored_and_repaired(self):
        engine, revisions = self.build(self.root / "trailing", "fixed")
        engine.close()
        pack = self.root / "trailing" / "source_frames.pack"
        valid = pack.read_bytes()
        pack.write_bytes(valid + b"\x01garbage")
        reader = Engine(self.root / "trailing", write=False)
        digest = hashlib.sha256(revisions[0][2]).hexdigest()
        self.assertEqual(reader.source_bytes(digest), revisions[0][2])
        reader.close()
        writer = Engine(self.root / "trailing", write=True)
        self.assertEqual(pack.stat().st_size, len(valid))
        writer.close()

    def test_wrong_requested_mode_is_rejected(self):
        engine, _ = self.build(self.root / "wrong-mode", "fixed")
        engine.close()
        with self.assertRaises(SchemaError):
            Engine(self.root / "wrong-mode", write=False, source_mode="raw")
        with self.assertRaises(SchemaError):
            Engine(self.root / "wrong-mode", write=False, source_mode="cdc")
        raw = Engine(self.root / "raw-store", write=True)
        raw.add_revision("doc", "r1", b"alpha")
        raw.commit_generation()
        raw.close()
        with self.assertRaises(SchemaError):
            Engine(self.root / "raw-store", write=False, source_mode="fixed")

    def test_compressed_store_is_substantially_smaller_than_raw(self):
        source = (b"the same repeated documentation line with words\n" * 2000)
        raw = Engine(self.root / "raw-size", write=True)
        raw.add_revision("doc", "r1", source)
        raw.add_revision("doc", "r2", source + b"unique tail")
        raw.commit_generation()
        raw_bytes = raw.storage_stats().durable_bytes
        raw.close()
        compressed = Engine(self.root / "z-size", write=True, source_mode="cdc", source_frame_size=4096)
        compressed.add_revision("doc", "r1", source)
        compressed.add_revision("doc", "r2", source + b"unique tail")
        compressed.commit_generation()
        compressed_bytes = compressed.storage_stats().durable_bytes
        compressed.close()
        self.assertLess(compressed_bytes, raw_bytes * 0.7)


if __name__ == "__main__":
    unittest.main()
