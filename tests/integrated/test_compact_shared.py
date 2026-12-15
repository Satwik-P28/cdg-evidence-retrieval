"""Persisted compact shared-reference mode: exact counts, spans and receipts."""

from __future__ import annotations

import random
import unittest

from support import EngineCase

import cdg.oracle as oracle
from cdg import Engine, Scope, tokenizer
from cdg.errors import CorruptionError, SchemaError


def expected_spans(source: bytes, revision_tokens, phrase_tokens):
    starts = [
        start
        for start in range(len(revision_tokens) - len(phrase_tokens) + 1)
        if tuple(revision_tokens[start : start + len(phrase_tokens)]) == tuple(phrase_tokens)
    ]
    spans = [(token.start, token.end) for token in tokenizer.tokenize(source)]
    return tuple((spans[start][0], spans[start + len(phrase_tokens) - 1][1]) for start in starts)


class CompactSharedTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-compact-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def _revisions(self):
        rng = random.Random(20261203)
        revisions = []
        base = [rng.choice("abc") for _ in range(120)]
        for number in range(6):
            tokens = list(base)
            for _ in range(number):
                operation = rng.choice(("insert", "delete", "replace"))
                if operation == "insert":
                    tokens.insert(rng.randrange(len(tokens) + 1), rng.choice("abc"))
                elif operation == "delete" and tokens:
                    del tokens[rng.randrange(len(tokens))]
                elif tokens:
                    tokens[rng.randrange(len(tokens))] = rng.choice("abc")
            revisions.append(tokens)
        return revisions

    def test_counts_matches_and_spans_match_oracle_and_positional(self):
        revisions = self._revisions()
        compact = Engine(self.root / "compact", write=True, shared_index=True, compact_shared=True)
        positional = Engine(self.root / "full", write=True)
        sources = []
        for number, tokens in enumerate(revisions):
            source = (" ".join(tokens)).encode("utf-8")
            sources.append((tokens, source))
            compact.add_revision("doc", f"r{number}", source)
            positional.add_revision("doc", f"r{number}", source)
        compact.commit_generation()
        positional.commit_generation()
        rng = random.Random(17)
        checked = 0
        for _ in range(150):
            number = rng.randrange(len(revisions))
            tokens = revisions[number]
            length = rng.randrange(1, min(5, len(tokens)) + 1)
            start = rng.randrange(len(tokens) - length + 1)
            phrase_tokens = tokens[start : start + length]
            phrase = " ".join(phrase_tokens)
            for scope in (Scope.active(), Scope.all_history()):
                expected = compact.count_phrase(phrase, scope)
                self.assertEqual(expected.total_count, positional.count_phrase(phrase, scope).total_count)
                for entry in expected.entries:
                    revision_index = int(entry.revision_id[1:])
                    revision_tokens, source = sources[revision_index]
                    self.assertEqual(
                        entry.count,
                        oracle.count_occurrences(revision_tokens, tuple(phrase_tokens)),
                    )
            active_number = len(revisions) - 1
            match = next(
                (
                    item
                    for item in compact.find_matches(phrase, Scope.active())
                    if item.revision_id == f"r{active_number}"
                ),
                None,
            )
            revision_tokens, source = sources[active_number]
            expected_count = oracle.count_occurrences(revision_tokens, tuple(phrase_tokens))
            if expected_count:
                self.assertIsNotNone(match)
                self.assertEqual(match.count, expected_count)
                self.assertEqual(match.byte_spans, expected_spans(source, revision_tokens, phrase_tokens))
                for span in match.byte_spans:
                    self.assertEqual(tokenizer.token_texts(source[span[0] : span[1]]), tuple(phrase_tokens))
            else:
                self.assertIsNone(match)
            checked += 1
        self.assertEqual(checked, 150)
        compact.close()
        positional.close()

    def test_minimized_boundary_candidate_counterexample_stays_exact(self):
        # Retained witness from the rejected endpoint-only boundary shortcut:
        # phrase "a a a" was undercounted after a deletion-heavy edit.
        history = (
            ("doc0", "r0", "a b b b a a a b b a"),
            ("doc0", "r2", "a b b b a a a a b a a"),
            ("doc2", "r0", "a a b b b a a"),
            ("doc2", "r1", "a a b b b a a a a"),
            ("doc2", "r2", "a a b b b a a a"),
        )
        compact = Engine(self.root / "witness", write=True, shared_index=True, compact_shared=True)
        positional = Engine(self.root / "witness-full", write=True)
        for document_id, revision_id, text in history:
            compact.add_revision(document_id, revision_id, text.encode("utf-8"))
            positional.add_revision(document_id, revision_id, text.encode("utf-8"))
        compact.commit_generation()
        positional.commit_generation()
        for scope in (Scope.active(), Scope.all_history()):
            got = compact.count_phrase("a a a", scope, strategy="shared")
            expected = positional.count_phrase("a a a", scope)
            self.assertEqual(got.total_count, expected.total_count)
            self.assertEqual(
                {(entry.document_id, entry.revision_id): entry.count for entry in got.entries},
                {(entry.document_id, entry.revision_id): entry.count for entry in expected.entries},
            )
        compact.close()
        positional.close()

    def test_shared_delta_cache_binds_reference_frame(self):
        # Seed 20261205 hosted witness: identical deltas can refer to
        # different documents. A shared blob alone does not identify tokens.
        history = (
            ("doc0", "r0", "c a b d c"),
            ("doc0", "r1", "c a b d d"),
            ("doc1", "r0", "b c c c b"),
            ("doc1", "r1", "b c c c d"),
        )
        for name, rows in (("forward", history), ("reverse", history[2:] + history[:2])):
            root = self.root / name
            with Engine(root, write=True, shared_index=True, compact_shared=True) as e:
                for d, r, source in rows:
                    e.add_revision(d, r, source.encode("utf-8"))
                e.commit_generation()
                first = e._records[("doc0", "r1")]
                second = e._records[("doc1", "r1")]
                self.assertIsNone(first["frame_sha256"])
                self.assertIsNone(second["frame_sha256"])
                self.assertEqual(first["shared_sha256"], second["shared_sha256"])
                self.assertNotEqual(e._compact_cache_key(first), e._compact_cache_key(second))
            for order in (("a","b c","c a","d","a b"),("d","c a","b c","a b","a")):
                with Engine(root, write=False) as e:
                    for q in order:
                        phrase = tokenizer.tokenize_phrase(q)
                        for scope in (Scope.active(), Scope.all_history()):
                            expected = {}
                            for d,r,source in rows:
                                if scope.kind == "active" and r != "r1":
                                    continue
                                n = oracle.count_occurrences(tokenizer.token_texts(source.encode()), phrase)
                                if n:
                                    expected[(d,r)] = n
                            got = e.count_phrase(q, scope)
                            self.assertEqual({(x.document_id,x.revision_id):x.count for x in got.entries}, expected)
                            self.assertEqual(got.total_count, sum(expected.values()))
                            matches = e.find_matches(q, scope)
                            self.assertEqual({(x.document_id,x.revision_id):x.count for x in matches}, expected)

    def test_unicode_offsets_are_exact(self):
        source = "Préface αβγ Straße İstanbul".encode("utf-8")
        engine = Engine(self.root / "unicode", write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "r1", source)
        engine.add_revision("doc", "r2", "Préface αβγ Straße".encode("utf-8"))
        engine.commit_generation()
        for phrase in ("préface", "strasse", "istanbul"):
            matches = engine.find_matches(phrase, Scope.all_history())
            for match in matches:
                for start, end in match.byte_spans:
                    payload = engine.source_bytes(match.source_sha256)[start:end]
                    self.assertEqual(tokenizer.token_texts(payload), (phrase,))
        engine.close()

    def test_unicode_normalization_variants_have_exact_spans(self):
        precomposed = "Café naïve résumé".encode("utf-8")
        decomposed = "Cafe\u0301 nai\u0308ve re\u0301sume\u0301".encode("utf-8")
        self.assertNotEqual(precomposed, decomposed)
        engine = Engine(self.root / "normalization", write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "nfc", precomposed)
        engine.add_revision("doc", "nfd", decomposed)
        engine.commit_generation()
        matches = engine.find_matches("café", Scope.all_history())
        self.assertEqual(len(matches), 2)
        for match in matches:
            source = engine.source_bytes(match.source_sha256)
            self.assertTrue(match.byte_spans)
            for start, end in match.byte_spans:
                self.assertEqual(tokenizer.token_texts(source[start:end]), ("café",))
        engine.close()

    def test_reopen_incremental_and_receipts(self):
        source = b"one two three two one"
        engine = Engine(self.root / "reopen", write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "r1", source)
        engine.add_revision("doc", "r2", b"one two four two one")
        engine.commit_generation()
        receipt = engine.count_phrase("two", Scope.active(), receipt=True)
        engine.close()
        reopened = Engine(self.root / "reopen", write=False)
        self.assertEqual(reopened.count_phrase("two", Scope.active()).total_count, 2)
        self.assertTrue(reopened.verify_receipt(receipt.receipt_id)["verified"])
        self.assertEqual(
            reopened.find_matches("two", Scope.active())[0].byte_spans, ((4, 7), (13, 16))
        )
        reopened.close()
        writer = Engine(self.root / "reopen", write=True)
        writer.add_revision("doc", "r3", b"one two three two one")
        self.assertEqual(writer.commit_generation(), 2)
        self.assertEqual(writer.count_phrase("two", Scope.active()).total_count, 2)
        self.assertTrue(writer.verify_receipt(receipt.receipt_id)["verified"])
        writer.close()

    def test_compact_storage_is_smaller_than_additive_shared(self):
        tokens = [f"token{index % 50}" for index in range(800)]
        base = " ".join(tokens).encode("utf-8")
        compact = Engine(self.root / "small", write=True, shared_index=True, compact_shared=True)
        full = Engine(self.root / "large", write=True, shared_index=True)
        for number, source in enumerate((base, base.replace(b"token7", b"changed7"), base + b" tail")):
            compact.add_revision("doc", f"r{number}", source)
            full.add_revision("doc", f"r{number}", source)
        compact.commit_generation()
        full.commit_generation()
        compact_bytes = compact.storage_stats().durable_bytes
        full_bytes = full.storage_stats().durable_bytes
        self.assertLess(compact_bytes, full_bytes)
        self.assertLess(compact_bytes, full_bytes * 0.9)
        compact.close()
        full.close()

    def test_adaptive_threshold_selects_per_revision_and_stays_exact(self):
        tokens = [f"token{index % 80}" for index in range(240)]
        base = " ".join(tokens).encode("utf-8")
        rewritten = list(tokens)
        for index in range(0, len(rewritten), 2):
            rewritten[index] = f"rewritten{index}"
        rewritten_source = " ".join(rewritten).encode("utf-8")
        appended = (" ".join(tokens) + " tail").encode("utf-8")
        adaptive = Engine(
            self.root / "adaptive",
            write=True,
            shared_index=True,
            compact_shared=True,
            compact_threshold=0.10,
        )
        for number, source in enumerate((base, rewritten_source, appended)):
            adaptive.add_revision("doc", f"r{number}", source)
        adaptive.commit_generation()
        self.assertIsNotNone(adaptive._records[("doc", "r0")]["frame_sha256"])
        self.assertIsNotNone(adaptive._records[("doc", "r1")]["frame_sha256"])
        self.assertIsNone(adaptive._records[("doc", "r2")]["frame_sha256"])
        for phrase in ("token7", "rewritten0", "tail", "missing"):
            tokens_in_phrase = tokenizer.tokenize_phrase(phrase)
            found = adaptive.find_matches(phrase, Scope.active())
            expected = oracle.count_occurrences(
                tokenizer.token_texts(appended), tokens_in_phrase
            )
            self.assertEqual(sum(len(item.byte_spans) for item in found), expected)
        receipt = adaptive.count_phrase("tail", Scope.active(), receipt=True)
        adaptive.close()
        reopened = Engine(self.root / "adaptive", write=False)
        self.assertEqual(reopened.count_phrase("tail", Scope.active()).total_count, 1)
        self.assertTrue(reopened.verify_receipt(receipt.receipt_id)["verified"])
        reopened.close()
        writer = Engine(
            self.root / "adaptive",
            write=True,
            shared_index=True,
            compact_shared=True,
            compact_threshold=0.10,
        )
        writer.add_revision("doc", "r3", appended + b" tail2")
        self.assertEqual(writer.commit_generation(), 2)
        self.assertEqual(writer.count_phrase("tail2", Scope.active()).total_count, 1)
        self.assertTrue(writer.verify_receipt(receipt.receipt_id)["verified"])
        self.assertIsNone(writer._records[("doc", "r3")]["frame_sha256"])
        writer.close()

    def test_tampered_shared_blob_is_rejected(self):
        engine = Engine(self.root / "tamper", write=True, shared_index=True, compact_shared=True)
        engine.add_revision("doc", "r1", b"alpha beta")
        engine.add_revision("doc", "r2", b"alpha gamma")
        engine.commit_generation()
        engine.close()
        import json

        manifest = json.loads((self.root / "tamper" / "manifest.json").read_text(encoding="utf-8"))
        digest = manifest["documents"]["doc"]["revisions"][1]["shared_sha256"]
        path = self.root / "tamper" / "shared" / digest[:2] / f"{digest}.bin"
        blob = bytearray(path.read_bytes())
        blob[0] ^= 0x01
        path.write_bytes(bytes(blob))
        reopened = Engine(self.root / "tamper", write=False)
        with self.assertRaises(CorruptionError):
            reopened.count_phrase("alpha gamma", Scope.active())
        reopened.close()

    def test_compact_flag_on_noncompact_store_is_rejected(self):
        engine = Engine(self.root / "plain", write=True, shared_index=True)
        engine.add_revision("doc", "r1", b"alpha")
        engine.commit_generation()
        engine.close()
        with self.assertRaises(SchemaError):
            Engine(self.root / "plain", write=False, shared_index=True, compact_shared=True)


if __name__ == "__main__":
    unittest.main()
