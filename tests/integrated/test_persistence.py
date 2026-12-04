"""Interruption, publication and single-writer persistence tests.

These are process-interruption tests, not power-loss tests.  They demonstrate
that a killed writer cannot expose a partially published generation, and that
the last committed generation remains readable.  Power-loss durability depends
on the filesystem honouring fsync/replace ordering and is not claimed here.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

from support import EngineCase

from cdg import Engine, Scope
from cdg.errors import CorruptionError, StorageError

ROOT = Path(__file__).resolve().parents[2]


def run_child(script: str, *args: str) -> subprocess.CompletedProcess:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = f"{ROOT}{os.pathsep}{ROOT / 'tests' / 'integrated'}"
    return subprocess.run(
        [sys.executable, "-c", script, *args],
        capture_output=True,
        text=True,
        env=environment,
        timeout=60,
    )


class VocabularyPublicationTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-persist-")
        self.root = self.case.root
        engine = Engine(self.root, write=True)
        engine.add_revision("doc", "r1", b"alpha")
        engine.commit_generation()
        engine.close()

    def tearDown(self):
        self.case.cleanup()

    def test_crash_after_vocab_before_manifest_leaves_old_generation_readable(self):
        script = """
import os, sys
from cdg import Engine
engine = Engine(sys.argv[1], write=True)
engine.add_revision("doc", "r2", b"beta")
engine._write_manifest = lambda: os._exit(97)
engine.commit_generation()
"""
        completed = run_child(script, str(self.root))
        self.assertEqual(completed.returncode, 97, completed.stderr)
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.current_generation, 1)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 1)
        self.assertEqual(reader.count_phrase("beta", Scope.active()).total_count, 0)
        reader.close()
        # Reopening writable recovers and can publish the pending revision.
        writer = Engine(self.root, write=True)
        writer.add_revision("doc", "r2", b"beta")
        self.assertEqual(writer.commit_generation(), 2)
        self.assertEqual(writer.count_phrase("beta", Scope.active()).total_count, 1)
        writer.close()

    def test_crash_before_manifest_does_not_publish_a_shared_blob(self):
        engine = Engine(self.root / "shared-crash", write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "r1", b"alpha beta")
        engine.commit_generation()
        engine.close()
        script = """
import os, sys
from cdg import Engine
engine = Engine(sys.argv[1], write=True, shared_index=True, compact_shared=True)
engine.add_revision("doc", "r2", b"alpha gamma")
engine._write_manifest = lambda: os._exit(97)
engine.commit_generation()
"""
        completed = run_child(script, str(self.root / "shared-crash"))
        self.assertEqual(completed.returncode, 97, completed.stderr)
        reader = Engine(self.root / "shared-crash", write=False)
        self.assertEqual(reader.count_phrase("gamma", Scope.active()).total_count, 0)
        self.assertEqual(reader.count_phrase("beta", Scope.active()).total_count, 1)
        reader.close()
        writer = Engine(self.root / "shared-crash", write=True, shared_index=True, compact_shared=True)
        writer.add_revision("doc", "r2", b"alpha gamma")
        self.assertEqual(writer.commit_generation(), 2)
        self.assertEqual(writer.count_phrase("gamma", Scope.active()).total_count, 1)
        writer.close()

    def test_new_vocabulary_snapshot_does_not_replace_the_old_one(self):
        writer = Engine(self.root, write=True)
        old_digest = writer._generations[1]["vocab_sha256"]
        writer.add_revision("doc", "r2", b"beta")
        writer.commit_generation()
        new_digest = writer._generations[2]["vocab_sha256"]
        self.assertNotEqual(old_digest, new_digest)
        self.assertTrue(writer._vocab_snapshot_path(old_digest).exists())
        self.assertTrue(writer._vocab_snapshot_path(new_digest).exists())
        writer.close()

    def test_failed_manifest_publish_can_be_retried_without_a_generation_gap(self):
        writer = Engine(self.root, write=True)
        writer.add_revision("doc", "r2", b"beta")
        original = writer._write_manifest

        def fail():
            raise StorageError("injected manifest failure")

        writer._write_manifest = fail
        with self.assertRaises(StorageError):
            writer.commit_generation()
        self.assertEqual(writer.current_generation, 1)
        writer._write_manifest = original
        self.assertEqual(writer.commit_generation(), 2)
        self.assertEqual(writer.count_phrase("beta", Scope.active()).total_count, 1)
        writer.close()
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.current_generation, 2)
        reader.close()

    def test_partial_manifest_temp_is_ignored(self):
        (self.root / "manifest.json.tmp").write_bytes(b'{"schema": 1, "trunc')
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 1)
        reader.close()


class WriterLockTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-lock-")
        self.root = self.case.root
        self.engine = Engine(self.root, write=True)

    def tearDown(self):
        self.engine.close()
        self.case.cleanup()

    def test_losing_writer_cannot_mutate_the_winner_source_tail(self):
        self.engine.add_revision("doc", "r1", b"alpha")
        self.engine.commit_generation()
        pack = self.root / "sources.pack"
        with open(pack, "ab") as handle:
            handle.write(b"\x01partial-tail")
        before = pack.read_bytes()
        script = """
import sys
from cdg import Engine
from cdg.errors import StorageError
try:
    Engine(sys.argv[1], write=True)
except StorageError:
    raise SystemExit(3)
raise SystemExit(0)
"""
        completed = run_child(script, str(self.root))
        self.assertEqual(completed.returncode, 3, completed.stdout + completed.stderr)
        self.assertEqual(pack.read_bytes(), before)

    def test_second_process_writer_is_rejected(self):
        script = """
import sys
from cdg import Engine
from cdg.errors import StorageError
try:
    Engine(sys.argv[1], write=True)
except StorageError:
    raise SystemExit(3)
raise SystemExit(0)
"""
        completed = run_child(script, str(self.root))
        self.assertEqual(completed.returncode, 3, completed.stdout + completed.stderr)
        self.engine.add_revision("doc", "r1", b"alpha")
        self.engine.commit_generation()
        self.assertEqual(self.engine.count_phrase("alpha", Scope.active()).total_count, 1)


class SourceRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-source-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def _build(self):
        engine = Engine(self.root, write=True)
        engine.add_revision("doc", "r1", b"alpha beta")
        engine.add_revision("doc", "r2", b"alpha gamma")
        engine.commit_generation()
        engine.close()

    def test_trailing_partial_record_is_ignored_then_repaired(self):
        self._build()
        pack = self.root / "sources.pack"
        valid = pack.read_bytes()
        pack.write_bytes(valid + b"\x01short")
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 1)
        reader.close()
        self.assertEqual(pack.stat().st_size, len(valid) + 6)
        writer = Engine(self.root, write=True)
        self.assertEqual(pack.stat().st_size, len(valid))
        writer.add_revision("doc", "r3", b"delta")
        writer.commit_generation()
        self.assertEqual(writer.count_phrase("delta", Scope.active()).total_count, 1)
        writer.close()
        self.assertEqual(pack.stat().st_size > len(valid), True)

    def test_unreferenced_complete_torn_record_is_ignored_then_repaired(self):
        self._build()
        pack = self.root / "sources.pack"
        valid = pack.read_bytes()
        payload = b"torrent"
        # Full declared length, valid tag, but a digest that does not match the
        # payload and is not referenced by the manifest.
        with open(pack, "ab") as handle:
            handle.write(b"\x01" + b"\x00" * 32 + bytes([len(payload)]) + payload)
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 1)
        reader.close()
        writer = Engine(self.root, write=True)
        self.assertEqual(pack.stat().st_size, len(valid))
        writer.close()

    def test_committed_complete_torn_record_is_rejected_on_open(self):
        self._build()
        pack = self.root / "sources.pack"
        data = bytearray(pack.read_bytes())
        # Keep the record length and digest header intact but corrupt its payload.
        data[-1] ^= 0x01
        pack.write_bytes(bytes(data))
        with self.assertRaises(CorruptionError):
            Engine(self.root, write=False)
        with self.assertRaises(CorruptionError):
            Engine(self.root, write=True)

    def test_truncated_committed_source_is_rejected_on_open(self):
        self._build()
        pack = self.root / "sources.pack"
        data = pack.read_bytes()
        pack.write_bytes(data[:-4])
        with self.assertRaises(CorruptionError):
            Engine(self.root, write=False)
        with self.assertRaises(CorruptionError):
            Engine(self.root, write=True)

    def test_unreferenced_orphan_digest_stays_unservable(self):
        self._build()
        pack = self.root / "sources.pack"
        # A complete but unreferenced record is not evidence for any revision.
        import hashlib

        payload = b"orphan"
        with open(pack, "ab") as handle:
            handle.write(b"\x01" + hashlib.sha256(payload).digest() + bytes([len(payload)]) + payload)
        reader = Engine(self.root, write=False)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 1)
        digest = hashlib.sha256(payload).hexdigest()
        with self.assertRaises(CorruptionError):
            reader.source_bytes(digest)
        with self.assertRaises(CorruptionError):
            reader.source_span(digest, 0, len(payload))
        reader.close()


if __name__ == "__main__":
    unittest.main()
