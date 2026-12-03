"""Content-addressed source store: dedupe, verification and interruption."""

from __future__ import annotations

import unittest

from support import EngineCase

from cdg.errors import CorruptionError
from cdg.source_store import SourceStore


class SourceStoreTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-source-")
        self.path = self.case.directory / "sources.pack"

    def tearDown(self):
        self.case.cleanup()

    def test_roundtrip_and_dedup(self):
        store = SourceStore(self.path)
        first = store.put(b"exact source bytes")
        second = store.put(b"exact source bytes")
        third = store.put(b"different")
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertEqual(store.blob_count, 2)
        self.assertEqual(store.get(first), b"exact source bytes")
        self.assertEqual(store.get(third), b"different")
        size_after = self.path.stat().st_size
        store.put(b"exact source bytes")
        self.assertEqual(self.path.stat().st_size, size_after)

    def test_reopen_preserves_content(self):
        store = SourceStore(self.path)
        digest = store.put(b"payload")
        reopened = SourceStore(self.path)
        self.assertEqual(reopened.get(digest), b"payload")
        self.assertEqual(reopened.verify_all(), 1)

    def test_missing_blob_is_rejected(self):
        store = SourceStore(self.path)
        with self.assertRaises(CorruptionError):
            store.get("0" * 64)

    def test_tampered_payload_is_detected(self):
        store = SourceStore(self.path)
        digest = store.put(b"abcdefghij")
        raw = bytearray(self.path.read_bytes())
        raw[-1] ^= 0x01
        self.path.write_bytes(bytes(raw))
        with self.assertRaises(CorruptionError):
            store.get(digest)
        with self.assertRaises(CorruptionError):
            SourceStore(self.path)

    def test_truncated_trailing_record_is_ignored_then_repaired(self):
        store = SourceStore(self.path)
        digest = store.put(b"abcdefghij")
        raw = self.path.read_bytes()
        self.path.write_bytes(raw[:-4])
        reader = SourceStore(self.path, writable=False)
        self.assertEqual(reader.blob_count, 0)
        self.assertNotIn(digest, reader)
        with self.assertRaises(CorruptionError):
            reader.get(digest)
        writer = SourceStore(self.path, writable=True)
        self.assertEqual(writer.blob_count, 0)
        self.assertEqual(self.path.read_bytes(), raw[: len(b"CDGSRC1\n")])
        writer.put(b"abcdefghij")
        self.assertEqual(writer.get(digest), b"abcdefghij")

    def test_bad_magic(self):
        self.path.write_bytes(b"NOTTHESTORE")
        with self.assertRaises(CorruptionError):
            SourceStore(self.path)


if __name__ == "__main__":
    unittest.main()
