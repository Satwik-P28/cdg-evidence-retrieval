"""Pin the independent baselines' exact-count contract.

The native FTS5 arm is built from the vendored ``phrasecount.c`` and counted
through ``xInstCount``.  ``highlight()`` would merge overlapping ranges and is
never used.  These tests are skipped, not replaced, when the native build is
unavailable.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

from gap_cursor import GapCursor, encode_body  # noqa: E402


class GapCursorContract(unittest.TestCase):
    def test_overlapping_phrase_is_counted_per_occurrence(self):
        documents = [tuple("a a a a a".split()), tuple("a a b".split())]
        cursor = GapCursor(encode_body(documents), [len(document) for document in documents])
        self.assertEqual(cursor.counts(("a", "a")), [4, 1])

    def test_empty_document(self):
        cursor = GapCursor(encode_body([()]), [0])
        self.assertEqual(cursor.counts(("a",)), [0])


class NativeFts5Contract(unittest.TestCase):
    def _extension(self, work: Path) -> Path | None:
        try:
            import run as benchmark_runner
        except ImportError:  # pragma: no cover - benchmark module present in repo
            return None
        return benchmark_runner.extension_path(work)

    def test_native_extension_counts_four_overlapping_instances(self):
        with tempfile.TemporaryDirectory() as temporary:
            extension = self._extension(Path(temporary))
            if extension is None:
                self.skipTest("native FTS5 extension unavailable (sqlite3ext.h or gcc missing)")
            connection = sqlite3.connect(":memory:")
            try:
                connection.enable_load_extension(True)
                connection.load_extension(str(extension))
                connection.execute("CREATE VIRTUAL TABLE fts USING fts5(body)")
                connection.execute("INSERT INTO fts VALUES ('a a a a a')")
                row = connection.execute(
                    "SELECT phrase_count(fts) FROM fts WHERE fts MATCH ?", ('"a a"',)
                ).fetchone()
                self.assertEqual(row[0], 4)
            finally:
                connection.close()

    def test_unicode61_keeps_diacritics_distinct(self):
        with tempfile.TemporaryDirectory() as temporary:
            extension = self._extension(Path(temporary))
            if extension is None:
                self.skipTest("native FTS5 extension unavailable (sqlite3ext.h or gcc missing)")
            connection = sqlite3.connect(":memory:")
            try:
                connection.enable_load_extension(True)
                connection.load_extension(str(extension))
                connection.execute(
                    "CREATE VIRTUAL TABLE fts USING fts5(body, content='', "
                    "tokenize=\"unicode61 remove_diacritics 0 tokenchars '_'\")"
                )
                connection.execute(
                    "INSERT INTO fts(rowid, body) VALUES (1, ?)", ("é e élan e",)
                )
                def count(phrase):
                    return connection.execute(
                        "SELECT phrase_count(fts) FROM fts WHERE fts MATCH ?",
                        ('"' + phrase + '"',),
                    ).fetchone()[0]
                self.assertEqual(count("é"), 1)
                self.assertEqual(count("e"), 2)
            finally:
                connection.close()

    def test_native_source_counts_through_xinstcount(self):
        source = (ROOT / "benchmarks" / "integrated" / "phrasecount.c").read_text(encoding="utf-8")
        self.assertIn("xInstCount", source)
        self.assertNotIn("highlight(", source.split("static void phrase_count")[1])


if __name__ == "__main__":
    unittest.main()
