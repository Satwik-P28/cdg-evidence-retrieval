"""Lossless span-codec contract and adversarial corruption rejection."""

from __future__ import annotations

import random
import unittest

from cdg import span_codec


def cases():
    yield []
    yield [(0, 1)]
    yield [(0, 7), (8, 15), (16, 16)]
    yield [(0, 2), (1, 4), (3, 9)]  # overlapping starts are legal
    yield [(10, 20), (100_000, 120_000), (2_000_000, 2_000_003)]


class SpanCodecTests(unittest.TestCase):
    def test_round_trip_all_codecs(self):
        for codec in span_codec.CODECS:
            if codec == "zstd_varint":
                try:
                    import zstandard  # noqa: F401
                except ImportError:
                    continue
            for spans in cases():
                blob = span_codec.encode(spans, codec)
                self.assertEqual(span_codec.decode(blob, codec), list(spans), codec)

    def test_random_round_trip(self):
        rng = random.Random(20261203)
        for codec in span_codec.CODECS:
            if codec == "zstd_varint":
                try:
                    import zstandard  # noqa: F401
                except ImportError:
                    continue
            for _ in range(100):
                starts = sorted(rng.sample(range(0, 1_000_000), rng.randrange(0, 60)))
                spans = [(start, start + rng.randrange(0, 5000)) for start in starts]
                blob = span_codec.encode(spans, codec)
                self.assertEqual(span_codec.decode(blob, codec), spans)

    def test_bitpacked_rejects_truncation(self):
        blob = span_codec.encode([(0, 5), (10, 15)], "bitpacked")
        with self.assertRaises(Exception):
            span_codec.decode(blob[:-1], "bitpacked")

    def test_delta16_falls_back_for_large_values(self):
        spans = [(0, 1), (70_000, 70_100)]
        blob = span_codec.encode(spans, "delta16")
        self.assertEqual(span_codec.decode(blob, "delta16"), spans)

    def test_unsorted_input_is_rejected(self):
        with self.assertRaises(ValueError):
            span_codec.encode([(10, 12), (5, 7)], "varint")


if __name__ == "__main__":
    unittest.main()
