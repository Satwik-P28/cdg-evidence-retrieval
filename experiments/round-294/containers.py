"""R294: restricted exact temporal containers (A-F) with byte-level codecs.

Every container is a **serialised byte string**.  Nothing in the read path may
touch a construction-time Python list: :func:`decode` takes bytes and returns
positions, so a benchmarked object is the archive, not the builder.

Containers
----------
A ``singleton``  one position, no count field
B ``packed``     delta bit-packed at a per-container width
C ``bitmap``     one fixed bitmap over the document length
D ``run``        ``(start, length)`` runs of consecutive positions
E ``gapvar``     varint gaps, count in the header
F ``eliasfano``  low bits packed + unary high bits (monotone, verified)

Layout of every container: ``kind byte | varint header fields | payload``.
The byte length is not repeated in the container; the block directory carries
``(term id delta, offset, length)`` and that directory is charged separately.

Allocation is per posting list (one term in one document), which is the
granularity the temporal archive materialises.  ``choose`` picks the smallest
encoding among the allowed set *including* the header, and never returns a
container that does not round-trip: :func:`roundtrip_ok` is asserted by tests.
"""
from __future__ import annotations

import math

KINDS = ("singleton", "packed", "bitmap", "run", "gapvar", "eliasfano")
KIND_ID = {k: i for i, k in enumerate(KINDS)}


# ------------------------------------------------------------------ varints
def put_varint(out: bytearray, v: int) -> None:
    if v < 0:
        raise ValueError("negative varint")
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def get_varint(buf: bytes, i: int):
    v = shift = 0
    while True:
        b = buf[i]
        i += 1
        v |= (b & 0x7F) << shift
        if not b & 0x80:
            return v, i
        shift += 7


def varint_len(v: int) -> int:
    n = 1
    while v >= 0x80:
        v >>= 7
        n += 1
    return n


# ------------------------------------------------------------------ bit packing
def _bits_needed(v: int) -> int:
    return max(1, int(v).bit_length())


def pack_fixed(values, width: int) -> bytes:
    out = bytearray()
    acc = 0
    nbits = 0
    for v in values:
        acc |= (v & ((1 << width) - 1)) << nbits
        nbits += width
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    if nbits:
        out.append(acc & 0xFF)
    return bytes(out)


def unpack_fixed(buf: bytes, count: int, width: int):
    out = []
    acc = 0
    nbits = 0
    i = 0
    mask = (1 << width) - 1
    for _ in range(count):
        while nbits < width:
            acc |= buf[i] << nbits
            i += 1
            nbits += 8
        out.append(acc & mask)
        acc >>= width
        nbits -= width
    return out


# ------------------------------------------------------------------ encoders
def enc_singleton(ps, doclen=None) -> bytes:
    if len(ps) != 1:
        raise ValueError("singleton needs exactly one position")
    out = bytearray([KIND_ID["singleton"]])
    put_varint(out, ps[0])
    return bytes(out)


def enc_packed(ps, doclen=None) -> bytes:
    deltas = []
    prev = 0
    for p in ps:
        deltas.append(p if not deltas else p - prev)
        prev = p
    width = _bits_needed(max(deltas) if deltas else 0)
    out = bytearray([KIND_ID["packed"], width])
    put_varint(out, len(ps))
    out += pack_fixed(deltas, width)
    return bytes(out)


def enc_bitmap(ps, doclen) -> bytes:
    if doclen is None:
        raise ValueError("bitmap needs the document length")
    body = bytearray((doclen + 7) // 8)
    for p in ps:
        if p >= doclen:
            raise ValueError("position beyond document length")
        body[p >> 3] |= 1 << (p & 7)
    out = bytearray([KIND_ID["bitmap"]])
    put_varint(out, doclen)
    out += body
    return bytes(out)


def enc_run(ps, doclen=None) -> bytes:
    runs = []
    if ps:
        start = prev = ps[0]
        for p in ps[1:]:
            if p == prev + 1:
                prev = p
            else:
                runs.append((start, prev - start + 1))
                start = prev = p
        runs.append((start, prev - start + 1))
    out = bytearray([KIND_ID["run"]])
    put_varint(out, len(runs))
    prev_end = -1
    for start, ln in runs:
        put_varint(out, start - prev_end - 1)
        put_varint(out, ln)
        prev_end = start + ln - 1
    return bytes(out)


def enc_gapvar(ps, doclen=None) -> bytes:
    out = bytearray([KIND_ID["gapvar"]])
    put_varint(out, len(ps))
    prev = 0
    for k, p in enumerate(ps):
        put_varint(out, p if k == 0 else p - prev)
        prev = p
    return bytes(out)


def enc_eliasfano(ps, doclen=None) -> bytes:
    n = len(ps)
    if n == 0:
        out = bytearray([KIND_ID["eliasfano"]])
        put_varint(out, 0)
        put_varint(out, 0)
        put_varint(out, 0)
        return bytes(out)
    universe = max(doclen or 0, ps[-1] + 1)
    low_bits = max(0, int(math.floor(math.log2(max(1, universe) / n)))) if n else 0
    low_bits = min(low_bits, 32)
    lows = [p & ((1 << low_bits) - 1) for p in ps]
    highs = [p >> low_bits for p in ps]
    unary = bytearray()
    acc = 0
    nbits = 0
    for h in highs:
        # h zeros then a one
        nbits += h
        acc |= 1 << nbits
        nbits += 1
        while nbits >= 8:
            unary.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    if nbits:
        unary.append(acc & 0xFF)
    out = bytearray([KIND_ID["eliasfano"]])
    put_varint(out, n)
    put_varint(out, low_bits)
    put_varint(out, universe)
    out += pack_fixed(lows, low_bits) if low_bits else b""
    out += unary
    return bytes(out)


ENCODERS = {
    "singleton": enc_singleton, "packed": enc_packed, "bitmap": enc_bitmap,
    "run": enc_run, "gapvar": enc_gapvar, "eliasfano": enc_eliasfano,
}


# ------------------------------------------------------------------ decoder
def decode(buf: bytes):
    """Return ``(kind, positions)`` using only the stored bytes."""
    kind = KINDS[buf[0]]
    i = 1
    if kind == "singleton":
        p, i = get_varint(buf, i)
        ps = [p]
    elif kind == "packed":
        width = buf[i]
        i += 1
        count, i = get_varint(buf, i)
        deltas = unpack_fixed(buf[i:], count, width)
        ps, prev = [], 0
        for k, d in enumerate(deltas):
            prev = d if k == 0 else prev + d
            ps.append(prev)
        i = len(buf)
    elif kind == "bitmap":
        doclen, i = get_varint(buf, i)
        ps = [p for p in range(doclen) if buf[i + (p >> 3)] >> (p & 7) & 1]
        i = len(buf)
    elif kind == "run":
        nruns, i = get_varint(buf, i)
        ps = []
        prev_end = -1
        for _ in range(nruns):
            gap, i = get_varint(buf, i)
            ln, i = get_varint(buf, i)
            start = prev_end + 1 + gap
            ps.extend(range(start, start + ln))
            prev_end = start + ln - 1
    elif kind == "gapvar":
        count, i = get_varint(buf, i)
        ps, prev = [], 0
        for k in range(count):
            g, i = get_varint(buf, i)
            prev = g if k == 0 else prev + g
            ps.append(prev)
    elif kind == "eliasfano":
        n, i = get_varint(buf, i)
        low_bits, i = get_varint(buf, i)
        universe, i = get_varint(buf, i)
        if n == 0:
            return kind, []
        low_bytes = (n * low_bits + 7) // 8
        lows = unpack_fixed(buf[i:i + low_bytes], n, low_bits) if low_bits else [0] * n
        j = i + low_bytes
        highs = []
        acc = 0
        nbits = 0
        pos = j
        for _ in range(n):
            zeros = 0
            while True:
                if nbits == 0:
                    acc = buf[pos]
                    pos += 1
                    nbits = 8
                bit = acc & 1
                acc >>= 1
                nbits -= 1
                if bit:
                    break
                zeros += 1
            highs.append(zeros)
        ps = [((h << low_bits) | l) for h, l in zip(highs, lows)]
        del universe
    else:  # pragma: no cover
        raise ValueError(kind)
    return kind, ps


def encoded_len(kind: str, ps, doclen) -> int:
    return len(ENCODERS[kind](ps, doclen))


def choose(ps, doclen, allowed=KINDS) -> str:
    """Smallest container among ``allowed``, header included; ties by order."""
    best, best_n = None, None
    for kind in allowed:
        if kind == "singleton" and len(ps) != 1:
            continue
        if kind == "bitmap" and doclen is None:
            continue
        n = encoded_len(kind, ps, doclen)
        if best_n is None or n < best_n:
            best, best_n = kind, n
    return best


def roundtrip_ok(ps, doclen=None, allowed=KINDS) -> dict:
    out = {}
    for kind in allowed:
        if kind == "singleton" and len(ps) != 1:
            out[kind] = None
            continue
        if kind == "bitmap" and doclen is None:
            out[kind] = None
            continue
        buf = ENCODERS[kind](ps, doclen)
        k2, ps2 = decode(buf)
        out[kind] = (k2 == kind and list(ps2) == list(ps))
    return out


# ------------------------------------------------------------------ blocks
def encode_block(items) -> tuple[bytes, bytes]:
    """``items``: iterable of ``(tid, kind, container_bytes)``.

    Returns ``(payload, directory)``; the directory is a separate charged
    structure so its bytes can be reported on their own.
    """
    payload = bytearray()
    dirc = bytearray()
    items = sorted(items)
    put_varint(dirc, len(items))
    prev = 0
    for tid, _kind, buf in items:
        put_varint(dirc, tid - prev)
        prev = tid
        put_varint(dirc, len(payload))
        put_varint(dirc, len(buf))
        payload += buf
    return bytes(payload), bytes(dirc)


def read_block(payload: bytes, directory: bytes) -> dict:
    n, i = get_varint(directory, 0)
    out = {}
    prev = 0
    for _ in range(n):
        d, i = get_varint(directory, i)
        prev += d
        off, i = get_varint(directory, i)
        ln, i = get_varint(directory, i)
        out[prev] = payload[off:off + ln]
    return out


# ------------------------------------------------------------------ ops
def count_shifted(lists, k: int) -> int:
    """Exact phrase-occurrence count from decoded position lists (overlaps kept)."""
    if any(not l for l in lists):
        return 0
    base = lists[0]
    rest = lists[1:]
    n = 0
    for p in base:
        ok = True
        for j, other in enumerate(rest, 1):
            target = p + j
            lo, hi = 0, len(other)
            while lo < hi:
                mid = (lo + hi) // 2
                if other[mid] < target:
                    lo = mid + 1
                else:
                    hi = mid
            if lo >= len(other) or other[lo] != target:
                ok = False
                break
        if ok:
            n += 1
    return n
