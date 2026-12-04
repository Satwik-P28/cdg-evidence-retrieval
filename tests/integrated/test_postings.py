"""Frame and vocabulary codec: canonical bytes, validation and corruption."""

from __future__ import annotations

import hashlib
import unittest

from cdg import postings
from cdg.errors import CorruptionError, SchemaError


def reseal(payload: bytes) -> bytes:
    return payload + hashlib.sha256(payload).digest()


class VarintTests(unittest.TestCase):
    def test_roundtrip(self):
        for value in (0, 1, 127, 128, 255, 256, 2**20, 2**40, postings.MAX_VARINT - 1):
            encoded = postings.uvarint_bytes(value)
            decoded, offset = postings.read_uvarint(encoded, 0)
            self.assertEqual(decoded, value)
            self.assertEqual(offset, len(encoded))

    def test_rejects_out_of_range_and_negative(self):
        with self.assertRaises(ValueError):
            postings.uvarint_bytes(-1)
        with self.assertRaises(ValueError):
            postings.uvarint_bytes(postings.MAX_VARINT)

    def test_rejects_non_canonical(self):
        with self.assertRaises(CorruptionError):
            postings.read_uvarint(b"\x80\x00", 0)

    def test_rejects_truncated(self):
        with self.assertRaises(CorruptionError):
            postings.read_uvarint(b"\x80", 0)
        with self.assertRaises(CorruptionError):
            postings.read_uvarint(b"", 0)


class FrameTests(unittest.TestCase):
    def payload(self):
        positions = {0: (0, 2, 4), 3: (1,), 7: (3, 5)}
        spans = [(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11)]
        return positions, spans

    def test_roundtrip_plain_and_checkpointed(self):
        positions, spans = self.payload()
        for block_size in (0, 1, 2, 64):
            blob = postings.encode_frame(positions, spans, 6, block_size=block_size)
            frame = postings.decode_frame(blob)
            self.assertEqual(frame.n_tokens, 6)
            self.assertEqual(dict(frame.positions), positions)
            self.assertEqual(frame.spans, tuple(spans))
            self.assertEqual(frame.block_size, block_size)

    def test_digest_mismatch(self):
        positions, spans = self.payload()
        blob = postings.encode_frame(positions, spans, 6)
        with self.assertRaises(CorruptionError):
            postings.decode_frame(blob, expected_sha256="0" * 64)

    def test_payload_tamper_is_detected(self):
        positions, spans = self.payload()
        blob = bytearray(postings.encode_frame(positions, spans, 6))
        blob[12] ^= 0x01
        with self.assertRaises(CorruptionError):
            postings.decode_frame(bytes(blob))

    def test_truncated_frame_is_rejected(self):
        positions, spans = self.payload()
        blob = postings.encode_frame(positions, spans, 6)
        for cut in (1, 5, 20, len(blob) - 1):
            with self.assertRaises(CorruptionError):
                postings.decode_frame(blob[:-cut])

    def test_bad_magic_and_version(self):
        positions, spans = self.payload()
        blob = postings.encode_frame(positions, spans, 6)
        with self.assertRaises(SchemaError):
            postings.decode_frame(b"NOTAFRAME" + blob[8:])
        payload = bytearray(blob[:-32])
        payload[8] = 99
        with self.assertRaises(SchemaError):
            postings.decode_frame(reseal(bytes(payload)))

    def test_non_canonical_varint_inside_frame(self):
        payload = bytearray(postings.MAGIC)
        payload.append(postings.FORMAT_VERSION)
        payload.append(0)
        payload += b"\x80\x00"
        with self.assertRaises(CorruptionError):
            postings.decode_frame(reseal(bytes(payload)))

    def test_span_count_disagreement(self):
        positions, spans = self.payload()
        blob = postings.encode_frame(positions, spans, 6)
        # Re-encode six spans against five tokens: encoder must refuse.
        with self.assertRaises(ValueError):
            postings.encode_frame(positions, spans, 5)

    def test_position_out_of_range(self):
        payload = bytearray()
        payload += postings.MAGIC
        payload.append(postings.FORMAT_VERSION)
        payload.append(0)
        postings.put_uvarint(payload, 1)  # one token
        postings.put_uvarint(payload, 1)  # one distinct token
        postings.put_uvarint(payload, 0)  # no checkpoints
        postings.put_uvarint(payload, 0)  # id delta
        postings.put_uvarint(payload, 1)  # one position
        postings.put_uvarint(payload, 9)  # gap -> position 9 >= n_tokens
        postings.put_uvarint(payload, 1)
        postings.put_uvarint(payload, 0)
        postings.put_uvarint(payload, 1)
        with self.assertRaises(CorruptionError):
            postings.decode_frame(reseal(bytes(payload)))

    def test_encoder_rejects_malformed_input(self):
        with self.assertRaises(ValueError):
            postings.encode_frame({0: (3, 2)}, [(0, 1), (2, 3), (4, 5), (6, 7)], 4)
        with self.assertRaises(ValueError):
            postings.encode_frame({0: ()}, [], 0)
        with self.assertRaises(ValueError):
            postings.encode_frame({0: (0,)}, [(5, 4)], 1)
        with self.assertRaises(ValueError):
            postings.encode_frame({0: (0,)}, [(0, 1), (0, 2)], 1)

    def test_block_checkpoints_allow_the_same_positions(self):
        # A valid frame covers every token position exactly once.
        positions = {0: tuple(range(0, 130, 2)), 1: tuple(range(1, 130, 2))}
        spans = [(index * 2, index * 2 + 1) for index in range(130)]
        blob = postings.encode_frame(positions, spans, 130, block_size=8)
        frame = postings.decode_frame(blob)
        self.assertEqual(dict(frame.positions), positions)


class VocabularyTests(unittest.TestCase):
    def test_roundtrip_and_uniqueness(self):
        tokens = ("a", "b", "café", "東京")
        blob = postings.encode_vocab(tokens)
        self.assertEqual(postings.decode_vocab(blob), tokens)
        with self.assertRaises(ValueError):
            postings.encode_vocab(("a", "a"))

    def test_digest_and_duplicates(self):
        blob = postings.encode_vocab(("a", "b"))
        with self.assertRaises(CorruptionError):
            postings.decode_vocab(blob, expected_sha256="1" * 64)
        with self.assertRaises(CorruptionError):
            postings.decode_vocab(blob[:-1])


if __name__ == "__main__":
    unittest.main()
