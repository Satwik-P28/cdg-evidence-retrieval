"""Partial frame reads: equality, read set, and the integrity trade-off.

Everything here compares against :mod:`cdg.oracle` or against an independent
walk of the frame layout.  Nothing derives an expected answer from the partial
reader itself.

The read-set test is the important one: it fails if the reader fetches a byte it
does not need, or misses a byte the query needs, so a later optimisation cannot
quietly widen the read set back to the whole frame.
"""

from __future__ import annotations

import hashlib
import json
import os
import unittest
import unittest.mock
from bisect import bisect_right
from pathlib import Path

from support import EngineCase

from cdg import Engine, Scope
from cdg.errors import CorruptionError
from cdg.partial_frame import (
    HEADER_BYTES,
    INDEX_FORMAT,
    INDEX_MAGIC,
    MAX_BLOCK_RECORDS,
    MIN_BLOCK_RECORDS,
    FrameBlockIndex,
    build_index,
    scan_frame,
)
from cdg.postings import DIGEST_BYTES, MAGIC, read_uvarint

BLOCK_RECORDS = 8

SOURCE = " ".join(f"w{index}" for index in range(60)) + " tail tail tail"
EDITED = " ".join(f"w{index}" for index in range(60)) + " extra w7 tail"
NOTES = b"alpha beta alpha beta alpha"

REVISIONS = [
    ("doc", "r1", SOURCE.encode("utf-8")),
    ("doc", "r2", EDITED.encode("utf-8")),
    ("notes", "n1", NOTES),
]

QUERIES = (
    "w0",
    "w1 w2",
    "w7 w8 w9",
    "w59 tail tail",
    "w33",
    "alpha",
    "alpha beta",
    "beta alpha",
    "absenttoken9347",
    "tail",
)


def independent_layout(blob: bytes) -> dict:
    """Walk ``cdg-index/1`` here, independently of the module under test."""
    if not blob.startswith(MAGIC):
        raise AssertionError("frame magic")
    offset = len(MAGIC) + 2
    n_tokens, offset = read_uvarint(blob, offset)
    n_distinct, offset = read_uvarint(blob, offset)
    block_size, offset = read_uvarint(blob, offset)
    postings_start = offset
    records = []
    previous_id = -1
    for _ in range(n_distinct):
        start = offset
        delta, offset = read_uvarint(blob, offset)
        token_id = previous_id + delta + 1
        count, offset = read_uvarint(blob, offset)
        if block_size:
            blocks = (count + block_size - 1) // block_size
            for block_index in range(blocks):
                _first, offset = read_uvarint(blob, offset)
                take = min(block_size, count - block_index * block_size)
                for _inner in range(take - 1):
                    _gap, offset = read_uvarint(blob, offset)
        else:
            for _inner in range(count):
                _gap, offset = read_uvarint(blob, offset)
        records.append((token_id, start, offset))
        previous_id = token_id
    postings_end = offset
    spans_start = offset
    span_count, offset = read_uvarint(blob, offset)
    for _ in range(span_count):
        _delta, offset = read_uvarint(blob, offset)
        _length, offset = read_uvarint(blob, offset)
    spans_end = offset
    return {
        "n_tokens": n_tokens,
        "postings_start": postings_start,
        "postings_end": postings_end,
        "spans_start": spans_start,
        "spans_end": spans_end,
        "records": records,
    }


def expected_read_set(blob: bytes, token_ids, block_records: int) -> list[tuple[int, int]]:
    """The exact byte ranges a correct block reader must fetch, computed here."""
    layout = independent_layout(blob)
    records = layout["records"]
    record_ids = [token_id for token_id, _s, _e in records]
    blocks = set()
    for token_id in token_ids:
        if not record_ids or token_id > record_ids[-1]:
            # No record can hold it, so a correct reader fetches no block at all.
            continue
        position = bisect_right(record_ids, token_id) - 1
        if position >= 0:
            blocks.add(position // block_records)
    ranges = [(0, layout["postings_start"])]
    for block in sorted(blocks):
        first = block * block_records
        start = records[first][1]
        following = (first + block_records) * 1
        end = (
            records[following][1]
            if following < len(records)
            else layout["postings_end"]
        )
        ranges.append((start, end))
    return sorted(ranges)


class PartialFrameReadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = EngineCase("cdg-partial-frame-")
        self.full_root = self.case.root / "full"
        self.block_root = self.case.root / "block"
        self.full = self.build(self.full_root, frame_read="full")
        self.block = self.build(
            self.block_root, frame_read="block", frame_block_records=BLOCK_RECORDS
        )

    def tearDown(self) -> None:
        self.full.close()
        self.block.close()
        self.case.cleanup()

    def build(self, root, **kwargs) -> Engine:
        engine = Engine(root, write=True, **kwargs)
        for document_id, revision_id, source in REVISIONS:
            engine.add_revision(document_id, revision_id, source)
        engine.commit_generation()
        return engine

    def records(self):
        return self.full._select(Scope.active(), self.full.current_generation)

    def frame_blob(self, record) -> bytes:
        digest = record["frame_sha256"]
        return (self.full_root / "frames" / digest[:2] / f"{digest}.bin").read_bytes()

    # ------------------------------------------------------------ equality

    def test_partial_count_equals_full_count(self) -> None:
        for phrase in QUERIES:
            expected = self.full.count_phrase(phrase, Scope.active())
            got = self.block.count_phrase(phrase, Scope.active())
            self.assertEqual(got.total_count, expected.total_count, phrase)
            self.assertEqual(
                [(entry.document_id, entry.revision_id, entry.count) for entry in got.entries],
                [(entry.document_id, entry.revision_id, entry.count) for entry in expected.entries],
                phrase,
            )

    def test_token_ids_and_spans_are_unchanged(self) -> None:
        for phrase in QUERIES:
            expected = self.full.find_matches(phrase, Scope.active())
            got = self.block.find_matches(phrase, Scope.active())
            self.assertEqual(
                [(m.document_id, m.revision_id, m.count, m.byte_spans) for m in got],
                [(m.document_id, m.revision_id, m.count, m.byte_spans) for m in expected],
                phrase,
            )
            self.assertEqual(
                self.block._phrase(phrase), self.full._phrase(phrase), phrase
            )

    def test_read_only_reopen_uses_the_same_index(self) -> None:
        phrase = "w1 w2"
        expected = self.block.count_phrase(phrase, Scope.active())
        reopened = Engine(self.block_root, write=False, frame_read="block")
        try:
            got = reopened.count_phrase(phrase, Scope.active())
            self.assertEqual(got.total_count, expected.total_count)
        finally:
            reopened.close()

    # ------------------------------------------------------------ read set

    def test_read_set_is_exact_and_covers_the_oracle(self) -> None:
        for phrase in QUERIES:
            _tokens, token_ids = self.full._phrase(phrase)
            if any(token_id < 0 for token_id in token_ids):
                continue
            for record in self.records():
                blob = self.frame_blob(record)
                layout = independent_layout(blob)
                expected = expected_read_set(blob, token_ids, BLOCK_RECORDS)
                self.block._partial_cache.clear()
                self.block._partial_postings(record, token_ids)
                got = sorted(self.block.last_frame_read_ranges)
                self.assertTrue(got, phrase)
                self.assertEqual(got, expected, phrase)
                read_bytes = sum(end - start for start, end in got)
                self.assertLess(read_bytes, len(blob) // 2, phrase)
                self.assertEqual(got[0], (0, layout["postings_start"]), phrase)
                for start, end in got:
                    self.assertTrue(end <= layout["spans_start"], phrase)
                # No span byte and no whole-frame digest byte is ever fetched.
                self.assertTrue(layout["spans_start"] <= layout["spans_end"])
                self.assertEqual(layout["spans_end"] + DIGEST_BYTES, len(blob), phrase)

    def test_repeated_query_reads_no_frame(self) -> None:
        phrase = "w1 w2"
        first = self.block.count_phrase(phrase, Scope.active())
        self.assertTrue(self.block.last_frame_read_ranges)
        second = self.block.count_phrase(phrase, Scope.active())
        self.assertEqual(second.total_count, first.total_count)
        self.assertEqual(self.block.last_frame_read_ranges, [])
        self.assertEqual(self.block.last_frame_index_bytes, 0)

    def test_absent_token_reads_no_frame(self) -> None:
        before = list(self.block.last_frame_read_ranges)
        result = self.block.count_phrase("absenttoken9347", Scope.active())
        self.assertEqual(result.total_count, 0)
        self.assertEqual(self.block.last_frame_read_ranges, before)

    # ------------------------------------------------------------ integrity

    def corrupt(self, digest: str, offset: int) -> None:
        """Flip one byte at ``offset`` in both stores' copies of one frame."""
        for root in (self.full_root, self.block_root):
            path = root / "frames" / digest[:2] / f"{digest}.bin"
            data = bytearray(path.read_bytes())
            data[offset] ^= 0xFF
            path.write_bytes(bytes(data))
        self.full._frame_cache.clear()
        self.block._frame_index_cache.clear()
        self.block._partial_cache.clear()

    def test_corruption_in_a_needed_region_is_rejected(self) -> None:
        phrase = "w59 tail tail"
        _tokens, token_ids = self.full._phrase(phrase)
        target = None
        for record in self.records():
            blob = self.frame_blob(record)
            layout = independent_layout(blob)
            ordinal = {
                token_id: index for index, (token_id, _s, _e) in enumerate(layout["records"])
            }
            if all(token_id in ordinal for token_id in token_ids):
                token_id = token_ids[0]
                target = (record, layout["records"][ordinal[token_id]][1])
                break
        self.assertIsNotNone(target)
        record, offset = target
        # Materialise the side-car first, so the failure is the region digest
        # and not the index builder refusing a corrupted frame.
        self.block.count_phrase(phrase, Scope.active())
        self.corrupt(record["frame_sha256"], offset)
        with self.assertRaises(CorruptionError):
            self.block.count_phrase(phrase, Scope.active())

    def test_unneeded_corruption_is_not_verified_by_a_partial_read(self) -> None:
        """The documented scope: only the bytes a partial read serves are verified."""
        phrase = "w0"
        _tokens, token_ids = self.full._phrase(phrase)
        record = next(
            item
            for item in self.records()
            if token_ids[0] in {token for token, _s, _e in independent_layout(self.frame_blob(item))["records"]}
        )
        blob = self.frame_blob(record)
        layout = independent_layout(blob)
        ordinal = {
            token_id: index for index, (token_id, _s, _e) in enumerate(layout["records"])
        }
        needed_block = ordinal[token_ids[0]] // BLOCK_RECORDS
        offset = None
        for index, (_token_id, start, _end) in enumerate(layout["records"]):
            if index // BLOCK_RECORDS != needed_block:
                offset = start
                break
        self.assertIsNotNone(offset)
        expected = self.full.count_phrase(phrase, Scope.active()).total_count
        self.block.count_phrase(phrase, Scope.active())
        self.corrupt(record["frame_sha256"], offset)
        # The partial read answers from its own block and never touches this one.
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count, expected
        )
        # The default path verifies the whole frame and refuses it.
        with self.assertRaises(CorruptionError):
            self.full.count_phrase(phrase, Scope.active())

    def test_a_tampered_side_car_falls_back_to_the_full_read(self) -> None:
        phrase = "w0"
        expected = self.full.count_phrase(phrase, Scope.active()).total_count
        self.block.count_phrase(phrase, Scope.active())
        record = self.records()[0]
        digest = record["frame_sha256"]
        path = self.block_root / "frame_index" / digest[:2] / f"{digest}.pbi"
        data = bytearray(path.read_bytes())
        data[HEADER_BYTES - 1] ^= 0xFF
        path.write_bytes(bytes(data))
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        before = self.block.partial_full_read_fallbacks
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count, expected
        )
        self.assertEqual(self.block.partial_full_read_fallbacks, before + 1)
        # The fallback is visible on the frame itself: no index bytes, and no
        # partial read set at all.
        self.assertIsNone(
            self.block._partial_postings(record, self.full._phrase(phrase)[1])
        )
        self.assertEqual(self.block.last_frame_read_ranges, [])
        # The format itself still refuses a corrupted header when opened directly.
        with self.assertRaises(CorruptionError):
            FrameBlockIndex(path, frame_digest=digest)

    def test_index_is_deterministic_and_describes_its_frame(self) -> None:
        record = self.records()[0]
        blob = self.frame_blob(record)
        self.assertEqual(build_index(blob, block_records=BLOCK_RECORDS), build_index(blob, block_records=BLOCK_RECORDS))
        scan = scan_frame(blob)
        self.assertEqual(scan["records"][0][1], scan["postings_start"])

    # ------------------------------------------------------------ contract

    def test_default_path_is_unchanged(self) -> None:
        self.assertEqual(self.full._frame_read, "full")
        phrase = "w7 w8 w9"
        self.assertEqual(
            self.full.count_phrase(phrase, Scope.active()).total_count,
            self.block.count_phrase(phrase, Scope.active()).total_count,
        )
        self.assertFalse((self.full_root / "frame_index").exists())

    def test_flag_validation(self) -> None:
        with self.assertRaises(ValueError):
            Engine(self.case.root / "bad", write=True, frame_read="mmap")
        with self.assertRaises(ValueError):
            Engine(self.case.root / "bad2", write=True, frame_read="block", frame_block_records=0)

    def test_block_size_is_limited_at_construction(self) -> None:
        """The format's limit is checked when the engine opens, not at commit."""
        for bad in (MIN_BLOCK_RECORDS - 1, MAX_BLOCK_RECORDS + 1):
            with self.assertRaises(ValueError):
                Engine(
                    self.case.root / f"bad-block-{bad}",
                    write=True,
                    frame_read="block",
                    frame_block_records=bad,
                )
        # The edge values themselves are accepted.
        for good in (MIN_BLOCK_RECORDS, MAX_BLOCK_RECORDS):
            engine = Engine(
                self.case.root / f"good-block-{good}",
                write=True,
                frame_read="block",
                frame_block_records=good,
            )
            engine.close()

    # -------------------------------------------------------- the binding

    def test_index_identity_is_the_committed_frame_digest(self) -> None:
        for record in self.records():
            blob = self.frame_blob(record)
            index = build_index(blob, block_records=BLOCK_RECORDS)
            identity = index[len(INDEX_MAGIC) : len(INDEX_MAGIC) + DIGEST_BYTES]
            self.assertEqual(identity.hex(), record["frame_sha256"])
            self.assertEqual(identity, hashlib.sha256(blob).digest())

    def test_index_naming_another_frame_is_rejected(self) -> None:
        """The caller's committed identity and the index identity must agree."""
        target, other = self.records()[0], self.records()[-1]
        self.assertNotEqual(target["frame_sha256"], other["frame_sha256"])
        source = self.block_root / "frames" / other["frame_sha256"][:2] / f"{other['frame_sha256']}.bin"
        foreign = build_index(source.read_bytes(), block_records=BLOCK_RECORDS)
        digest = target["frame_sha256"]
        path = self.block_root / "frame_index" / digest[:2] / f"{digest}.pbi"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(foreign)
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        # The manifest no longer names this file, so the engine refuses to use it
        # and answers from the full read instead.
        self.assertEqual(
            self.block.count_phrase("w0", Scope.active()).total_count,
            self.full.count_phrase("w0", Scope.active()).total_count,
        )
        self.assertGreaterEqual(self.block.partial_full_read_fallbacks, 1)
        # A reader handed the file directly still refuses it.
        with self.assertRaises(CorruptionError) as caught:
            FrameBlockIndex(path, frame_digest=digest)
        self.assertIn("belongs to another frame", str(caught.exception))

    def test_absent_side_car_falls_back_to_the_full_read(self) -> None:
        phrase = "w1 w2"
        expected = self.full.count_phrase(phrase, Scope.active()).total_count
        self.block.count_phrase(phrase, Scope.active())
        record = self.records()[0]
        digest = record["frame_sha256"]
        path = self.block_root / "frame_index" / digest[:2] / f"{digest}.pbi"
        self.assertTrue(path.exists())
        path.unlink()
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        before = self.block.partial_full_read_fallbacks
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count, expected
        )
        self.assertGreater(self.block.partial_full_read_fallbacks, before)
        # The absent side-car is not rebuilt on a read-only path.
        self.assertFalse(path.exists())
        self.assertIsNone(
            self.block._partial_postings(record, self.full._phrase(phrase)[1])
        )
        self.assertEqual(self.block.last_frame_read_ranges, [])

    def test_a_different_block_size_makes_the_side_car_absent(self) -> None:
        """A published side-car is only used by the block size it was built for."""
        phrase = "w7 w8 w9"
        expected = self.full.count_phrase(phrase, Scope.active()).total_count
        other = Engine(
            self.block_root,
            write=False,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS + 1,
        )
        try:
            self.assertEqual(
                other.count_phrase(phrase, Scope.active()).total_count, expected
            )
            self.assertGreaterEqual(other.partial_full_read_fallbacks, 1)
        finally:
            other.close()

    def test_lifecycle_build_update_delete_rebuild(self) -> None:
        digest = self.records()[0]["frame_sha256"]
        path = self.block_root / "frame_index" / digest[:2] / f"{digest}.pbi"
        phrase = "w1 w2"

        # build: the side-car is published and the manifest names it
        first = self.block.count_phrase(phrase, Scope.active())
        self.assertTrue(path.exists())
        original = path.read_bytes()
        self.assertTrue(original.startswith(INDEX_MAGIC))
        manifest = json.loads((self.block_root / "manifest.json").read_text(encoding="utf-8"))
        entry = manifest["frame_indexes"][digest]
        self.assertEqual(entry["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(entry["bytes"], len(original))
        self.assertEqual(entry["block_records"], BLOCK_RECORDS)
        self.assertEqual(entry["format"], INDEX_FORMAT)

        # delete: the full read answers, and absence does not rebuild the file
        path.unlink()
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        fallbacks = self.block.partial_full_read_fallbacks
        again = self.block.count_phrase(phrase, Scope.active())
        self.assertEqual(again.total_count, first.total_count)
        self.assertGreater(self.block.partial_full_read_fallbacks, fallbacks)
        self.assertFalse(path.exists())

        # restore the published file: the flag answers from the index again
        path.write_bytes(original)
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count,
            first.total_count,
        )
        self.assertIsNotNone(
            self.block._partial_postings(
                self.records()[0], self.full._phrase(phrase)[1]
            )
        )

        # a corrupted header is not used, and the file is left for the owner
        corrupted = bytearray(original)
        corrupted[HEADER_BYTES - 1] ^= 0xFF
        path.write_bytes(bytes(corrupted))
        self.block._clear_frame_index_cache()
        self.block._clear_partial_cache()
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count,
            first.total_count,
        )
        self.assertEqual(path.read_bytes(), bytes(corrupted))
        path.write_bytes(original)

        # update: a new revision gets a new frame and therefore a new index,
        # and the old index still describes the old frame.
        self.block.add_revision("doc", "r3", (SOURCE + " zeta").encode("utf-8"))
        generation = self.block.commit_generation()
        new = self.block._select(Scope.active(), generation)
        new_digests = {record["frame_sha256"] for record in new}
        self.assertTrue(new_digests - {digest})
        self.assertEqual(
            self.block.count_phrase(phrase, Scope.active()).total_count,
            self.full.count_phrase(phrase, Scope.active()).total_count,
        )
        for record in new:
            new_digest = record["frame_sha256"]
            if new_digest == digest:
                continue
            self.assertTrue(
                (self.block_root / "frame_index" / new_digest[:2] / f"{new_digest}.pbi").exists()
            )
        # The old frame is still readable through its own index.
        old_record = self.records()[0]
        self.block._partial_cache.clear()
        self.block._partial_postings(old_record, self.full._phrase(phrase)[1])
        self.assertTrue(self.block.last_frame_read_ranges)


class MemoryBudgetTests(unittest.TestCase):
    """The flag's memory is a byte budget with eviction, not a fixed cache."""

    def setUp(self) -> None:
        self.case = EngineCase("cdg-partial-memory-")

    def tearDown(self) -> None:
        self.case.cleanup()

    def build(self, name: str, *, documents: int, revisions: int, **kwargs) -> Engine:
        engine = Engine(self.case.root / name, write=True, **kwargs)
        for document in range(documents):
            base = " ".join(f"d{document}t{token}" for token in range(40))
            for revision in range(revisions):
                added = " ".join(f"r{revision}x{token}" for token in range(revision + 1))
                engine.add_revision(
                    f"doc{document}",
                    f"r{revision}",
                    (base + " " + added).encode("utf-8"),
                )
        engine.commit_generation()
        return engine

    def phrases(self, engine: Engine) -> list[str]:
        vocab = engine._vocab_list
        return [vocab[0], vocab[1], vocab[min(3, len(vocab) - 1)], vocab[-1], "absenttoken9347"]

    def test_budget_is_respected_and_evicts(self) -> None:
        budget = 1024
        engine = self.build(
            "bounded",
            documents=3,
            revisions=8,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
            frame_read_memory_bytes=budget,
        )
        reference = self.build("reference", documents=3, revisions=8)
        try:
            for phrase in self.phrases(engine):
                expected = reference.count_phrase(phrase, Scope.active())
                got = engine.count_phrase(phrase, Scope.active())
                self.assertEqual(got.total_count, expected.total_count, phrase)
            self.assertLessEqual(engine.partial_memory_used, budget)
            self.assertGreater(engine.partial_cache_evictions, 0)
            # A second pass, still inside the budget and still equal.
            for phrase in self.phrases(engine):
                expected = reference.count_phrase(phrase, Scope.active())
                got = engine.count_phrase(phrase, Scope.active())
                self.assertEqual(got.total_count, expected.total_count, phrase)
            self.assertLessEqual(engine.partial_memory_used, budget)
        finally:
            engine.close()
            reference.close()

    def test_zero_budget_keeps_nothing_and_still_answers(self) -> None:
        engine = self.build(
            "none",
            documents=2,
            revisions=4,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
            frame_read_memory_bytes=0,
        )
        reference = self.build("reference", documents=2, revisions=4)
        try:
            for phrase in self.phrases(engine):
                self.assertEqual(
                    engine.count_phrase(phrase, Scope.active()).total_count,
                    reference.count_phrase(phrase, Scope.active()).total_count,
                    phrase,
                )
            self.assertEqual(engine.partial_memory_used, 0)
            self.assertEqual(engine.partial_memory_budget, 0)
        finally:
            engine.close()
            reference.close()

    def test_budget_must_be_a_non_negative_int(self) -> None:
        with self.assertRaises(ValueError):
            Engine(self.case.root / "bad", write=True, frame_read_memory_bytes=-1)

    def test_a_workload_that_needs_more_than_the_target_evicts(self) -> None:
        """Build a working set larger than 16 MiB, then run inside it.

        Six tokens repeat 2,000 times in each of 40 revisions.  One decoded
        posting list is about 72 KB, so the workload needs roughly 17 MB of
        posting lists: more than the provisional target.  The flag must stay at
        or below 16 MiB, evict, and still answer every query as the full read
        does.
        """
        repeats = 2000
        frames = 40
        unit = " ".join(f"rep{token}" for token in range(6))
        body = " ".join([unit] * repeats)
        root = self.case.root / "oversized"
        engine = Engine(
            root,
            write=True,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
        )
        for revision in range(frames):
            engine.add_revision("big", f"r{revision:03d}", (body + f" unique{revision}").encode())
        engine.commit_generation()
        engine.close()

        queries = [f"rep{token}" for token in range(6)] + ["unique0", "absenttoken9347"]
        target = 16 * 1024 * 1024
        bounded = Engine(
            root,
            write=False,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
            frame_read_memory_bytes=target,
        )
        unbounded = Engine(
            root,
            write=False,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
            frame_read_memory_bytes=1 << 31,
        )
        full = Engine(root, write=False)
        try:
            scope = Scope.all_history()
            for phrase in queries:
                self.assertEqual(
                    unbounded.count_phrase(phrase, scope).total_count,
                    full.count_phrase(phrase, scope).total_count,
                    phrase,
                )
            needed = unbounded.partial_memory_used
            self.assertGreater(needed, target)
            self.assertEqual(unbounded.partial_cache_evictions, 0)

            for phrase in queries:
                self.assertEqual(
                    bounded.count_phrase(phrase, scope).total_count,
                    full.count_phrase(phrase, scope).total_count,
                    phrase,
                )
                self.assertLessEqual(bounded.partial_memory_used, target)
            self.assertGreater(bounded.partial_cache_evictions, 0)
            self.assertLessEqual(bounded.partial_memory_used, target)
        finally:
            bounded.close()
            unbounded.close()
            full.close()

    def test_scaling_across_frames_stays_inside_the_budget(self) -> None:
        budget = 16 * 1024 * 1024
        engine = self.build(
            "scaling",
            documents=6,
            revisions=6,
            frame_read="block",
            frame_block_records=BLOCK_RECORDS,
            frame_read_memory_bytes=budget,
        )
        reference = self.build("reference", documents=6, revisions=6)
        try:
            frames = len({record["frame_sha256"] for record in reference._records.values()})
            self.assertEqual(frames, 36)
            for _ in range(3):
                for phrase in self.phrases(reference):
                    self.assertEqual(
                        engine.count_phrase(phrase, Scope.active()).total_count,
                        reference.count_phrase(phrase, Scope.active()).total_count,
                        phrase,
                    )
            # The provisional 16 MiB target holds 36 frames of this workload
            # without evicting, so the budget is a cap and not a working set.
            self.assertLessEqual(engine.partial_memory_used, budget)
            self.assertEqual(engine.partial_cache_evictions, 0)
            self.assertEqual(engine.partial_memory_budget, budget)
        finally:
            engine.close()
            reference.close()


class AnchoredIndexTests(unittest.TestCase):
    """The side-car's identity must come from the committed manifest on disk."""

    SOURCES = [
        ("left", "l1", b"alpha beta gamma delta epsilon"),
        ("right", "r1", b"zeta eta theta iota kappa lambda"),
    ]

    def setUp(self) -> None:
        self.case = EngineCase("cdg-partial-anchor-")
        self.root = self.case.root / "store"
        engine = Engine(self.root, write=True, frame_read="block", frame_block_records=2)
        for document_id, revision_id, source in self.SOURCES:
            engine.add_revision(document_id, revision_id, source)
        engine.commit_generation()
        engine.close()
        self.engine = Engine(self.root, write=False, frame_read="block", frame_block_records=2)
        self.records = {
            record["document_id"]: record
            for record in self.engine._select(Scope.active(), self.engine.current_generation)
        }

    def tearDown(self) -> None:
        self.engine.close()
        self.case.cleanup()

    def frame_file(self, digest: str, root: Path | None = None) -> Path:
        base = Path(root) if root is not None else self.root
        return base / "frames" / digest[:2] / f"{digest}.bin"

    def sidecar(self, digest: str) -> Path:
        return self.root / "frame_index" / digest[:2] / f"{digest}.pbi"

    def test_identity_is_the_digest_committed_in_the_manifest_on_disk(self) -> None:
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        committed = {
            document["revisions"][-1]["revision_id"]: document["revisions"][-1]["frame_sha256"]
            for document in manifest["documents"].values()
        }
        for document_id, record in self.records.items():
            self.engine.count_phrase("alpha", Scope.active())
            index = self.engine._frame_index(record)
            self.assertEqual(index.frame_digest, committed[record["revision_id"]], document_id)
            # The anchor is the manifest text itself, not a value computed here.
            self.assertIn(committed[record["revision_id"]], (self.root / "manifest.json").read_text())

    def test_self_consistent_foreign_frame_is_still_rejected(self) -> None:
        """Both files can agree with each other and still not be the committed frame."""
        left = self.records["left"]["frame_sha256"]
        right = self.records["right"]["frame_sha256"]
        self.engine.count_phrase("alpha", Scope.active())
        foreign_blob = self.frame_file(right).read_bytes()
        foreign_index = self.sidecar(right).read_bytes()
        # The foreign pair is internally consistent: the side-car names the blob
        # and its blocks verify against it.  Put both under the committed path.
        self.frame_file(left).write_bytes(foreign_blob)
        self.sidecar(left).write_bytes(foreign_index)
        self.engine._clear_frame_index_cache()
        self.engine._clear_partial_cache()
        # The side-car is not bound any more, so the read falls back to the full
        # path, which refuses the forged frame on its own digest.
        with self.assertRaises(CorruptionError) as caught:
            self.engine.count_phrase("alpha", Scope.active())
        self.assertIn("frame digest mismatch", str(caught.exception))
        self.assertGreaterEqual(self.engine.partial_full_read_fallbacks, 1)


class SidecarLifecycleTests(unittest.TestCase):
    """Generating side-cars for an existing store, and removing orphans."""

    def setUp(self) -> None:
        self.case = EngineCase("cdg-partial-sidecar-")
        self.root = self.case.root / "store"
        engine = Engine(self.root, write=True)
        engine.add_revision("doc", "r1", b"alpha beta gamma alpha")
        engine.add_revision("notes", "n1", b"delta alpha")
        engine.commit_generation()
        engine.close()

    def tearDown(self) -> None:
        self.case.cleanup()

    def manifest(self) -> dict:
        return json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))

    def test_a_store_built_without_the_flag_can_publish_sidecars(self) -> None:
        reader = Engine(self.root, write=False, frame_read="block")
        try:
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
            self.assertGreaterEqual(reader.partial_full_read_fallbacks, 1)
            self.assertFalse((self.root / "frame_index").exists())
        finally:
            reader.close()

        writer = Engine(self.root, write=True)
        try:
            summary = writer.publish_sidecars()
        finally:
            writer.close()
        self.assertEqual(summary["frames"], 2)
        self.assertEqual(summary["published"], 2)
        self.assertEqual(summary["pruned"], 0)
        entries = self.manifest()["frame_indexes"]
        self.assertEqual(len(entries), 2)
        for digest, entry in entries.items():
            path = self.root / "frame_index" / digest[:2] / f"{digest}.pbi"
            self.assertTrue(path.exists())
            self.assertEqual(entry["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

        reader = Engine(self.root, write=False, frame_read="block")
        try:
            before = reader.partial_full_read_fallbacks
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
            self.assertEqual(reader.partial_full_read_fallbacks, before)
            self.assertTrue(reader.last_frame_read_ranges)
            self.assertGreater(reader.last_frame_index_bytes, 0)
        finally:
            reader.close()

    def test_publish_sidecars_replaces_another_block_size(self) -> None:
        writer = Engine(self.root, write=True)
        writer.publish_sidecars(block_records=8)
        writer.close()
        self.assertEqual(
            {entry["block_records"] for entry in self.manifest()["frame_indexes"].values()},
            {8},
        )

        writer = Engine(self.root, write=True, frame_block_records=32)
        try:
            summary = writer.publish_sidecars()
        finally:
            writer.close()
        self.assertEqual(summary["published"], 2)
        self.assertEqual(
            {entry["block_records"] for entry in self.manifest()["frame_indexes"].values()},
            {32},
        )
        reader = Engine(
            self.root, write=False, frame_read="block", frame_block_records=32
        )
        try:
            before = reader.partial_full_read_fallbacks
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
            self.assertEqual(reader.partial_full_read_fallbacks, before)
        finally:
            reader.close()

    def test_a_manifest_named_but_malformed_side_car_falls_back(self) -> None:
        """A junk file whose digest and length match the entry is not an error."""
        writer = Engine(
            self.root, write=True, frame_read="block", frame_block_records=BLOCK_RECORDS
        )
        try:
            writer.publish_sidecars()
            digest = sorted(writer._frame_indexes)[0]
        finally:
            writer.close()
        path = self.root / "frame_index" / digest[:2] / f"{digest}.pbi"
        junk = b"not a frame index at all\n" * 40
        path.write_bytes(junk)
        manifest = self.manifest()
        manifest["frame_indexes"][digest]["sha256"] = hashlib.sha256(junk).hexdigest()
        manifest["frame_indexes"][digest]["bytes"] = len(junk)
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        # The file passes the digest and length check and then fails to parse.
        with self.assertRaises(CorruptionError):
            FrameBlockIndex(path, frame_digest=digest)

        reader = Engine(
            self.root, write=False, frame_read="block", frame_block_records=BLOCK_RECORDS
        )
        try:
            before = reader.partial_full_read_fallbacks
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
            self.assertGreaterEqual(reader.partial_full_read_fallbacks, before + 1)
            self.assertNotIn(digest, reader._frame_index_cache)
        finally:
            reader.close()

    def test_a_manifest_named_but_unreadable_side_car_falls_back(self) -> None:
        """An unreadable side-car is absent, not a PermissionError on the query."""
        writer = Engine(
            self.root, write=True, frame_read="block", frame_block_records=BLOCK_RECORDS
        )
        try:
            writer.publish_sidecars()
            digest = sorted(writer._frame_indexes)[0]
        finally:
            writer.close()
        path = self.root / "frame_index" / digest[:2] / f"{digest}.pbi"
        os.chmod(path, 0o000)
        try:
            if os.access(path, os.R_OK):
                os.chmod(path, 0o644)
                self.skipTest("this process can read a mode-000 file, so no PermissionError")
            reader = Engine(
                self.root, write=False, frame_read="block", frame_block_records=BLOCK_RECORDS
            )
            try:
                before = reader.partial_full_read_fallbacks
                self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
                self.assertGreaterEqual(reader.partial_full_read_fallbacks, before + 1)
            finally:
                reader.close()
        finally:
            os.chmod(path, 0o644)

    def test_republishing_at_another_block_size_clears_the_cached_index(self) -> None:
        """A live engine must not keep an index the manifest no longer names."""
        writer = Engine(
            self.root, write=True, frame_read="block", frame_block_records=BLOCK_RECORDS
        )
        try:
            writer.publish_sidecars()
            self.assertEqual(writer.count_phrase("alpha", Scope.active()).total_count, 3)
            self.assertTrue(writer._frame_index_cache)
            summary = writer.publish_sidecars(block_records=BLOCK_RECORDS * 2)
            self.assertEqual(summary["published"], 2)
            self.assertEqual(
                {
                    entry["block_records"]
                    for entry in writer._frame_indexes.values()
                },
                {BLOCK_RECORDS * 2},
            )
            # Nothing cached under the old publication survives it.
            self.assertEqual(writer._frame_index_cache, {})
            self.assertEqual(writer._partial_cache, {})
            self.assertEqual(writer.partial_memory_used, 0)
            for record in writer._select(Scope.active(), writer.current_generation):
                self.assertIsNone(writer._frame_index(record))
            before = writer.partial_full_read_fallbacks
            self.assertEqual(writer.count_phrase("beta", Scope.active()).total_count, 1)
            self.assertGreaterEqual(writer.partial_full_read_fallbacks, before + 1)
        finally:
            writer.close()

    def test_a_republish_from_another_connection_does_not_keep_a_stale_index(self) -> None:
        """A side-car replaced under a live cache must not answer from the old header."""
        writer = Engine(
            self.root, write=True, frame_read="block", frame_block_records=32
        )
        try:
            self.assertEqual(writer.publish_sidecars(block_records=32)["published"], 2)
        finally:
            writer.close()

        reader = Engine(
            self.root, write=False, frame_read="block", frame_block_records=32
        )
        try:
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
            digest = sorted(reader._frame_index_cache)[0]
            # A second connection republishes at a smaller block size.  The
            # reader never sees that call; only the file under its cached path
            # changes, and its parsed header still has the B=32 block count.
            republisher = Engine(self.root, write=True, frame_block_records=32)
            try:
                self.assertEqual(
                    republisher.publish_sidecars(block_records=1)["published"], 2
                )
            finally:
                republisher.close()
            before = reader.partial_full_read_fallbacks
            # Without the identity check this answered 0: the binary search was
            # bounded by the old block count, so the token's block was never read.
            self.assertEqual(reader.count_phrase("gamma", Scope.active()).total_count, 1)
            self.assertGreaterEqual(reader.partial_full_read_fallbacks, before + 1)
            self.assertNotIn(digest, reader._frame_index_cache)
            self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
        finally:
            reader.close()

    def test_prune_sidecars_removes_unreferenced_and_temporary_files(self) -> None:
        writer = Engine(self.root, write=True)
        try:
            writer.publish_sidecars()
            digests = sorted(writer._frame_indexes)
            orphan = writer.root / "frame_index" / "ff" / ("ff" * 32 + ".pbi")
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_bytes(b"junk")
            temporary = writer.root / "frame_index" / digests[0][:2] / f"{digests[0]}.pbi.tmp"
            temporary.write_bytes(b"junk")
            removed = writer.prune_sidecars()
        finally:
            writer.close()
        self.assertEqual(removed, 2)
        self.assertFalse(orphan.exists())
        self.assertFalse(temporary.exists())
        for digest in digests:
            self.assertTrue((self.root / "frame_index" / digest[:2] / f"{digest}.pbi").exists())

    def test_a_failed_commit_leaves_an_orphan_that_prune_removes(self) -> None:
        writer = Engine(
            self.root, write=True, frame_read="block", frame_block_records=BLOCK_RECORDS
        )
        try:
            writer.add_revision("doc", "r2", b"alpha epsilon")
            with unittest.mock.patch.object(
                writer, "_write_manifest", side_effect=OSError("disk full")
            ):
                with self.assertRaises(OSError):
                    writer.commit_generation()
            digest = writer._records[("doc", "r2")]["frame_sha256"]
            path = writer.root / "frame_index" / digest[:2] / f"{digest}.pbi"
            # The side-car was written before the manifest, so it exists...
            self.assertTrue(path.exists())
            # ...but the rollback removed the entry and the manifest never named it.
            self.assertNotIn(digest, writer._frame_indexes)
            self.assertNotIn(digest, self.manifest().get("frame_indexes", {}))
            self.assertGreater(writer.prune_sidecars(), 0)
            self.assertFalse(path.exists())
        finally:
            writer.close()


class FrameIdentityBindingTests(unittest.TestCase):
    """Two frames share a byte-identical first block; only the identity differs."""

    # Same token count, same distinct count, same leading three records, and a
    # fourth record of the same byte length: the two frames differ only in the
    # fourth token id.  So the header check cannot separate them and the first
    # three block regions are byte-identical.
    DOCUMENTS = [
        ("left", "l1", b"alpha beta gamma delta"),
        ("right", "r1", b"alpha beta gamma omega"),
    ]

    def setUp(self) -> None:
        self.case = EngineCase("cdg-partial-binding-")
        self.root = self.case.root / "block"
        self.engine = Engine(self.root, write=True, frame_read="block", frame_block_records=1)
        for document_id, revision_id, source in self.DOCUMENTS:
            self.engine.add_revision(document_id, revision_id, source)
        self.engine.commit_generation()
        self.records = {
            record["document_id"]: record
            for record in self.engine._select(Scope.active(), self.engine.current_generation)
        }

    def tearDown(self) -> None:
        self.engine.close()
        self.case.cleanup()

    def sidecar(self, digest: str):
        return self.root / "frame_index" / digest[:2] / f"{digest}.pbi"

    def test_first_block_is_byte_identical_across_the_two_frames(self) -> None:
        left = self.records["left"]["frame_sha256"]
        right = self.records["right"]["frame_sha256"]
        left_blob = (self.root / "frames" / left[:2] / f"{left}.bin").read_bytes()
        right_blob = (self.root / "frames" / right[:2] / f"{right}.bin").read_bytes()
        left_scan = scan_frame(left_blob)
        right_scan = scan_frame(right_blob)
        self.assertEqual(left_scan["records"][0][1:], right_scan["records"][0][1:])
        self.assertEqual(
            left_blob[left_scan["records"][0][1] : left_scan["records"][0][2]],
            right_blob[right_scan["records"][0][1] : right_scan["records"][0][2]],
        )

    def test_transplanted_index_is_rejected_even_with_identical_block_bytes(self) -> None:
        left = self.records["left"]["frame_sha256"]
        right = self.records["right"]["frame_sha256"]
        # Build the right frame's index and forge its identity field to the left
        # frame's digest, fixing up the index's own checksum so only the block
        # binding can catch it.
        full = Engine(self.root, write=False)
        try:
            expected = full.count_phrase("alpha", Scope.active()).total_count
        finally:
            full.close()
        self.engine.count_phrase("alpha", Scope.active())
        forged = bytearray(self.sidecar(right).read_bytes())
        start = len(INDEX_MAGIC)
        forged[start : start + DIGEST_BYTES] = bytes.fromhex(left)
        # Fix the header digest the new format carries, so the only check left
        # that can catch the transplant is the block binding.
        forged[HEADER_BYTES - DIGEST_BYTES : HEADER_BYTES] = hashlib.sha256(
            bytes(forged[: HEADER_BYTES - DIGEST_BYTES])
        ).digest()
        self.sidecar(left).write_bytes(bytes(forged))
        self.engine._clear_frame_index_cache()
        self.engine._clear_partial_cache()
        # The manifest does not name the forged file, so the engine falls back and
        # still answers; the block binding is what refuses the file directly.
        self.assertEqual(
            self.engine.count_phrase("alpha", Scope.active()).total_count,
            expected,
        )
        with self.assertRaises(CorruptionError) as caught:
            FrameBlockIndex(self.sidecar(left), frame_digest=left).read_tokens(
                self.root / "frames" / left[:2] / f"{left}.bin",
                self.engine._phrase("alpha")[1],
            )
        self.assertIn("region digest", str(caught.exception))

    def test_index_reports_the_identity_it_was_built_for(self) -> None:
        self.engine.count_phrase("alpha", Scope.active())
        for document_id, record in self.records.items():
            index = self.engine._frame_index(record)
            self.assertEqual(index.frame_digest, record["frame_sha256"], document_id)


if __name__ == "__main__":
    unittest.main()
