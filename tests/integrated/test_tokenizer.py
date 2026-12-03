"""Tokenizer contract: byte spans, multibyte safety, normalization, rejection."""

from __future__ import annotations

import random
import unittest

from cdg import tokenizer
from cdg.errors import TokenizationError

import cdg.oracle as oracle


class TokenizerTests(unittest.TestCase):
    def test_ascii_spans_are_exact(self):
        source = b"A query walks the index."
        tokens = tokenizer.tokenize(source)
        self.assertEqual([token.text for token in tokens], ["a", "query", "walks", "the", "index"])
        for token in tokens:
            self.assertEqual(source[token.start : token.end].decode("utf-8").casefold(), token.text)
        self.assertEqual(tokens[0].start, 0)
        self.assertEqual(tokens[-1].end, len(source) - 1)

    def test_multibyte_spans_are_not_shifted(self):
        source = "Café 東京 naïve".encode("utf-8")
        tokens = tokenizer.tokenize(source)
        self.assertEqual([token.text for token in tokens], ["café", "東京", "naïve"])
        self.assertEqual(source[tokens[0].start : tokens[0].end].decode("utf-8"), "Café")
        self.assertEqual(source[tokens[1].start : tokens[1].end].decode("utf-8"), "東京")
        self.assertEqual(source[tokens[2].start : tokens[2].end].decode("utf-8"), "naïve")
        self.assertEqual(tokens[1].start, 6)
        self.assertEqual(tokens[1].end, 12)

    def test_tokens_are_not_split_into_characters(self):
        for text in ("東京", "naïve", "a_b", "ＡＢＣ", "Ⅷ"):
            tokens = tokenizer.tokenize(text.encode("utf-8"))
            self.assertEqual(len(tokens), 1, text)

    def test_combining_marks_attach(self):
        source = "cafe\u0301".encode("utf-8")
        tokens = tokenizer.tokenize(source)
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].text, "café")
        self.assertEqual(tokens[0].end, len(source))

    def test_nfkc_and_casefold_identity(self):
        self.assertEqual(tokenizer.tokenize("ﬂour".encode())[0].text, "flour")
        self.assertEqual(tokenizer.tokenize("Straße".encode())[0].text, "strasse")
        self.assertEqual(tokenizer.tokenize("ＡＢＣ".encode())[0].text, "abc")
        self.assertEqual(tokenizer.tokenize_phrase("STRASSE"), ("strasse",))

    def test_empty_and_separator_only(self):
        self.assertEqual(tokenizer.tokenize(b""), ())
        self.assertEqual(tokenizer.tokenize(b" ... !!! "), ())
        self.assertEqual(tokenizer.tokenize_phrase(" ... "), ())

    def test_invalid_utf8_is_rejected(self):
        with self.assertRaises(TokenizationError):
            tokenizer.tokenize(b"abc\xff")
        with self.assertRaises(TokenizationError):
            tokenizer.tokenize(b"\xc3")

    def test_matches_independent_reference_implementation(self):
        pool = "ab1_ -.,!éÉ東京ßﬂ\u0301日\t\nΩ"
        rng = random.Random(7)
        for _ in range(2000):
            text = "".join(rng.choice(pool) for _ in range(rng.randrange(0, 24)))
            raw = text.encode("utf-8")
            self.assertEqual(
                tokenizer.token_texts(raw),
                oracle.tokenize_reference(raw),
                repr(text),
            )

    def test_every_span_retokenizes_to_its_token(self):
        text = "Café 東京 naïve a_b Ⅷ ﬂour Straße"
        raw = text.encode("utf-8")
        for token in tokenizer.tokenize(raw):
            inner = oracle.tokenize_reference(raw[token.start : token.end])
            self.assertEqual(inner, (token.text,))

    def test_fingerprint_is_declared(self):
        self.assertTrue(tokenizer.fingerprint().startswith("cdg-word-v1/unicode-"))


if __name__ == "__main__":
    unittest.main()
