"""Regression: a rebound revision source digest never serves a wrong span.

CDG-REP-001.  The generation digest covers generation summaries, not revision
records, so a C1 edit can point a live revision's ``source_sha256`` at another
committed source and satisfy every open-time check that existed before this
repair.  Queries then returned spans that do not slice the bytes
``source_bytes`` returns.

The open-time check is cheap: every source a live revision names must hash to
its digest.  The token-identity comparison is deferred to the first read of each
revision, so the tests below open the rebound archive, then require a
``CorruptionError`` before any span is served.  Four rebindings are covered:

1. another source with a different token count;
2. another source with the same token count but different byte spans;
3. the review's counterexample: another source with the same token count and
   the same byte spans, but different token *texts* (``red`` becomes ``xxx``);
4. a compact, frame-less revision rebound to a source with the same layout but
   different copied tokens, which the earlier count-only path did not cover.

The control case shows that the same archive opens and answers while the
manifest is unchanged.

``AcceptedRebindCase`` records the other side of the boundary: two C1 edits that
keep the record self-consistent are accepted, because the check compares the
record with itself and nothing commits the record (V2).  Those tests assert the
served bytes, so they fail the day the archive gains such a commitment.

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
G2 = b"xxx green yyyy green"  # four tokens, same spans as A1, other texts
UPPER = b"RED green blue green"  # same tokens as A1 after casefold
SPACED = b"red\tgreen blue green"  # same tokens as A1 after NFKC
PHRASE = "green"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def set_record_fields(root: Path, revision_id: str, **fields: object) -> None:
    """Rewrite named fields of one revision record, recomputing no commitment."""
    path = root / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    changed = 0
    for document in manifest["documents"].values():
        for record in document["revisions"]:
            if record["revision_id"] == revision_id:
                record.update(fields)
                changed += 1
    assert changed == 1, f"expected exactly one {revision_id!r} record"
    path.write_text(
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def rebind(root: Path, revision_id: str, digest: str) -> None:
    """Point one revision record at another committed source digest."""
    set_record_fields(root, revision_id, source_sha256=digest)


def record_of(root: Path, revision_id: str) -> dict:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for document in manifest["documents"].values():
        for record in document["revisions"]:
            if record["revision_id"] == revision_id:
                return record
    raise AssertionError(f"no record {revision_id!r}")


def match_of(reader: Engine, phrase: str, document_id: str, revision_id: str):
    matches = reader.find_matches(phrase, Scope.active(generation=1))
    return next(
        match
        for match in matches
        if (match.document_id, match.revision_id) == (document_id, revision_id)
    )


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
        engine.add_revision("delta", "d1", G2)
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

    def _assert_no_span_is_served(self, root: Path, phrase: str = PHRASE) -> None:
        # Open succeeds on purpose: the token comparison is deferred to the
        # first read of the revision.  No span may be served from it.
        reader = Engine(root, write=False)
        self.addCleanup(reader.close)
        with self.assertRaises(CorruptionError):
            reader.find_matches(phrase, Scope.active(generation=1))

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
        rebind(copy, "a1", sha256_hex(A2))
        self._assert_no_span_is_served(copy)

    def test_rebinding_to_a_source_with_the_same_count_and_other_spans_is_rejected(self) -> None:
        copy = self._copy("rebound-spans")
        rebind(copy, "a1", sha256_hex(G1))
        self._assert_no_span_is_served(copy)

    def test_rebinding_to_a_source_with_the_same_layout_is_rejected(self) -> None:
        # Review counterexample: four tokens, identical byte spans, so a layout
        # comparison passes.  Only token identity separates the two sources, and
        # find_matches("red") would otherwise return span (0, 3), slicing b"xxx".
        copy = self._copy("rebound-identity")
        rebind(copy, "a1", sha256_hex(G2))
        self._assert_no_span_is_served(copy, "red")


class CompactRevisionSourceBindingCase(unittest.TestCase):
    """A frame-less revision has no full positional frame to compare.

    Its token identity is reconstructed from the reference frame and the shared
    alignment.  The deferred check compares that reconstruction with the source
    the record now names, so a rebound compact revision is refused on first read
    instead of serving spans from the wrong bytes.
    """

    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="cdg-rep-001-compact-")
        self.addCleanup(self._temporary.cleanup)
        self.base = Path(self._temporary.name)
        self.root = self.base / "engine"
        engine = Engine(self.root, write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "r1", b"alpha beta gamma delta")
        engine.add_revision("doc", "r2", b"alpha beta omega delta")
        # A committed source with the same layout as r2 and the same local token
        # at position 2, but a different copied token at position 1.
        engine.add_revision("other", "o1", b"alpha xxx omega delta")
        self.assertEqual(engine.commit_generation(), 1)
        engine.close()

    def _copy(self, name: str) -> Path:
        target = self.base / name
        shutil.copytree(self.root, target)
        return target

    def test_compact_revision_has_no_frame(self) -> None:
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        records = {
            record["revision_id"]: record
            for document in manifest["documents"].values()
            for record in document["revisions"]
        }
        self.assertIsNone(records["r2"]["frame_sha256"])
        self.assertIsNotNone(records["r2"]["shared_sha256"])

    def test_rebound_compact_revision_is_rejected_before_a_span_is_served(self) -> None:
        copy = self._copy("rebound-compact")
        rebind(copy, "r2", sha256_hex(b"alpha xxx omega delta"))
        reader = Engine(copy, write=False)
        self.addCleanup(reader.close)
        with self.assertRaises(CorruptionError):
            reader.find_matches("beta", Scope.all_history())


class AcceptedRebindCase(unittest.TestCase):
    """Rebinds the read-time check cannot refuse, recorded as accepted limits.

    The check compares a record's frame and token count with the source that the
    same record names.  Nothing commits those fields (V2), so an edit that moves
    all of them together stays self-consistent and is accepted.  These tests pin
    the accepted behaviour, and the record cites them: `integrity-contract.md`
    §E4, `fault-model.md` F10 and `guarantee-matrix.json` `violations[V2]`.
    """

    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="cdg-rep-001-limit-")
        self.addCleanup(self._temporary.cleanup)
        self.base = Path(self._temporary.name)
        self.root = self.base / "engine"
        engine = Engine(self.root, write=True)
        engine.add_revision("alpha", "a1", A1)
        engine.add_revision("decoy", "d1", A2)  # two tokens, other texts
        engine.add_revision("upper", "u1", UPPER)  # same texts after casefold
        engine.add_revision("spaced", "s1", SPACED)  # same texts, other bytes
        self.assertEqual(engine.commit_generation(), 1)
        engine.close()

    def _copy(self, name: str) -> Path:
        target = self.base / name
        shutil.copytree(self.root, target)
        return target

    def test_frame_swap_to_another_revisions_pair_is_accepted(self) -> None:
        # Source, frame and token count move together to an existing triple, so
        # the record stays self-consistent and the span comes from decoy/d1.
        copy = self._copy("accepted-frame-swap")
        decoy = record_of(copy, "d1")
        set_record_fields(
            copy,
            "a1",
            source_sha256=decoy["source_sha256"],
            frame_sha256=decoy["frame_sha256"],
            n_tokens=decoy["n_tokens"],
        )
        reader = Engine(copy, write=False)
        self.addCleanup(reader.close)
        match = match_of(reader, "red", "alpha", "a1")
        self.assertEqual(match.byte_spans, ((5, 8),))
        self.assertEqual(reader.source_bytes(match.source_sha256), A2)

    def test_case_variant_rebind_is_accepted_and_serves_the_new_bytes(self) -> None:
        copy = self._copy("accepted-case")
        rebind(copy, "a1", sha256_hex(UPPER))
        reader = Engine(copy, write=False)
        self.addCleanup(reader.close)
        match = match_of(reader, "red", "alpha", "a1")
        self.assertEqual(match.byte_spans, ((0, 3),))
        self.assertEqual(reader.source_bytes(match.source_sha256)[0:3], b"RED")

    def test_separator_variant_rebind_is_accepted_and_serves_the_new_bytes(self) -> None:
        copy = self._copy("accepted-separator")
        rebind(copy, "a1", sha256_hex(SPACED))
        reader = Engine(copy, write=False)
        self.addCleanup(reader.close)
        match = match_of(reader, "red green", "alpha", "a1")
        self.assertEqual(match.byte_spans, ((0, 9),))
        self.assertEqual(reader.source_bytes(match.source_sha256)[0:9], b"red\tgreen")


if __name__ == "__main__":
    unittest.main()
