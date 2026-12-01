"""R251: one codec, charged identically in every temporal layout.

R249 gave XOR and sparse corrections a DEFLATE wrapper but stored independent
snapshots raw, so the measured "temporal reuse" benefit mixed two effects.  Every
record produced here -- snapshot, correction, dictionary-compressed record or
content-addressed blob -- is framed the same way:

    byte flag   RAW or ZSTD
    varint      payload length (charges the length field in every layout)
    payload     the record body

so no layout is granted a free framing byte, and the only difference between two
layouts is the representation decision under test.  ``unpack`` returns the actual
decompressor output size, which callers charge as decompressor work.
"""
import zlib

import zstandard as zstd

FLAG_RAW = 0
FLAG_ZSTD = 1
LEVEL = 3
_COMPRESSOR = zstd.ZstdCompressor(level=LEVEL)
_DECOMPRESSOR = zstd.ZstdDecompressor()
MAX_OUT = 1 << 27


def put_varint(buf, v):
    if v < 0:
        raise ValueError("negative varint")
    while v >= 128:
        buf.append((v & 127) | 128)
        v >>= 7
    buf.append(v)


def varint(v):
    out = bytearray()
    put_varint(out, v)
    return bytes(out)


def get_varint(buf, i):
    n = shift = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("varint overflow")


def varint_len(v):
    return len(varint(v))


def compress(body):
    return _COMPRESSOR.compress(body)


def decompress(body):
    return _DECOMPRESSOR.decompress(body, max_output_size=MAX_OUT)


def pack(body):
    """Frame one record with the uniform codec.  Always >= 2 bytes."""
    z = compress(body)
    if len(z) < len(body):
        return bytes([FLAG_ZSTD]) + varint(len(z)) + z
    return bytes([FLAG_RAW]) + varint(len(body)) + body


def unpack(stored):
    """Return ``(body, decompressor_output_bytes)``."""
    if not stored:
        raise ValueError("empty record")
    flag = stored[0]
    ln, i = get_varint(stored, 1)
    payload = stored[i:]
    if len(payload) != ln:
        raise ValueError("record length mismatch")
    if flag == FLAG_ZSTD:
        out = decompress(payload)
        return out, len(out)
    if flag == FLAG_RAW:
        return payload, 0
    raise ValueError("unknown codec flag %r" % (flag,))


def pack_raw(body):
    """Framing identical to ``pack`` but the body is never compressed."""
    return bytes([FLAG_RAW]) + varint(len(body)) + body


# ---------------------------------------------------------------- dictionaries
def train_dictionary(samples, size=32768):
    """One corpus-wide static dictionary; its bytes are charged once."""
    usable = [s for s in samples if s]
    if len(usable) < 8:
        return None
    try:
        return zstd.train_dictionary(size, usable)
    except zstd.ZstdError:
        return None


class DictCodec:
    """Zstandard at the same level with a shared dictionary, framed like ``pack``."""

    def __init__(self, dictionary):
        self.dictionary = dictionary
        self.bytes = 0 if dictionary is None else len(dictionary.as_bytes())
        self.c = (zstd.ZstdCompressor(level=LEVEL, dict_data=dictionary)
                  if dictionary is not None else _COMPRESSOR)
        self.d = (zstd.ZstdDecompressor(dict_data=dictionary)
                  if dictionary is not None else _DECOMPRESSOR)

    def pack(self, body):
        z = self.c.compress(body)
        if len(z) < len(body):
            return bytes([FLAG_ZSTD]) + varint(len(z)) + z
        return bytes([FLAG_RAW]) + varint(len(body)) + body

    def unpack(self, stored):
        if not stored:
            raise ValueError("empty record")
        flag = stored[0]
        ln, i = get_varint(stored, 1)
        payload = stored[i:]
        if len(payload) != ln:
            raise ValueError("record length mismatch")
        if flag == FLAG_ZSTD:
            out = self.d.decompress(payload, max_output_size=MAX_OUT)
            return out, len(out)
        if flag == FLAG_RAW:
            return payload, 0
        raise ValueError("unknown codec flag %r" % (flag,))


# ---------------------------------------------------------------- zlib, for cross-checks
def zlib_roundtrip(body):
    z = zlib.compress(body, 6)
    return zlib.decompress(z)
