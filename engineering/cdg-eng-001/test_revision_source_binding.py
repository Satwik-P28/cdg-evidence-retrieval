"""Regression: a rebound revision source digest is rejected at open time.

CDG-REP-001.  The generation digest covers generation summaries, not revision
records, so a C1 edit can point a live revision's ``source_sha256`` at another
committed source and satisfy every open-time check that existed before this
repair.  Queries then returned spans that do not slice the bytes
``source_bytes`` returns.

Two rebindings are covered.  The first names a source with a different token
count.  The second names a source with the *same* token count but different byte
spans, so a count-only check cannot pass it.  The control case shows that the
same archive opens while the manifest is unchanged.

Run with::

    python3 -m unittest engineering/cdg-eng-001/test_revision_source_binding.py -v
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cdg import Engine, Scope  # noqa: E402
from cdg.errors import CorruptionError  # noqa: E402

A1 = b"red green blue green"
B1 = b"green green"
A2 = b"blue red"  # two tokens
G1 = b"green green green green"  # four tokens, like A1, but other spans
PHRASE = "green"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class RevisionSourceBindingCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="cdg-rep-001-")
        self.addCleanup(self._temporary.cleanup)
        self.base = Path(self._temporary.name)
        self.root = self.base / "engine"
        engine = Engine(self.root, write=True)
        engine.add_revision("alpha", "a1", A1)
        engine.add_revision("beta", "b1", B1)
        engine.add_revision("gamma", "g1", G1)
        self.assertEqual(engine.commit_generation(), 1)
        engine.close()
        writer = Engine(self.root, write=True)
        writer.add_revision("alpha", "a2", A2)
        self.assertEqual(writer.commit_generation(), 2)
        writer.close()

    def _copy(self, name: str) -> Path:
        target = self.base / name
        shutil.copytree(self.root, target)
        return target

    def _rebind(self, root: Path, revision_id: str, digest: str) -> None:
        path = root / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        rebound = 0
        for document in manifest["documents"].values():
            for record in document["revisions"]:
                if record["revision_id"] == revision_id:
                    record["source_sha256"] = digest
                    rebound += 1
        self.assertEqual(rebound, 1, f"expected exactly one {revision_id!r} record")
        path.write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def test_unchanged_copy_still_opens_and_answers(self) -> None:
        copy = self._copy("control")
        reader = Engine(copy, write=False)
        self.addCleanup(reader.close)
        self.assertEqual(reader.current_generation, 2)
        spans = {
            (match.document_id, match.revision_id): match.byte_spans
            for match in reader.find_matches(PHRASE, Scope.active(generation=1))
        }
        self.assertEqual(spans[("alpha", "a1")], ((4, 9), (15, 20)))

    def test_rebinding_to_a_source_with_another_token_count_is_rejected(self) -> None:
        copy = self._copy("rebound-count")
        self._rebind(copy, "a1", sha256_hex(A2))
        with self.assertRaises(CorruptionError):
            Engine(copy, write=False)

    def test_rebinding_to_a_source_with_the_same_token_count_is_rejected(self) -> None:
        copy = self._copy("rebound-spans")
        self._rebind(copy, "a1", sha256_hex(G1))
        with self.assertRaises(CorruptionError):
            Engine(copy, write=False)


if __name__ == "__main__":
    unittest.main()
